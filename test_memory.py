"""Phase 4 storage, permission, and terminal tests."""

import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from core.assistant import Assistant
from core.intent_router import ToolRequest
from core.task_executor import execute
from core.tool_registry import build_registry
from main import main
from memory.commands import handle_memory
from memory.database import MemoryDatabase, MemoryStoreError
from memory.memory_manager import Memory


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.database = MemoryDatabase(Path(temporary))
        self.memory = Memory(self.database)
        self.client = Mock()
        self.client.chat.return_value = "A local answer."
        self.assistant = Assistant(self.client)

    def test_preferences_persist_update_match_and_delete(self):
        self.memory.save_preference("Favorite Color", "blue")
        self.memory.save_preference("favorite  color", "green")
        second_session = Memory(MemoryDatabase(self.database.directory))
        self.assertEqual(second_session.preferences(), [("favorite color", "green")])
        self.assertEqual(second_session.relevant("What is my favorite color?"), [("favorite color", "green")])
        self.assertEqual(second_session.relevant("What time is it?"), [])
        self.assertTrue(second_session.forget_preference("Favorite Color"))
        self.assertFalse(second_session.forget_preference("Favorite Color"))

    def test_chat_is_opt_in_and_duplicate_is_ignored(self):
        self.assistant.ask("question")
        self.assertEqual(self.memory.conversations(), [])
        args = (self.memory, self.assistant)
        self.assertIn("canceled", handle_memory("/memory save-chat", *args, lambda _: False))
        self.assertEqual(self.memory.conversations(), [])
        handle_memory("/memory save-chat", *args, lambda _: True)
        handle_memory("/memory save-chat", *args, lambda _: True)
        [(turn_id, question, answer)] = self.memory.conversations()
        self.assertEqual((question, answer), ("question", "A local answer."))
        self.assertTrue(self.memory.forget_conversation(turn_id))

    def test_preference_context_is_explicit_and_stays_out_of_history(self):
        self.memory.save_preference("favorite color", "blue")
        handle_memory("/memory ask What's my favorite color?", self.memory, self.assistant, Mock())
        message = self.client.chat.call_args.args[0][-1]["content"]
        self.assertIn('"favorite color": "blue"', message)
        self.assistant.ask("Follow-up")
        ordinary_messages = self.client.chat.call_args.args[0]
        self.assertNotIn("Saved preferences", str(ordinary_messages))

    def test_backup_is_consistent_and_remains_unchanged_after_delete(self):
        self.memory.save_preference("example", "green")
        path = self.database.backup()
        self.assertTrue(self.memory.forget_preference("example"))
        with closing(sqlite3.connect(path)) as backup:
            self.assertEqual(backup.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(backup.execute("SELECT value FROM preferences").fetchone(), ("green",))
        self.assertNotEqual(path, self.database.backup())

    def test_task_history_stores_only_outcomes(self):
        with patch("core.task_executor.audit"):
            execute(
                ToolRequest("screenshot"), build_registry(()), lambda _: False,
                record=self.memory.record_task,
            )
        [(_, action, outcome)] = self.memory.tasks()
        self.assertEqual((action, outcome), ("screenshot", "declined"))

    def test_unavailable_database_reports_recoverable_error(self):
        destination = self.database.directory / "blocked"
        destination.touch()
        memory = Memory(MemoryDatabase(destination))
        with self.assertRaisesRegex(MemoryStoreError, "unavailable"):
            memory.preferences()

    def test_terminal_confirms_and_reads_preference(self):
        with (
            patch("main.OllamaClient") as factory,
            patch("main.Memory", return_value=self.memory),
            patch("builtins.input", side_effect=[
                "/memory set favorite color = blue", "no", "/memory list",
                "/memory set favorite color = blue", "yes", "/memory list", "/exit",
            ]),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(main([]), 0)
        self.assertIn("No saved preferences", output.getvalue())
        self.assertIn("favorite color = blue", output.getvalue())
        factory.return_value.chat.assert_not_called()
