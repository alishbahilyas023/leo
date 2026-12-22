"""Test the private listener and the actual Opus codec without a WhatsApp account."""

import http.client
import json
import unittest
import wave
from io import BytesIO
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

from integrations.whatsapp.audio import decode_note, encode_opus
from integrations.whatsapp.webhook import WhatsAppAssistant, make_server
from security.permissions import ToolError
from tools.window_accessibility import Control
from voice.microphone import VoiceError


class WhatsAppTests(unittest.TestCase):
    def test_common_app_requests_skip_model_planning(self):
        client = Mock()
        service = WhatsAppAssistant(client)
        with (
            patch.object(service.automation, "run", return_value="Done") as browser,
            patch("integrations.whatsapp.webhook.execute", return_value="Done") as legacy,
            patch("integrations.whatsapp.webhook.handle_github", return_value="Commits") as github,
        ):
            self.assertEqual(service.text("Open YouTube and search for Python tutorials"), "Done")
            self.assertEqual(browser.call_args.args[0][0].name, "youtube.search")
            self.assertEqual(service.text("Find Python jobs in Pakistan on LinkedIn"), "Done")
            self.assertEqual(legacy.call_args.args[0].argument, "Python jobs in Pakistan")
            self.assertEqual(service.text("Show me the latest commits for alishbahilyas023/leo"), "Commits")
            github.assert_called_once_with("commits alishbahilyas023/leo")
        client.chat.assert_not_called()

    def test_phone_approval_is_required_and_single_use_for_desktop_changes(self):
        service = WhatsAppAssistant(Mock())
        with (
            patch("core.application_control.system_volume", return_value="Volume set.") as change,
            patch("core.task_executor.audit"),
        ):
            self.assertIn("Type /preview", service.reply("Set Windows volume to 30", voice=True))
            preview = service.text("/preview")
            self.assertIn("30", preview)
            command = preview.split("Type ", 1)[1].split(" within", 1)[0]
            change.assert_not_called()
            self.assertEqual(service.text(command), "Volume set.")
            change.assert_called_once_with(30)
            self.assertIn("No pending", service.text(command))

    def test_installed_app_launch_uses_a_unique_start_menu_name(self):
        client = Mock()
        service = WhatsAppAssistant(client)
        with (patch("tools.app_launcher.sys.platform", "win32"),
              patch("tools.app_launcher.start_apps", return_value="[]") as list_apps,
              patch("tools.app_launcher.os.startfile", create=True) as shell,
              patch("core.task_executor.audit")):
            self.assertIn("no app named", service.text("Open Example Notes"))
            list_apps.return_value = json.dumps([{"Name": "Example Notes", "AppID": "Example.Notes_123!App"}])
            self.assertIn("open Example Notes", service.reply("LEO, open my Example Notes app", voice=True))
            shell.assert_called_once_with(r"shell:AppsFolder\Example.Notes_123!App")
            shell.reset_mock()
            list_apps.return_value = json.dumps([
                {"Name": "Example Notes", "AppID": "Example.Notes_123!App"},
                {"Name": "Example Notes", "AppID": "Example.Notes_456!App"},
            ])
            self.assertIn("multiple apps", service.text("Open Example Notes"))
            self.assertIn("outside the approved list", service.text("Open cmd.exe"))
            shell.assert_not_called()
        client.chat.assert_not_called()

    def test_app_controls_discover_and_pin_the_target_until_single_use_approval(self):
        service = WhatsAppAssistant(Mock())
        window = (10, 20, "Untitled - Example Notes")
        editor = Control((8,), "Text editor", "edit", (0, 0, 100, 10), ("type",))
        with (patch("integrations.whatsapp.app_controls.open_windows", return_value=[window]),
              patch("integrations.whatsapp.app_controls.run", side_effect=([editor], [editor], "Text verified")) as native,
              patch("core.task_executor.audit")):
            self.assertIn('"Text editor"', service.text("What can I do in Example Notes?"))
            preview = service.text('Type "test text" into "Text editor" in Example Notes')
            self.assertIn("Untitled - Example Notes", preview)
            command = preview.split("Type /approve ", 1)[1].split(" ", 1)[0]
            self.assertEqual(native.call_count, 2)
            self.assertEqual(service.text(f"/approve {command}"), "Text verified")
            self.assertEqual(native.call_args.args[:4], (window, "type", editor, "test text"))
            self.assertIn("No pending", service.text(f"/approve {command}"))
        service.assistant.client.chat.assert_not_called()

    def test_app_controls_decline_ambiguous_windows_and_labels(self):
        service = WhatsAppAssistant(Mock())
        first = (10, 20, "One - Example Notes")
        second = (11, 20, "Two - Example Notes")
        save = Control((8,), "Save", "button", (0, 0, 100, 10), ("click",))
        other_save = Control((9,), "Save", "button", (0, 0, 10, 10), ("click",))
        with (patch("integrations.whatsapp.app_controls.open_windows", return_value=[first, second]),
              patch("integrations.whatsapp.app_controls.run", return_value=[save, other_save]) as native):
            self.assertIn("multiple windows", service.text("Click Save in Example Notes"))
            native.assert_not_called()
            self.assertIn("unique label", service.text('Click "Save" in "One - Example Notes"'))
            self.assertEqual(native.call_args.args[:2], (first, "discover"))
            self.assertIn("No pending", service.text("/preview"))

    def test_account_commands_require_text_and_explicit_email_confirmation(self):
        service = WhatsAppAssistant(Mock())
        preview = "To: example@example.com\n\nThank you.\n\nSend this exact reply through Gmail?"
        approvals = []

        def gmail(command, confirm):
            self.assertEqual(command, "send")
            approvals.append(confirm(preview))
            return "Gmail accepted the reply." if approvals[-1] else "Send canceled."

        with patch.object(service.gmail, "run", side_effect=gmail):
            self.assertIn("Type /gmail", service.reply("/gmail send", voice=True))
            result = service.text("/gmail send")
            self.assertIn(preview, result)
            self.assertEqual(approvals, [False])
            command = result.split("type ", 1)[1].split(" within", 1)[0]
            self.assertEqual(service.text(command), "Gmail accepted the reply.")
            self.assertIn("invalid or expired", service.text(command))
            self.assertEqual(approvals, [False, True])

    def test_browser_searches_use_fixed_origins_and_encoded_parameters(self):
        service = WhatsAppAssistant(Mock())
        with patch("tools.browser._open_browser", return_value="Window requested") as browser, \
                patch("core.task_executor.audit"):
            service.text("Open https://youtu.be/dQw4w9WgXcQ?si=test")
            self.assertEqual(browser.call_args.args[1],
                             "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            service.text("Search LinkedIn jobs for Python developer")
            self.assertEqual(browser.call_args.args[1],
                             "https://www.linkedin.com/jobs/search/?keywords=Python+developer")

    def test_voice_request_searches_and_plays_in_one_turn(self):
        client = Mock()
        service = WhatsAppAssistant(client)
        chrome = service.automation.chrome
        service.transcriber = Mock(**{
            "transcribe_pcm.return_value": "Hey Leo, open YouTube and play Shape of You by Ed Sheeran.",
        })
        rows = [
            {"title": "Unrelated song", "channel": "Ed Sheeran", "href": "https://youtu.be/dQw4w9WgXcQ"},
            {"title": "Shape of You (Official Music Video)", "channel": "Ed Sheeran",
             "href": "https://www.youtube.com/watch?v=JGwWNGJdvx8"},
        ]
        with (
            patch("integrations.whatsapp.webhook.decode_note", return_value=b"pcm"),
            patch("integrations.whatsapp.webhook.synthesize_note", return_value=b"OggSreply") as tts,
            patch("core.task_executor.audit"),
            patch.object(chrome, "run", side_effect=lambda operation, args, cancel: operation(args)),
            patch.object(chrome, "youtube_search") as search,
            patch.object(chrome, "youtube_results") as results,
            patch.object(chrome, "youtube_video") as play,
        ):
            results.return_value.evaluate_all.return_value = rows
            self.assertEqual(service.voice(b"note"), b"OggSreply")
            search.assert_called_once_with({"query": "Shape of You by Ed Sheeran"})
            play.assert_called_once_with({"id": "JGwWNGJdvx8"})
            tts.assert_called_once_with("Started YouTube playback for Shape of You (Official Music Video).")
            results.return_value.evaluate_all.return_value = rows[:1]
            play.reset_mock()
            self.assertIn("found no clear match", service.text("Play Shape of You by Ed Sheeran on YouTube"))
            play.assert_not_called()
        client.chat.assert_not_called()

    def test_text_opens_youtube_and_returns_the_browser_result(self):
        client = Mock()
        service = WhatsAppAssistant(client)
        executable = Path("chrome.exe")
        with (
            patch("tools.browser.sys.platform", "win32"),
            patch("tools.browser.installed_windows_browser", return_value=("Chrome", executable)),
            patch("tools.browser.subprocess.Popen") as browser,
            patch("core.task_executor.audit"),
        ):
            browser.return_value.wait.return_value = 0
            self.assertEqual(service.text("Open theyoutube"), "Requested a new Chrome window for youtube.")
        browser.assert_called_once_with(["chrome.exe", "--new-window", "https://www.youtube.com/"])
        client.chat.assert_not_called()

    def test_voice_command_routes_the_transcript_and_speaks_the_error(self):
        client = Mock()
        service = WhatsAppAssistant(client)
        service.transcriber = Mock(**{"transcribe_pcm.return_value": "Can you open You Tube?"})
        with (
            patch("integrations.whatsapp.webhook.decode_note", return_value=b"pcm"),
            patch("integrations.whatsapp.webhook.synthesize_note", return_value=b"OggSreply") as tts,
            patch("integrations.whatsapp.webhook.execute", side_effect=ToolError("Browser unavailable")) as run,
        ):
            self.assertEqual(service.voice(b"note"), b"OggSreply")
        self.assertEqual(run.call_args.args[0].argument, "youtube")
        tts.assert_called_once_with("Browser unavailable")
        client.chat.assert_not_called()

    def test_sensitive_actions_stay_local_and_chat_cannot_dispatch_tools(self):
        client = Mock(**{"chat.return_value": "Hello"})
        service = WhatsAppAssistant(client)
        with patch("integrations.whatsapp.webhook.execute") as run:
            self.assertIn("Use LEO on the laptop", service.text("Take a screenshot"))
            self.assertIn("Shell execution is unavailable", service.text("/exec example"))
            self.assertEqual(service.text("Hello"), "Hello")
        run.assert_not_called()
        self.assertEqual(client.chat.call_args.args[0][0]["role"], "system")

    def test_real_opus_round_trip(self):
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(32_000))
        opus = encode_opus(buffer.getvalue())
        self.assertTrue(opus.startswith(b"OggS"))
        self.assertEqual(len(decode_note(opus)), 32_000)
        with self.assertRaises(VoiceError):
            decode_note(b"invalid audio")


    def test_harry_news_request_queues_for_text_and_voice(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        service = WhatsAppAssistant(Mock())
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"LOCALAPPDATA": directory}):
            self.assertIn("checking the latest PSX news", service.text("harry keepme update"))
            with patch("integrations.whatsapp.webhook.decode_note", return_value=b"pcm"), \
                 patch.object(service.transcriber, "transcribe_pcm", return_value="Harry, keep me updated!"), \
                 patch("integrations.whatsapp.webhook.synthesize_note", return_value=b"spoken ack") as synthesize:
                self.assertEqual(service.voice(b"fixture"), b"spoken ack")
                self.assertIn("checking the latest PSX news", synthesize.call_args.args[0])
            commands = list((Path(directory) / "LEO" / "whatsapp" / "psx-news" / "commands").glob("*.command.json"))
            self.assertEqual(len(commands), 2)
            for command in commands:
                packet = json.loads(command.read_text(encoding="utf-8"))
                self.assertEqual(set(packet), {"id", "requested_at"})
                self.assertEqual(command.name, packet["id"] + ".command.json")

    def test_voice_uses_english_whisper_and_returns_audio(self):
        service = WhatsAppAssistant(Mock())
        service.assistant = Mock(**{"ask.return_value": "This is the answer."})
        service.transcriber = Mock(**{"transcribe_pcm.return_value": "Hello"})
        with (
            patch("integrations.whatsapp.webhook.decode_note", return_value=b"pcm"),
            patch("integrations.whatsapp.webhook.synthesize_note", return_value=b"OggSreply") as tts,
        ):
            self.assertEqual(service.voice(b"note"), b"OggSreply")
        service.transcriber.transcribe_pcm.assert_called_once_with(b"pcm", "en", endpointed=True)
        tts.assert_called_once_with("This is the answer.")

    def test_webhook_requires_token_and_returns_matched_content_type(self):
        service = Mock(**{"text.return_value": "Hello", "voice.return_value": b"OggSreply"})
        with make_server("test-token", service) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                def send(path, media, body, token="test-token"):
                    request = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    try:
                        request.request("POST", path, body, {
                            "Authorization": f"Bearer {token}", "Content-Type": media,
                        })
                        with request.getresponse() as response:
                            return response.status, response.getheader("Content-Type"), response.read()
                    finally:
                        request.close()

                self.assertEqual(send("/v1/prompt", "application/json", b"", "bad")[0], 401)
                self.assertEqual(send("/v1/voice", "text/plain", b"")[0], 415)
                self.assertEqual(send("/v1/prompt", "application/json", b'{"prompt": ""}')[0], 400)
                status, media, body = send("/v1/prompt", "application/json", b'{"prompt": "Hi"}')
                self.assertEqual((status, media, json.loads(body)), (200, "application/json", {"reply": "Hello"}))
                self.assertEqual(send("/v1/voice", "audio/ogg", b"OggS"), (200, "audio/ogg; codecs=opus", b"OggSreply"))
            finally:
                server.shutdown()
                worker.join(timeout=3)
        service.text.assert_called_once_with("Hi")
        service.voice.assert_called_once_with(b"OggS")
