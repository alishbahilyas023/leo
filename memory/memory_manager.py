"""Save and retrieve explicitly approved preferences and conversation turns."""

import re

from memory.database import MemoryDatabase, MemoryStoreError, utc_now


def preference_name(text: str) -> str:
    """Canonicalize a short preference label for case-insensitive updates."""
    name = " ".join(text.strip().lower().split())
    if not re.fullmatch(r"[a-z0-9][a-z0-9 _-]{0,59}", name):
        raise MemoryStoreError("Use a preference name of 1–60 letters, digits, spaces, hyphens or underscores.")
    return name


class Memory:
    """Manage local preferences, saved turns, and desktop task metadata."""

    def __init__(self, database: MemoryDatabase | None = None) -> None:
        self.database = database or MemoryDatabase()

    def save_preference(self, name: str, value: str) -> None:
        """Insert or replace one approved preference by its normalized name."""
        name = preference_name(name)
        value = value.strip()
        if not value.isprintable() or len(value) > 350:
            raise MemoryStoreError("Enter a printable preference value of 1–350 characters.")
        with self.database.connect() as db:
            db.execute(
                """INSERT INTO preferences VALUES (?, ?, ?)
                   ON CONFLICT(name) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
                (name, value, utc_now()),
            )

    def preferences(self) -> list[tuple[str, str]]:
        """Return saved preferences in name order."""
        with self.database.connect() as db:
            return db.execute("SELECT name, value FROM preferences ORDER BY name").fetchall()

    def forget_preference(self, name: str) -> bool:
        """Delete one named preference and report whether it existed."""
        with self.database.connect() as db:
            return bool(db.execute("DELETE FROM preferences WHERE name=?", (preference_name(name),)).rowcount)

    def save_turn(self, question: str, answer: str) -> bool:
        """Save one approved exchange, ignoring an exact duplicate."""
        with self.database.connect() as db:
            return bool(db.execute(
                """INSERT INTO conversations (question, answer, saved_at) VALUES (?, ?, ?)
                   ON CONFLICT(question, answer) DO NOTHING""",
                (question, answer, utc_now()),
            ).rowcount)

    def conversations(self, before: int = 0) -> list[tuple[int, str, str]]:
        """Read the latest ten saved exchanges or the ten before an earlier ID."""
        with self.database.connect() as db:
            return db.execute(
                """SELECT id, question, answer FROM conversations WHERE ?=0 OR id<?
                   ORDER BY id DESC LIMIT 10""",
                (before, before),
            ).fetchall()

    def forget_conversation(self, turn_id: int) -> bool:
        """Delete one approved exchange by its displayed ID."""
        with self.database.connect() as db:
            return bool(db.execute("DELETE FROM conversations WHERE id=?", (turn_id,)).rowcount)

    def record_task(self, action: str, outcome: str) -> None:
        """Store task metadata without arguments or results."""
        with self.database.connect() as db:
            db.execute(
                "INSERT INTO tasks (action, outcome, finished_at) VALUES (?, ?, ?)",
                (action, outcome, utc_now()),
            )

    def tasks(self) -> list[tuple[str, str, str]]:
        """Return the latest 20 desktop tasks."""
        with self.database.connect() as db:
            return db.execute(
                "SELECT finished_at, action, outcome FROM tasks ORDER BY id DESC LIMIT 20"
            ).fetchall()

    def relevant(self, question: str) -> list[tuple[str, str]]:
        """Return up to three preferences whose label matches words in the question."""
        words = set(re.findall(r"[a-z0-9]+", question.lower()))
        matches = []
        for name, value in self.preferences():
            label = set(re.findall(r"[a-z0-9]+", name))
            if label <= words:
                matches.append((len(label), name, value))
        return [(name, value) for _, name, value in sorted(matches, reverse=True)[:3]]
