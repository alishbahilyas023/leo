"""Headless tests of the Qt interface and its worker boundaries."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import time
from unittest.mock import Mock, patch

try:
    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLineEdit, QPushButton
except ImportError:
    QApplication = None
else:
    from desktop.badge import LeoBadge
    from desktop.session import DesktopSession
    from desktop.window import LeoWindow


@unittest.skipIf(QApplication is None, "Install requirements-gui.txt for Qt tests")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(["LEO test"])

    def setUp(self):
        self.enterContext(patch("desktop.activity.activity_directory", return_value=None))
        self.enterContext(patch("desktop.window.speak"))
        self.enterContext(patch("desktop.codex_info.snapshot", return_value=({}, "Test model")))
        self.enterContext(patch("desktop.updates.load", return_value=None))
        self.enterContext(patch("desktop.window.SileroStream"))
        self.enterContext(patch("desktop.window.Microphone.status"))
        self.enterContext(patch("desktop.window.VoiceTiming.log"))
        self.client = Mock(model="qwen2.5:1.5b")
        self.client.chat.return_value = "Hello from Qwen."
        self.session = DesktopSession(self.client)
        self.enterContext(patch.object(self.session.dual_stt, "prepare"))
        self.window = LeoWindow(self.session)
        self.enterContext(patch.object(self.window.playback, "warm"))
        self.window.show()
        self.addCleanup(self.close_window)
        self.wait_until(
            lambda: self.window.worker is None and self.window.model_status.text().endswith("ready")
        )

    def wait_until(self, condition):
        for _ in range(300):
            if condition():
                return
            QTest.qWait(10)
        self.fail("The desktop operation did not finish")

    def close_window(self):
        self.window.close()
        self.wait_until(lambda: self.window.worker is None)

    def test_chat_runs_off_ui_thread_and_sidebar_remains_usable(self):
        release = Event()
        self.addCleanup(release.set)
        self.client.chat.side_effect = lambda _: release.wait(2) and "The result."
        self.window.prompt.setText("Hello")
        self.window.send.click()
        self.window.nav_buttons[3].click()
        self.assertEqual(self.window.pages.currentIndex(), 3)
        self.assertIsNotNone(self.window.worker)
        release.set()
        self.wait_until(lambda: self.window.worker is None)
        self.assertIn("The result.", self.window.history.toPlainText())

    def test_computer_control_declined_action_does_not_reach_windows(self):
        from PySide6.QtWidgets import QMessageBox
        from tools.window_accessibility import Control

        page = self.window.computer_control
        page.targets.addItem("Local test window", (10, 20, "Local test window"))
        page.window = page.targets.currentData()
        page.controls = [Control((1, 2), "Submit form", "button", (0, 0, 10, 10))]
        with patch("desktop.computer_control.QMessageBox.exec", return_value=QMessageBox.StandardButton.No), \
                patch("desktop.computer_control.run") as native:
            page.submit("click 1")
        native.assert_not_called()
        self.assertIsNone(page.worker)

    def test_active_app_question_uses_the_selected_windows_labels(self):
        from tools.window_accessibility import Control

        page = self.window.computer_control
        self.assertTrue(page.select_active_window((11, 21, "Newly installed app")))
        self.client.stream_chat.return_value = iter(["Use the Search button."])
        with patch("desktop.computer_control.run", return_value=[Control((1,), "Search", "button", (0, 0, 1, 1))]) as native:
            page.submit("How do I find a note?")
            self.wait_until(lambda: page.worker is None)
        self.assertEqual(native.call_args.args[:2], ((11, 21, "Newly installed app"), "inspect"))
        self.assertIn("Search (button)", self.client.stream_chat.call_args.args[0][-1]["content"])
        self.assertEqual(page.answer.toPlainText(), "Use the Search button.")

    def test_windows_utility_requests_bypass_chat_in_each_desktop_page(self):
        control = self.window.computer_control
        workspace = self.window.workspace
        with patch("core.tool_registry.open_application", side_effect=lambda name: f"Opened {name}.") as launch, \
                patch.object(self.session.memory, "record_task"):
            control.submit("Open a task manager")
            self.wait_until(lambda: control.worker is None)
            self.assertEqual(control.status.text(), "Opened task manager.")

            workspace.prompt.setText("Open paints")
            workspace._submit()
            self.wait_until(lambda: workspace.worker is None)
            self.assertEqual(workspace.status.text(), "Opened paint.")

            self.window.command("Could you please launch Task Manager?")
            self.wait_until(lambda: self.window.worker is None)
            self.assertIn("Opened task manager.", self.window.history.toPlainText())
        self.assertEqual([call.args[0] for call in launch.call_args_list], ["task manager", "paint", "task manager"])
        self.client.chat.assert_not_called()
        self.client.stream_chat.assert_not_called()

    def test_named_control_requires_approval_and_uses_the_inspected_control(self):
        from tools.window_accessibility import Control

        page = self.window.computer_control
        window = (11, 21, "Newly installed app")
        control = Control((1,), "Save draft", "button", (0, 0, 1, 1))
        self.assertTrue(page.select_active_window(window))
        with patch.object(page, "approve", side_effect=(False, True)) as approve, \
                patch("desktop.computer_control.run", side_effect=([control], [control], "Invoked")) as native:
            page.submit('click "Save draft"')
            self.wait_until(lambda: page.worker is None)
            self.assertEqual(native.call_count, 1)
            page.submit('click "Save draft"')
            self.wait_until(lambda: page.worker is None)
        self.assertIn("Save draft", approve.call_args.args[1])
        self.assertEqual(native.call_args.args[:3], (window, "click", control))

    def test_notification_previews_and_refresh_lifecycle(self):
        dashboard = self.window.dashboard
        mail, github = dashboard.feeds
        self.window.open_dashboard()
        self.wait_until(lambda: all(feed.pending is None for feed in dashboard.feeds))
        self.assertEqual(mail.state.text(), "NOT CONNECTED")
        self.assertTrue(dashboard.poll.isActive())
        with patch("desktop.updates.load", return_value="test"), \
                patch("desktop.updates.access_token", return_value="read"), \
                patch("desktop.updates.list_messages", return_value=[
                    ("123", "Ada <ada@example.org>", "<b>Meeting</b>", "")
                ]) as messages, patch("desktop.updates.github_get", return_value=[
                    {"repository": {"full_name": "org/project"}, "subject": {"title": "Review"}}
                ]):
            dashboard.refresh_feeds()
            self.wait_until(lambda: all(feed.pending is None for feed in dashboard.feeds))
            messages.assert_called_once_with("is:unread", "read")
            self.assertIn("<b>Meeting</b>", mail.body.toPlainText())
            self.assertIn("org/project", github.body.toPlainText())
        self.window.open_workspace()
        self.assertFalse(dashboard.poll.isActive())

    def test_dashboard_telemetry(self):
        from desktop.telemetry import rates
        self.assertEqual(rates((1, 100, 200), (3, 2148, 1224)), (1, .5))
        self.assertIsNone(rates((1, 100, 200), (3, 0, 0)))
        self.window.open_dashboard()
        dashboard = self.window.dashboard
        dashboard.range_box.setCurrentIndex(1)
        self.assertEqual([chart.seconds for chart in dashboard.charts], [300, 300])
        dashboard.range_box.setCurrentIndex(0)
        self.assertEqual([chart.seconds for chart in dashboard.charts], [60, 60])

    def test_wake_fronts_dashboard_and_announces_mail_once(self):
        self.window._update("dashboard", "")
        dashboard = self.window.dashboard
        self.assertIs(self.window.pages.currentWidget(), self.window.dashboard_page)
        self.wait_until(lambda: dashboard.feeds[0].pending is None)
        rows = [("ab", "Ada <ada@example.org>", "Project review", "")]
        with patch.object(self.window, "announce_mail") as announce:
            with patch.object(dashboard.announce, "isChecked", return_value=True):
                for _ in range(2):
                    dashboard.receive_mail(rows)
                    dashboard._refresh()
            announce.assert_called_once()
            self.assertIn("Project review", announce.call_args.args[0])

    def test_dashboard_brain_tracks_activity_only_while_visible(self):
        self.window.open_dashboard()
        dashboard = self.window.dashboard
        self.assertTrue(dashboard.emblem.pulse.isActive())
        self.assertEqual(dashboard.emblem.frames.width(), 12 * 192)
        self.assertEqual(dashboard.emblem.frames.height(), 12 * 192)
        before = dashboard.emblem.grab().toImage()
        dashboard.emblem.advance()
        self.assertNotEqual(before, dashboard.emblem.grab().toImage())
        with patch("desktop.dashboard.is_leo_active", return_value=True):
            dashboard._sync_activity()
            self.assertTrue(dashboard.emblem.busy)
            self.assertTrue(dashboard.emblem.pulse.isActive())
            self.assertIn("ACTIVE", dashboard.signal.text())
            self.window.open_workspace()
            self.assertFalse(dashboard.emblem.pulse.isActive())

    def test_dashboard_links_open_existing_pages_and_stop_health_polling(self):
        self.window.open_dashboard()
        dashboard = self.window.dashboard
        self.assertTrue(dashboard.samples.isActive())
        dashboard.cards[0].findChild(QPushButton).click()
        self.assertIs(self.window.pages.currentWidget(), self.window.computer_control)
        self.assertFalse(dashboard.samples.isActive())
        self.window.open_dashboard()
        dashboard.cards[2].findChild(QPushButton).click()
        self.assertEqual(self.window.pages.currentIndex(), 2)

    def test_badge_animates_for_a_whatsapp_pulse_and_stops_when_it_expires(self):
        with TemporaryDirectory() as folder:
            badge = LeoBadge()
            self.addCleanup(badge.close)
            badge.activity_path = Path(folder)
            badge.show()
            still = badge.grab().toImage()
            marker = badge.activity_path / "whatsapp.pulse"
            marker.touch()
            self.wait_until(lambda: badge.angle > 12)
            rotating = badge.grab().toImage()
            self.assertNotEqual(still, rotating)
            self.assertEqual(badge.width(), 144)
            def warmth(image):
                pixel = image.pixelColor(72, 72)
                return pixel.red() - pixel.blue()

            self.assertLess(warmth(still), 0)
            self.assertGreater(warmth(rotating), 0)
            self.wait_until(lambda: badge.angle > 40)
            self.assertNotEqual(rotating, badge.grab().toImage())
            old = time() - 5
            os.utime(marker, (old, old))
            self.wait_until(lambda: not badge.spin_timer.isActive())
            self.assertEqual(badge.angle, 0)
            self.assertEqual(still, badge.grab().toImage())
            (badge.activity_path / "desktop.pulse").touch()
            self.wait_until(lambda: badge.angle > 12)
            self.assertGreater(warmth(badge.grab().toImage()), 0)

    def test_hold_to_talk_dispatches_transcript_and_speaks_reply(self):
        def recording(release, *, timeout):
            release.wait(1)
            return b"captured"

        with (
            patch("desktop.window.Microphone") as mic,
            patch.object(self.session, "transcribe", return_value="Hello from microphone") as transcript,
            patch("desktop.window.speak") as speak,
        ):
            mic.return_value.record_until.side_effect = recording
            self.window.language.setCurrentText("Urdu")
            self.window._start_record()
            self.wait_until(lambda: mic.return_value.record_until.called)
            self.window._release_record()
            self.wait_until(lambda: self.window.worker is None)
        transcript.assert_called_once_with(b"captured", "Urdu")
        self.assertIn("You · voice\nHello from microphone", self.window.history.toPlainText())
        self.assertIn("Hello from Qwen.", self.window.history.toPlainText())
        self.assertEqual(speak.call_args.args, ("Hello from Qwen.",))

    def test_wake_can_be_disarmed(self):
        with patch("desktop.window.listen_for_wake_word") as wake, patch("desktop.window.record_speech") as capture:
            wake.side_effect = lambda *, cancel: cancel.wait(2) and False
            self.window.wake.setChecked(True)
            self.wait_until(lambda: wake.called)
            self.assertIn("Listening", self.window.status.text())
            self.window.wake.setChecked(False)
            self.wait_until(lambda: self.window.worker is None)
        self.assertEqual(wake.call_count, 1)
        capture.assert_not_called()

    def test_wake_transcript_dispatches_to_qwen_once(self):
        from time import monotonic
        from voice.dual_stt import Transcript
        from voice.endpoint import AudioFrame, Utterance

        active_turn = Mock()
        active_turn.select.return_value = Transcript("What time is it?", "whisper")
        thinking, release = Event(), Event()
        self.addCleanup(release.set)

        def stream(*_):
            thinking.set()
            release.wait(2)
            yield "A test reply."

        self.client.stream_chat.side_effect = stream
        self.window.speech.setChecked(False)

        def capture(*_, on_listening, on_frames, **kwargs):
            on_listening()
            frames = (AudioFrame(monotonic(), b"\0" * 1024),)
            on_frames(frames)
            return Utterance(frames, monotonic())

        calls = []

        def wake(*, cancel):
            calls.append(True)
            return True if len(calls) == 1 else cancel.wait(2) and False

        with (
            patch.object(self.session.dual_stt, "turn", return_value=active_turn),
            patch("desktop.window.listen_for_wake_word", side_effect=wake),
            patch("desktop.window.record_speech", side_effect=capture) as microphone,
        ):
            self.window.wake.setChecked(True)
            self.wait_until(thinking.is_set)
            self.assertEqual(len(calls), 1)
            release.set()
            self.wait_until(lambda: len(calls) == 2)
            self.window.wake.setChecked(False)
            self.wait_until(lambda: self.window.worker is None)
        microphone.assert_called_once()
        active_turn.select.assert_called_once()
        self.client.stream_chat.assert_called_once()
        self.assertIn("A test reply.", self.window.history.toPlainText())

    def test_typed_chat_pauses_and_rearms_wake_mode(self):
        with patch("desktop.window.listen_for_wake_word") as wake:
            wake.side_effect = lambda *, cancel: cancel.wait(2) and False
            self.window.wake.setChecked(True)
            self.wait_until(lambda: wake.call_count == 1)
            self.window.prompt.setText("Typed while listening")
            self.window.send.click()
            self.wait_until(lambda: wake.call_count == 2)
            self.assertIn("Hello from Qwen.", self.window.history.toPlainText())
            self.window.wake.setChecked(False)
            self.wait_until(lambda: self.window.worker is None)

    def test_sensitive_action_requires_typed_yes(self):
        def ask_for_confirmation(_, confirm):
            return "approved" if confirm("Sensitive action") else "declined"

        def approve():
            dialog = QApplication.activeModalWidget()
            if dialog is None:
                QTimer.singleShot(10, approve)
                return
            buttons = dialog.findChild(QDialogButtonBox)
            ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
            self.confirm_was_disabled = not ok.isEnabled()
            dialog.findChild(QLineEdit).setText("yes")
            ok.click()

        with patch.object(self.session, "respond", side_effect=ask_for_confirmation):
            self.window.command("/memory backup", "memory")
            QTimer.singleShot(10, approve)
            self.wait_until(lambda: self.window.worker is None)
        self.assertTrue(self.confirm_was_disabled)
        self.assertEqual(self.window.memory_output.toPlainText(), "approved")

    def test_existing_integration_is_available_on_its_page(self):
        with patch("desktop.session.handle_github", return_value="owner/project") as github:
            self.window.command("/github repos", "integrations")
            self.wait_until(lambda: self.window.worker is None)
        github.assert_called_once_with("repos")
        self.assertEqual(self.window.integration_output.toPlainText(), "owner/project")
