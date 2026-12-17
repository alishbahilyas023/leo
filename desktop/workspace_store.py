"""SQLite storage for the desktop workspace, separate from saved memory."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from memory.database import MemoryDatabase, MemoryStoreError, _redirected


@dataclass(frozen=True)
class Turn:
    prompt: str
    answer: str
    model: str
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class Attachment:
    name: str
    pages: tuple[tuple[str, str], ...] = ()
    image: bytes = b""


class WorkspaceStore:
    def __init__(self, directory: Path | None = None):
        self.directory = directory if directory is not None else MemoryDatabase().directory

    @contextmanager
    def connect(self):
        try:
            path = self.directory / "workspace.sqlite3"
            self.directory.mkdir(parents=True, exist_ok=True)
            if _redirected(self.directory) or _redirected(path):
                raise MemoryStoreError("The chat data folder must be a regular local directory.")
            with closing(sqlite3.connect(path, timeout=3)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("PRAGMA secure_delete = ON")
                db.create_function("casefold", 1, str.casefold)
                db.execute("""CREATE TABLE IF NOT EXISTS chats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL)""")
                db.execute("""CREATE TABLE IF NOT EXISTS turns (
                    chat INTEGER REFERENCES chats(id) ON DELETE CASCADE,
                    position INTEGER, prompt TEXT, answer TEXT, model TEXT, sources TEXT,
                    PRIMARY KEY (chat, position))""")
                db.execute("""CREATE TABLE IF NOT EXISTS attachments (
                    id INTEGER PRIMARY KEY, chat INTEGER REFERENCES chats(id) ON DELETE CASCADE,
                    name TEXT, pages TEXT, image BLOB)""")
                db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
                yield db
        except (OSError, sqlite3.Error) as exc:
            raise MemoryStoreError("Could not access local chat storage.") from exc

    def chats(self, query=""):
        with self.connect() as db:
            if not query.strip():
                return db.execute("SELECT id, title FROM chats ORDER BY id DESC").fetchall()
            needle = query.strip().casefold()
            return db.execute("""SELECT id, title FROM chats c
                WHERE instr(casefold(title), :q) OR EXISTS (
                    SELECT 1 FROM turns t WHERE t.chat=c.id AND
                    (instr(casefold(t.prompt), :q) OR instr(casefold(t.answer), :q)))
                ORDER BY id DESC""", {"q": needle}).fetchall()

    def new(self):
        with self.connect() as db:
            return db.execute("INSERT INTO chats(title) VALUES ('New chat')").lastrowid

    def delete(self, chat):
        with self.connect() as db:
            db.execute("DELETE FROM chats WHERE id=?", (chat,))

    def turns(self, chat):
        with self.connect() as db:
            return [Turn(prompt, answer, model, tuple(json.loads(sources))) for prompt, answer, model, sources
                    in db.execute("SELECT prompt, answer, model, sources FROM turns WHERE chat=? ORDER BY position", (chat,))]

    def save(self, chat, position, turn, *, expected=None):
        """Replace the latest exchange or fork when revising an earlier turn."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM chats WHERE id=?", (chat,)).fetchone():
                raise MemoryStoreError("This chat is no longer available.")
            rows = db.execute("SELECT prompt, answer, model, sources FROM turns WHERE chat=? ORDER BY position", (chat,)).fetchall()
            count = len(rows)
            if expected is not None and [Turn(p, a, m, tuple(json.loads(s))) for p, a, m, s in rows] != expected:
                raise MemoryStoreError("This chat has changed. Open it again before editing.")
            if not 0 <= position <= count:
                raise MemoryStoreError("This chat has changed. Open it again before editing.")
            if position < count - 1:
                original = chat
                chat = db.execute("INSERT INTO chats(title) SELECT title || ' (edited)' FROM chats WHERE id=?",
                                  (original,)).lastrowid
                db.execute("""INSERT INTO turns SELECT ?, position, prompt, answer, model, sources
                    FROM turns WHERE chat=? AND position<?""", (chat, original, position))
                db.execute("""INSERT INTO attachments(chat, name, pages, image)
                    SELECT ?, name, pages, image FROM attachments WHERE chat=?""", (chat, original))
            if position == 0:
                title = " ".join(turn.prompt.split())[:64]
                db.execute("UPDATE chats SET title=? WHERE id=?", (title, chat))
            db.execute("INSERT OR REPLACE INTO turns VALUES (?, ?, ?, ?, ?, ?)",
                       (chat, position, turn.prompt, turn.answer, turn.model, json.dumps(turn.sources)))
            return chat

    def attach(self, chat, attachment):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT COUNT(*) FROM attachments WHERE chat=?", (chat,)).fetchone()[0]
            if count >= 8:
                raise MemoryStoreError("Each chat can hold eight files. Remove a file first.")
            db.execute("INSERT INTO attachments(chat, name, pages, image) VALUES (?, ?, ?, ?)",
                       (chat, attachment.name, json.dumps(attachment.pages), attachment.image))

    def files(self, chat):
        with self.connect() as db:
            return db.execute("SELECT id, name, length(image)>0 FROM attachments WHERE chat=? ORDER BY id", (chat,)).fetchall()

    def attachments(self, chat, image_id=None):
        with self.connect() as db:
            return [Attachment(name, tuple(tuple(page) for page in json.loads(pages)), image)
                    for name, pages, image in db.execute("""SELECT name, pages, image
                        FROM attachments WHERE chat=? AND (length(image)=0 OR id=?) ORDER BY id""", (chat, image_id))]

    def detach(self, chat, identifier):
        with self.connect() as db:
            db.execute("DELETE FROM attachments WHERE chat=? AND id=?", (chat, identifier))

    def setting(self, name, default=""):
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
            return row[0] if row else default

    def set(self, name, value):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, value))
