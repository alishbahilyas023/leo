"""Supervise the isolated Windows Skyvern process over private JSON pipes."""

import json
import os
import subprocess
from contextlib import closing, suppress
from datetime import datetime, timezone
from pathlib import Path
from queue import Empty, Queue
import re
import sqlite3
from threading import Thread
from time import monotonic

from config import DEFAULT_MODEL
from integrations.skyvern.instructions import validate_steps
from memory.database import MemoryDatabase, _redirected
from security.permissions import ToolError

PROJECT = Path(__file__).resolve().parents[2]
RUNTIME = PROJECT / ".venv-skyvern" / "Scripts" / "python.exe"
MODEL = DEFAULT_MODEL
OUTCOMES = {"completed", "stopped", "declined", "failed"}
FIELD_PLACEHOLDER = "{{value}}"


class BrowserStore:
    def __init__(self, directory=None):
        self.directory = directory if directory is not None else MemoryDatabase().directory / "browser"

    def connect(self):
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            target = self.directory / "workflows.sqlite3"
            if _redirected(self.directory) or _redirected(target):
                raise ToolError("Browser history requires a regular local directory.")
            return sqlite3.connect(target, timeout=2)
        except (OSError, sqlite3.Error) as exc:
            raise ToolError("Could not open local browser history.") from exc

    def record(self, operations, outcome):
        if outcome not in OUTCOMES:
            raise ValueError("Invalid browser outcome")
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, time TEXT, operations TEXT, outcome TEXT)")
            db.execute("INSERT INTO runs(time,operations,outcome) VALUES (?,?,?)",
                       (datetime.now(timezone.utc).isoformat(timespec="seconds"), ", ".join(operations), outcome))

    def history(self):
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='runs'").fetchone():
                return []
            return db.execute("SELECT time,operations,outcome FROM runs ORDER BY id DESC LIMIT 30").fetchall()

    def save(self, name, steps):
        if not re.fullmatch(r"[\w -]{1,50}", name):
            raise ToolError("Use 1–50 letters, digits, spaces, hyphens or underscores for the workflow name.")
        steps = validate_steps(steps)
        for step in steps:
            if step["action"] == "fill":
                step["value"] = FIELD_PLACEHOLDER
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS workflows (name TEXT PRIMARY KEY, plan TEXT)")
            db.execute("INSERT OR REPLACE INTO workflows VALUES (?,?)", (name, json.dumps(steps)))

    def load(self, name):
        with closing(self.connect()) as db:
            row = db.execute("SELECT plan FROM workflows WHERE name=?", (name,)).fetchone()
        if row is None:
            raise ToolError("That browser workflow is unavailable.")
        return validate_steps(json.loads(row[0]))

    def names(self):
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workflows'").fetchone():
                return []
            return [name for name, in db.execute("SELECT name FROM workflows ORDER BY name")]


def runtime_environment():
    # Pass only Windows/runtime paths. Provider keys and network proxies stay outside this process.
    paths = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP", "USERPROFILE",
             "LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA",
             "SYSTEMDRIVE", "HOMEDRIVE", "HOMEPATH", "NUMBER_OF_PROCESSORS"}
    environment = {key: value for key, value in os.environ.items() if key.upper() in paths}
    environment.update(
        PYTHONPATH=str(PROJECT), PYTHONIOENCODING="utf-8", PYTHON_DOTENV_DISABLED="1",
        OPENBLAS_NUM_THREADS="1",
        ENV="local", SKYVERN_TELEMETRY="false", DO_NOT_TRACK="1",
        ENABLE_OLLAMA="true", LLM_KEY="OLLAMA", SECONDARY_LLM_KEY="OLLAMA",
        OLLAMA_SERVER_URL="http://127.0.0.1:11434", OLLAMA_MODEL=MODEL,
        OLLAMA_SUPPORTS_VISION="false", LITELLM_LOCAL_MODEL_COST_MAP="true",
    )
    return environment


class SkyvernBrowser:
    def __init__(self, store=None):
        self.store = store if store is not None else BrowserStore()

    def run(self, steps, stop, notify, confirm):
        steps = validate_steps(steps)
        if any(step["action"] == "fill" and step["value"] == FIELD_PLACEHOLDER for step in steps):
            raise ToolError("Replace each {{value}} placeholder before running the workflow.")
        outcome = "failed"
        try:
            if stop.is_set():
                outcome = "stopped"
                return outcome
            if not RUNTIME.is_file():
                raise ToolError("Install the Skyvern environment using docs/SKYVERN_BROWSER.md.")
            directory = self.store.directory
            directory.mkdir(parents=True, exist_ok=True)
            if _redirected(directory):
                raise ToolError("The Skyvern data folder must be local.")
            notify("status", "Starting local Skyvern…")
            with subprocess.Popen(
                [str(RUNTIME), "-us", "-m", "integrations.skyvern.runner"],
                cwd=directory, env=runtime_environment(), encoding="utf-8",
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                try:
                    outcome = self._exchange(process, steps, stop, notify, confirm)
                finally:
                    self._finish(process)
            return outcome
        except OSError as exc:
            raise ToolError("Could not start or communicate with the local Skyvern runtime.") from exc
        finally:
            self.store.record([step["action"] for step in steps], outcome)

    @staticmethod
    def _exchange(process, steps, stop, notify, confirm):
        packets = Queue()

        def listen():
            try:
                for line in process.stdout:
                    if line.startswith("LEO:"):
                        packets.put(json.loads(line[4:]))
            except (OSError, ValueError):
                pass
            finally:
                packets.put(None)

        def send(message):
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()

        Thread(target=listen, daemon=True, name="LEO Skyvern events").start()
        deadline = monotonic() + 180
        while not stop.is_set():
            if monotonic() >= deadline:
                raise ToolError("The local Skyvern workflow timed out.")
            try:
                packet = packets.get(timeout=0.1)
            except Empty:
                continue
            if packet is None:
                raise ToolError("Skyvern exited before finishing. Check its environment and Chromium install.")
            kind, value = packet.get("kind"), packet.get("value")
            if kind == "ready":
                if stop.is_set():
                    return "stopped"
                send({"steps": steps})
            elif kind == "approve":
                approved = confirm(value)
                if stop.is_set():
                    return "stopped"
                send({"approved": bool(approved)})
                deadline = monotonic() + 180
            elif kind == "done" and value in OUTCOMES:
                return value
            elif kind == "error":
                raise ToolError(value)
            elif kind in {"status", "result", "screenshot"} and isinstance(value, str):
                notify(kind, value)
        return "stopped"

    @staticmethod
    def _finish(process):
        # Closing input cancels the runner's async task, including the active browser operation.
        with suppress(OSError):
            process.stdin.close()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                with suppress(OSError, subprocess.TimeoutExpired):
                    taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
                    subprocess.run([str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
            with suppress(OSError):
                process.kill()
