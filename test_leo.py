"""Phase 1 tests with a simulated Ollama service."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

from config import DEFAULT_MODEL, HISTORY_TURNS
from core.assistant import Assistant
from llm.ollama_client import OllamaClient, OllamaError
from main import main


class OllamaTests(unittest.TestCase):
    def setUp(self):
        factory = self.enterContext(patch("llm.ollama_client.http.client.HTTPConnection"))
        self.factory = factory
        self.connection = factory.return_value
        self.response = self.connection.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.client = OllamaClient(DEFAULT_MODEL)

    def test_installed_local_model(self):
        self.response.read.return_value = json.dumps({"models": [{
            "name": DEFAULT_MODEL, "size": 986000000, "details": {"format": "gguf"},
        }]}).encode()
        self.client.check_model()
        self.factory.assert_called_once_with("127.0.0.1", 11434, timeout=5)
        self.connection.request.assert_called_once_with("GET", "/api/tags")
        self.connection.close.assert_called_once()

    def test_missing_model(self):
        self.response.read.return_value = b'{"models":[]}'
        with self.assertRaisesRegex(OllamaError, "ollama pull"):
            self.client.check_model()

    def test_cloud_model_is_rejected(self):
        with self.assertRaisesRegex(OllamaError, "local model"):
            OllamaClient("example:cloud")
        self.response.read.return_value = json.dumps({"models": [{
            "name": DEFAULT_MODEL, "size": 1, "details": {"format": "gguf"},
            "remote_host": "https://example.com",
        }]}).encode()
        with self.assertRaisesRegex(OllamaError, "local GGUF"):
            self.client.check_model()

    def test_chat_request_and_answer(self):
        messages = [{"role": "user", "content": "What is 2 + 2?"}]
        self.response.read.return_value = b'{"done":true,"message":{"content":" 4 "}}'
        self.assertEqual(self.client.chat(messages), "4")
        method, path, body, headers = self.connection.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertEqual(headers["Content-Type"], "application/json")
        data = json.loads(body)
        self.assertEqual(data["messages"], messages)
        self.assertEqual(data["model"], DEFAULT_MODEL)
        self.assertIs(data["stream"], False)

    def test_preload_and_chat_use_the_same_context_and_keep_alive(self):
        client = OllamaClient(DEFAULT_MODEL, keep_alive="15m")
        self.response.read.return_value = b'{"done":true,"done_reason":"load"}'
        client.warm()
        preload = json.loads(self.connection.request.call_args.args[2])
        self.assertEqual(preload["messages"], [])
        self.response.read.return_value = b'{"done":true,"message":{"content":" Hello "}}'
        self.assertEqual(client.chat([{"role": "user", "content": "Hi"}]), "Hello")
        chat = json.loads(self.connection.request.call_args.args[2])
        self.assertEqual(preload["options"]["num_ctx"], chat["options"]["num_ctx"])
        self.assertEqual((preload["keep_alive"], chat["keep_alive"]), ("15m", "15m"))

    def test_invalid_answers(self):
        for payload in (b"invalid JSON", b"[]", b'{"message":{"content":" "}}'):
            with self.subTest(payload=payload):
                self.response.read.return_value = payload
                with self.assertRaisesRegex(OllamaError, "invalid"):
                    self.client.chat([])

    def test_model_loading_error(self):
        self.response.status = 500
        self.response.read.return_value = b'{"error":"insufficient memory"}'
        with self.assertRaisesRegex(OllamaError, "HTTP 500.*insufficient memory"):
            self.client.chat([])

    def test_unreachable_server(self):
        self.connection.request.side_effect = ConnectionRefusedError
        with self.assertRaisesRegex(OllamaError, "ollama serve"):
            self.client.check_model()
        self.connection.close.assert_called_once()

    def test_timeout(self):
        self.response.read.side_effect = TimeoutError
        with self.assertRaisesRegex(OllamaError, "timed out"):
            self.client.chat([])


class AssistantTests(unittest.TestCase):
    def test_recent_turns_are_bounded_and_can_be_reset(self):
        client = Mock(spec=OllamaClient)
        client.chat.return_value = "reply"
        assistant = Assistant(client)
        for turn in range(HISTORY_TURNS + 2):
            assistant.ask(f"question {turn}")
        messages = client.chat.call_args.args[0]
        self.assertEqual(len(messages), 2 * HISTORY_TURNS + 1)
        self.assertEqual(messages[0], {"role": "user", "content": "question 1"})
        self.assertEqual(messages[1], {"role": "assistant", "content": "reply"})
        assistant.reset()
        assistant.ask("new")
        client.chat.assert_called_with([{"role": "user", "content": "new"}])

    def test_failed_turn_is_not_saved(self):
        client = Mock(spec=OllamaClient)
        client.chat.side_effect = [OllamaError("timeout"), "reply"]
        assistant = Assistant(client)
        with self.assertRaises(OllamaError):
            assistant.ask("failed")
        assistant.ask("retry")
        client.chat.assert_called_with([{"role": "user", "content": "retry"}])


class TerminalTests(unittest.TestCase):
    def test_check_uses_configured_model(self):
        with patch("main.OllamaClient") as factory, redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--model", "qwen2.5:3b", "--check"]), 0)
        factory.assert_called_once_with("qwen2.5:3b")
        factory.return_value.check_model.assert_called_once()
        factory.return_value.chat.assert_not_called()

    def test_startup_error_returns_failure(self):
        with patch("main.OllamaClient") as factory, redirect_stderr(io.StringIO()) as errors:
            factory.return_value.check_model.side_effect = OllamaError("Start Ollama")
            self.assertEqual(main([]), 1)
        self.assertIn("Start Ollama", errors.getvalue())

    def test_terminal_recovers_and_accepts_commands(self):
        with (
            patch("main.OllamaClient") as factory,
            patch("builtins.input", side_effect=[" ", "Hello", "  2 + 2?  ", "/reset", "/EXIT"]),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as errors,
        ):
            chat = factory.return_value.chat
            chat.side_effect = [OllamaError("Try again"), "4"]
            self.assertEqual(main([]), 0)
        self.assertEqual(chat.call_count, 2)
        chat.assert_called_with([{"role": "user", "content": "2 + 2?"}])
        self.assertIn("LEO> 4", output.getvalue())
        self.assertIn("Conversation cleared", output.getvalue())
        self.assertIn("Try again", errors.getvalue())

    def test_terminal_exits_on_eof_or_interrupt(self):
        for signal in (EOFError, KeyboardInterrupt):
            with (
                self.subTest(signal=signal),
                patch("main.OllamaClient"),
                patch("builtins.input", side_effect=signal),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(main([]), 0)
