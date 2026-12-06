"""Exercise planning, permission boundaries and partial task results."""

import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from core.application_control import ApplicationControl
from core.intent_router import ToolRequest
from core.tool_registry import Tool
from security.permissions import ToolError
from tools.browser_session import public_url
from tools.workspace import Workspace


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.control = ApplicationControl(self.client)
        self.addCleanup(self.control.chrome.close)
        self.cancel = Event()
        self.registry = self.control.actions((), self.cancel)

    def test_common_multistep_request_bypasses_model(self):
        text = "Hey LEO, open Chrome, search for AI/ML jobs in Pakistan, and open the first three relevant results."
        self.assertEqual(self.control.plan(text, self.registry), [
            ToolRequest("chrome.google", {"query": "AI/ML jobs in Pakistan"}),
            ToolRequest("chrome.results", {"count": "3"}),
        ])
        self.client.chat.assert_not_called()

    def test_model_can_classify_but_cannot_invent_targets(self):
        def plan_for(url):
            self.client.chat.return_value = json.dumps({
                "steps": [{"action": "chrome.navigate", "arguments": {"url": url}}],
            })
            return self.control.plan("Display this website in Chrome: example.com", self.registry)
        self.assertEqual(plan_for("example.com"), [ToolRequest("chrome.navigate", {"url": "example.com"})])
        self.assertIn("could not validate", plan_for("unknown.com"))
        self.assertIn("steps", self.client.chat.call_args.kwargs["schema"]["properties"])
        self.assertIsNone(self.control.plan("How do I find my resume?", self.registry))

    def test_plan_validates_all_actions_and_stops_after_cancellation(self):
        first = Mock(side_effect=lambda _: (self.cancel.set(), "First completed")[1])
        second = Mock(return_value="Second completed")
        registry = {"first": Tool("First", first, parameters=()), "second": Tool("Second", second, parameters=())}
        plan = [ToolRequest("first", {}), ToolRequest("second", {})]
        self.assertIn("Invalid", str(self.assertRaisesToolError(
            lambda: self.control.run([plan[0], ToolRequest("second", {"extra": "x"})],
                                     registry, Mock(), self.cancel))))
        first.assert_not_called()
        with patch("core.task_executor.audit"):
            reply = self.control.run(plan, registry, Mock(), self.cancel)
        self.assertIn("First completed", reply)
        self.assertIn("canceled", reply)
        second.assert_not_called()

    def assertRaisesToolError(self, callback):
        with self.assertRaises(ToolError) as error:
            callback()
        return error.exception

    def test_workspace_rejects_escape_and_overwrite_and_confirms_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            registry = self.control.actions((root,), self.cancel)
            workspace = Workspace((root,))
            for path in ("../outside.txt", "document.txt:stream", ".env"):
                self.assertRaisesToolError(lambda: workspace.create_file({"path": path}))
            plan = [ToolRequest("vscode.create", {"path": "main.py"})]
            with patch("core.task_executor.audit"):
                self.assertIn("Created", self.control.run(plan, registry, Mock(), self.cancel))
                self.assertIn("exists", self.control.run(plan, registry, Mock(), self.cancel))
                edit = [ToolRequest("vscode.edit", {"path": "main.py", "text": "print('hello')"})]
                confirm = Mock(return_value=False)
                self.assertEqual(self.control.run(edit, registry, confirm, self.cancel), "Action canceled.")
                self.assertIn("main.py", confirm.call_args.args[0])
                self.assertEqual((root / "main.py").read_text(), "")
                self.assertIn("verified", self.control.run(edit, registry, lambda _: True, self.cancel))
                self.assertEqual((root / "main.py").read_text(), "print('hello')")

    def test_whatsapp_registry_excludes_privileged_actions(self):
        remote = self.control.actions((), self.cancel, remote=True)
        for action in ("vscode.edit", "explorer.move", "chrome.close_tab", "windows.focus"):
            self.assertNotIn(action, remote)
        for action in ("chrome.google", "youtube.pause", "website"):
            self.assertIn(action, remote)

    def test_browser_navigation_rejects_nonweb_and_local_targets(self):
        for value in ("file:///C:/notes.txt", "https://user@example.com", "http://127.0.0.1", "https://localhost"):
            self.assertRaisesToolError(lambda: public_url(value))
        self.assertEqual(public_url("example.com/page"), "https://example.com/page")

    def test_youtube_titles_links_and_follow_up_choices_use_separate_actions(self):
        cases = (
            ("Open YouTube and play the song called Shape of You", "youtube.play_title", {"query": "Shape of You"}),
            ("Open YouTube, search for Shape of You, then play it", "youtube.play_title", {"query": "Shape of You"}),
            ("Play Superstition", "youtube.play_title", {"query": "Superstition"}),
            ("Play https://youtu.be/JGwWNGJdvx8?si=share", "youtube.play", {"id": "JGwWNGJdvx8"}),
            ("Play result 2", "youtube.result", {"index": "2"}),
        )
        for phrase, action, arguments in cases:
            with self.subTest(phrase=phrase):
                self.assertEqual(self.control.plan(phrase, self.registry), [ToolRequest(action, arguments)])
        self.client.chat.assert_not_called()

    def test_windows_volume_requires_confirmation_and_checks_reported_level(self):
        plan = self.control.plan("Set Windows volume to 30 percent", self.registry)
        volume = Mock()
        volume.GetMasterVolumeLevelScalar.return_value = 0.30
        volume.GetMute.return_value = 0
        with (
            patch("tools.windows_control.speaker_volume", return_value=nullcontext(volume)),
            patch("core.task_executor.audit"),
        ):
            self.assertEqual(self.control.run(plan, self.registry, lambda _: False, self.cancel),
                             "Action canceled.")
            volume.SetMasterVolumeLevelScalar.assert_not_called()
            self.assertEqual(self.control.run(plan, self.registry, lambda _: True, self.cancel),
                             "Windows speaker volume is 30%.")
            volume.SetMasterVolumeLevelScalar.assert_called_once_with(0.30, None)
            volume.GetMasterVolumeLevelScalar.return_value = 0.45
            self.assertIn("Windows reported 45%", self.control.run(
                plan, self.registry, lambda _: True, self.cancel))
