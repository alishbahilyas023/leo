"""Local SQLite storage and consistent snapshots for LEO memory."""

import os
import sqlite3
from contextlib import closing, contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from security.permissions import is_link_or_reparse


class MemoryStoreError(Exception):
    """A memory operation could not be completed."""


_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS preferences (
        name TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT NOT NULL,
        answer TEXT NOT NULL, saved_at TEXT NOT NULL, UNIQUE(question, answer)
    )""",
    """CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL,
        outcome TEXT NOT NULL, finished_at TEXT NOT NULL
    )""",
)


def utc_now() -> str:
    """Return a UTC timestamp for a saved record."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryDatabase:
    """Open the local store on demand, using one transaction per operation."""

    def __init__(self, directory: Path | None = None) -> None:
        local = os.environ.get("LOCALAPPDATA")
        self.directory = directory or (
            (Path(local) if local else Path.home() / "AppData" / "Local") / "LEO"
        )

    @contextmanager
    def connect(self):
        """Open the database, commit successful work, and close the connection."""
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / "memory.sqlite3"
            if _redirected(self.directory) or _redirected(path):
                raise MemoryStoreError("Memory requires regular local storage paths.")
            with closing(sqlite3.connect(path, timeout=3)) as connection, connection:
                connection.execute("PRAGMA secure_delete = ON")
                for statement in _SCHEMA:
                    connection.execute(statement)
                yield connection
        except (OSError, sqlite3.Error) as exc:
            raise MemoryStoreError("Local memory is unavailable. Check the LEO data folder.") from exc

    def backup(self) -> Path:
        """Create a consistent database snapshot without overwriting a prior backup."""
        temporary = None
        try:
            with self.connect() as source:
                directory = self.directory / "backups"
                directory.mkdir(exist_ok=True)
                if _redirected(directory):
                    raise MemoryStoreError("The backup folder must be a regular directory.")
                name = f"memory-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid4().hex}.sqlite3"
                with NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as handle:
                    temporary = Path(handle.name)
                with closing(sqlite3.connect(temporary)) as destination:
                    source.backup(destination)
                target = directory / name
                temporary.rename(target)
                temporary = None
                return target
        except OSError as exc:
            raise MemoryStoreError("Could not create the local memory backup.") from exc
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)


def _redirected(path: Path) -> bool:
    try:
        return is_link_or_reparse(path.lstat())
    except FileNotFoundError:
        return False
