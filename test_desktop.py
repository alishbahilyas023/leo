"""Tests for deterministic desktop routing and permission boundaries."""

import io
import json
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.intent_router import ToolRequest, route
from core.task_executor import execute
from core.tool_registry import build_registry
from main import main
from security.permissions import ToolError
from tools.app_launcher import open_application
from tools.browser import open_website
from tools.file_manager import search_files
from tools.system_info import system_info
from tools.windows_control import window_covers_center


class DesktopTests(unittest.TestCase):
    def test_word_visibility_checks_the_window_at_its_on_screen_center(self):
        user = Mock()
        user.IsIconic.return_value = False

        def bounds(_, pointer):
            pointer._obj.left, pointer._obj.top = 10, 20
            pointer._obj.right, pointer._obj.bottom = 110, 120
            return True

        user.GetWindowRect.side_effect = bounds
        user.WindowFromPoint.return_value = 21
        user.GetAncestor.return_value = 12  # Another app covers the Word window.
        self.assertFalse(window_covers_center(user, 11))
        center = user.WindowFromPoint.call_args.args[0]
        self.assertEqual((center.x, center.y), (60, 70))
        user.GetAncestor.return_value = 11
        self.assertTrue(window_covers_center(user, 11))

    def test_routes_spoken_commands_and_preserves_chat(self):
        self.assertEqual(route("LEO, open Visual Studio Code."), ToolRequest("application", "vs code"))
        self.assertEqual(route("Hey LEO, open LinkedIn"), ToolRequest("website", "linkedin"))
        self.assertEqual(route("Search for my resume."), ToolRequest("file_search", "resume"))
        self.assertEqual(route("Tell me my battery percentage?"), ToolRequest("system_info", "battery"))
        self.assertIsNone(route("How do I open LinkedIn?"))

    def test_browser_only_receives_approved_urls(self):
        with (
            patch("tools.browser.installed_windows_browser", return_value=None),
            patch("tools.browser.webbrowser.open", return_value=True) as browser,
        ):
            self.assertIn("linkedin", open_website("linkedin"))
            with self.assertRaisesRegex(ToolError, "approved list"):
                open_website("https://example.org")
            browser.assert_called_once_with("https://www.linkedin.com/", new=2)

    def test_browser_failure_is_reported(self):
        with (
            patch("tools.browser.installed_windows_browser", return_value=None),
            patch("tools.browser.webbrowser.open", return_value=False),
        ):
            with self.assertRaisesRegex(ToolError, "could not open"):
                open_website("youtube")

    def test_only_fixed_executables_are_passed_to_windows(self):
        with tempfile.TemporaryDirectory() as temporary:
            executable = Path(temporary) / "notepad.exe"
            executable.touch()
            with (
                patch("tools.app_launcher.approved_applications", return_value={"notepad": (executable,)}),
                patch("tools.app_launcher.subprocess.Popen") as launch,
            ):
                launch.return_value.wait.return_value = 0
                open_application("notepad")
                with self.assertRaisesRegex(ToolError, "approved list"):
                    open_application("powershell -command foo")
                launch.assert_called_once_with([str(executable)], cwd=executable.parent)

    def test_search_stays_in_selected_root_and_skips_reparse_points(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary).resolve()
            root = base / "selected"
            root.mkdir()
            good = root / "Resume.txt"
            good.touch()
            (base / "OutsideResume.txt").touch()
            blocked = root / "redirected"
            blocked.mkdir()
            (blocked / "RedirectedResume.txt").touch()
            real_lstat = Path.lstat

            def lstat(path):
                return (
                    SimpleNamespace(
                        st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
                    )
                    if path == blocked else real_lstat(path)
                )

            with patch.object(Path, "lstat", lstat):
                self.assertEqual(search_files("resume", (root,)), str(good))
            with self.assertRaisesRegex(ToolError, "search-root"):
                search_files("resume", ())
            with self.assertRaisesRegex(ToolError, "filename"):
                search_files("../resume", (root,))

    def test_system_metrics_expose_only_requested_status(self):
        fake = Mock()
        fake.sensors_battery.return_value = SimpleNamespace(percent=72, power_plugged=True)
        with patch.dict("sys.modules", {"psutil": fake}):
            self.assertEqual(system_info("battery"), "Battery: 72% (plugged in).")
        fake.process_iter.assert_not_called()


class PermissionTests(unittest.TestCase):
    def test_screenshot_must_be_approved(self):
        with (
            patch("core.tool_registry.take_screenshot", return_value="Saved PNG") as capture,
            patch("core.task_executor.audit") as audit,
        ):
            registry = build_registry(())
            request = ToolRequest("screenshot")
            self.assertEqual(execute(request, registry, lambda _: False), "Action canceled.")
            audit.assert_called_once_with("screenshot", "declined")
            capture.assert_not_called()
            self.assertEqual(execute(request, registry, lambda _: True), "Saved PNG")
            capture.assert_called_once_with()
            audit.assert_called_with("screenshot", "completed")

    def test_screenshot_writes_a_real_png_from_mocked_screen_pixels(self):
        from PIL import Image
        from tools.screenshot import take_screenshot

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with (
                patch("tools.screenshot.output_directory", return_value=root),
                patch("PIL.ImageGrab.grab", return_value=Image.new("RGB", (8, 8))) as source,
            ):
                take_screenshot()
            with Image.open(next(root.glob("*.png"))) as result:
                self.assertEqual((result.format, result.size), ("PNG", (8, 8)))
            source.assert_called_once_with(all_screens=False)

    def test_arbitrary_execution_and_unknown_tools_are_rejected(self):
        with self.assertRaisesRegex(ToolError, "Shell execution"):
            route("/run powershell")
        with self.assertRaisesRegex(ToolError, "unavailable"):
            execute(ToolRequest("shell", "powershell"), build_registry(()), Mock())

    def test_audit_contains_only_action_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("core.task_executor.output_directory", return_value=root):
                execute(ToolRequest("file_search", "private-document"), build_registry((root,)), Mock())
            entries = (root / "desktop.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual([json.loads(entry)["outcome"] for entry in entries], ["requested", "completed"])
            self.assertNotIn("private-document", "\n".join(entries))

    def test_model_output_is_never_routed(self):
        with (
            patch("main.OllamaClient") as factory,
            patch("core.application_control.execute") as execution,
            patch("builtins.input", side_effect=["Hello", "/exit"]),
            redirect_stdout(io.StringIO()) as output,
        ):
            factory.return_value.chat.return_value = "Take a screenshot"
            self.assertEqual(main([]), 0)
            execution.assert_not_called()
            self.assertIn("Take a screenshot", output.getvalue())

    def test_terminal_routes_allowed_and_rejects_unknown_actions(self):
        with (
            patch("main.OllamaClient") as factory,
            patch("main.Memory"),
            patch("core.tool_registry.open_website", return_value="Opened YouTube") as browser,
            patch("core.task_executor.audit"),
            patch("builtins.input", side_effect=["LEO, open YouTube", "Open cmd.exe", "/exit"]),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as errors,
        ):
            self.assertEqual(main([]), 0)
            browser.assert_called_once_with("youtube")
            factory.return_value.chat.assert_not_called()
            self.assertIn("Opened YouTube", output.getvalue())
            self.assertIn("outside the approved list", errors.getvalue())
