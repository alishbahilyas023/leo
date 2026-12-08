"""Confirm LEO edits Office files and stages precise attachment approvals."""

import base64
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from integrations.whatsapp.webhook import WhatsAppAssistant
from tools.office import A, R, S, W


class OfficeAndSharingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.client = Mock()
        self.service = WhatsAppAssistant(self.client)
        self.service.roots = (self.root,)
        self.enterContext(patch("core.task_executor.audit"))

    def package(self, filename, entries):
        path = self.root / filename
        with ZipFile(path, "w") as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        return path

    def test_sign_in_routes_to_the_app_and_preserves_safe_search(self):
        with (
            patch("core.application_control.open_claude_app", return_value="Claude requested.") as launch,
            patch("core.application_control.claude_search", return_value="Prompt copied.") as search,
        ):
            self.assertEqual(self.service.text("Sign in to my account in Claude"), "Claude requested.")
            launch.assert_called_once_with({})
            self.assertEqual(self.service.text("Log into my Claude account and search for Python"),
                             "Prompt copied.")
            search.assert_called_once_with({"query": "Python"})
            self.assertEqual(self.service.text("Sign in to Claude with my password and search for Python"),
                             "Claude requested.")
            search.assert_called_once()
        self.client.chat.assert_not_called()

    def approve(self, prompt):
        preview = self.service.text(prompt)
        self.assertIn("/approve ", preview)
        return preview.partition("/approve ")[2].split()[0]

    def test_send_me_finds_document_and_requires_approval_for_own_chat(self):
        (self.root / "new care.docx").write_bytes(b"edited copy")
        self.service.roots = ()
        with patch("tools.office.default_document_roots", return_value=(self.root,)):
            preview = self.service.text("Send me edited file new care on whtsapp")
        self.assertIn("new care.docx", preview)
        self.assertIn("Message yourself", preview)
        self.assertEqual(self.service.text("yes")["recipient"], "self")
        self.assertIsNone(self.service.pending_file)

    @unittest.skipUnless(importlib.util.find_spec("lxml"), "Install requirements-office.txt")
    def test_approved_word_and_powerpoint_replacements_preserve_other_parts(self):
        for name, entry, namespace in (("report.docx", "word/document.xml", W), ("slides.pptx", "ppt/slides/slide1.xml", A)):
            with self.subTest(name=name):
                contents = (f'<root xmlns:x="{namespace[1:-1]}"><x:p><x:r><x:t>Old </x:t></x:r>'
                            '<x:r><x:t>title</x:t></x:r></x:p></root>')
                path = self.package(name, {entry: contents, "unchanged.bin": b"original"})
                original = path.read_bytes()
                code = self.approve(f'Replace "Old title" with "Final title" in "{name}"')
                self.assertEqual(path.read_bytes(), original)
                self.assertIn("saved", self.service.text("/approve " + code))
                with ZipFile(path) as package:
                    self.assertIn(b"Final title", package.read(entry))
                    self.assertEqual(package.read("unchanged.bin"), b"original")

    @unittest.skipUnless(importlib.util.find_spec("lxml"), "Install requirements-office.txt")
    def test_approved_excel_updates_one_cell_and_does_not_create_a_formula(self):
        sheet_entry = "xl/worksheets/foo.xml"
        path = self.package("budget.xlsx", {
            "xl/workbook.xml": (f'<workbook xmlns="{S[1:-1]}" xmlns:r="{R[1:-1]}">'
                                '<sheets><sheet name="Budget" r:id="rId1"/></sheets></workbook>'),
            "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId1" Target="worksheets/foo.xml"/></Relationships>',
            sheet_entry: f'<worksheet xmlns="{S[1:-1]}"><sheetData/></worksheet>',
        })
        code = self.approve("Set cell Budget!B2 to =1+2 in budget.xlsx")
        self.assertIn("Updated Budget!B2", self.service.text("/approve " + code))
        with ZipFile(path) as package:
            xml = package.read(sheet_entry)
        self.assertIn(b'inlineStr', xml)
        self.assertIn(b'=1+2', xml)
        self.assertNotIn(b'<f>', xml)

    def test_whatsapp_attachment_uses_previewed_bytes_once_and_requires_typed_yes(self):
        path = self.root / "private report.pdf"
        path.write_bytes(b"approved content")
        preview = self.service.text('Send "private report.pdf" to +923001234567 via WhatsApp')
        self.assertIn("+923001234567", preview)
        self.assertIn("Type yes", preview)
        path.write_bytes(b"changed after preview")
        self.assertIn("type yes", self.service.reply("yes", voice=True))
        result = self.service.text("yes")
        self.assertEqual(result["recipient"], "923001234567")
        self.assertEqual(base64.b64decode(result["data"]), b"approved content")
        self.assertIsNone(self.service.pending_file)
        self.client.chat.assert_not_called()

    def test_gmail_attachment_cancellation_never_sends(self):
        (self.root / "notes.pdf").write_bytes(b"sample")
        with patch("integrations.whatsapp.webhook.send_gmail_file") as sender:
            self.assertIn("alice@example.com", self.service.text("Send notes.pdf to alice@example.com via Gmail"))
            self.assertIn("canceled", self.service.text("no"))
            sender.assert_not_called()
            self.service.text("Send notes.pdf to alice@example.com via Gmail")
            sender.return_value = "Gmail accepted it."
            self.assertEqual(self.service.text("yes"), "Gmail accepted it.")
            sender.assert_called_once()

    def test_chatgpt_bypasses_qwen_and_clicks_the_visible_send_arrow(self):
        chrome = self.service.automation.chatgpt
        page = Mock(url="https://chatgpt.com/")
        chrome.context = Mock()
        with (
            patch.object(chrome, "run", side_effect=lambda operation, args, cancel: operation(args)),
            patch.object(chrome, "navigate", return_value=page),
        ):
            reply = self.service.text("Search for Python & Excel on ChatGPT")
        self.assertIn("Submitted", reply)
        button = page.locator.return_value.first
        button.fill.assert_called_once_with("Search the web for Python & Excel", timeout=10_000)
        button.click.assert_called_once_with(timeout=6_000)
        self.assertIn("mobile-composer-prompt", page.locator.call_args_list[0].args[0])
        self.assertIn("Send message", page.locator.call_args_list[1].args[0])
        page.wait_for_function.assert_called_once()
        self.client.chat.assert_not_called()

    def test_chatgpt_search_can_resume_after_sign_in_without_duplicate_send(self):
        chrome = self.service.automation.chatgpt
        blocked = Mock(url="https://auth.openai.com/log-in")
        ready = Mock(url="https://chatgpt.com/")
        chrome.context = Mock()
        with (
            patch.object(chrome, "run", side_effect=lambda operation, args, cancel: operation(args)),
            patch.object(chrome, "navigate", side_effect=[blocked, ready]),
        ):
            self.assertIn("Resume ChatGPT search", self.service.text("Search for Python on ChatGPT"))
            blocked.locator.assert_not_called()
            self.assertIn("Submitted", self.service.text("Resume ChatGPT search"))
            ready.locator.return_value.first.click.assert_called_once()
            self.assertIn("no pending", self.service.text("Resume ChatGPT search"))

    def test_open_chatgpt_uses_native_app_and_chrome_is_explicit(self):
        with (
            patch("core.application_control.open_chatgpt_app", return_value="Windows app requested.") as native,
            patch.object(self.service.automation.chatgpt, "run", return_value="Chrome requested.") as chrome,
        ):
            self.assertEqual(self.service.text("Open ChatGPT"), "Windows app requested.")
            native.assert_called_once_with({})
            chrome.assert_not_called()
            self.assertEqual(self.service.text("Open ChatGPT in Chrome"), "Chrome requested.")
            chrome.assert_called_once()
        self.client.chat.assert_not_called()

    def test_claude_uses_the_desktop_app_and_search_copies_the_prompt(self):
        with (
            patch("core.application_control.open_claude_app", return_value="Claude requested.") as launch,
            patch("tools.browser.open_claude_app", return_value="Claude requested.") as launch_search,
            patch("tools.browser.sys.platform", "win32"),
            patch("tools.browser.subprocess.CREATE_NO_WINDOW", 0, create=True),
            patch("tools.browser.subprocess.run") as clipboard,
        ):
            self.assertEqual(self.service.text("Open Claude"), "Claude requested.")
            launch.assert_called_once_with({})
            self.assertIn("Paste the search prompt", self.service.text("Search for Python tutorials on Claude"))
            launch_search.assert_called_once_with({})
            self.assertEqual(clipboard.call_args.kwargs["input"].decode("utf-16"),
                             "Search the web for Python tutorials")
        self.client.chat.assert_not_called()

    def test_word_document_lookup_supports_partial_names_and_followups(self):
        folder = self.root / "team"
        folder.mkdir()
        file = folder / "December Sales Report.docx"
        file.touch()
        with patch("tools.office.open_application", return_value="Word opened it.") as launch:
            self.assertEqual(self.service.text("Open the sales report in Word"), "Word opened it.")
            self.assertEqual(self.service.text("Open that file"), "Word opened it.")
            launch.assert_called_with("word", file)
            another = self.root / "November Sales Report.docx"
            another.touch()
            self.assertIn("Several documents match", self.service.text("Open the sales report in Word"))
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(self.service.text("Open December Sales Report.docx"), "Word opened it.")
            launch.assert_called_with("word", file)
        self.client.chat.assert_not_called()

    def test_default_document_folders_allow_open_but_not_edit_or_share(self):
        self.service.roots = ()
        folder = self.root / "fyp documentation"
        folder.mkdir()
        file = folder / "Driving care last.docx"
        file.touch()
        with (
            patch("tools.office.default_document_roots", return_value=(self.root,)),
            patch("tools.office.open_application", return_value="Word opened it.") as launch,
        ):
            self.assertEqual(self.service.text("Open the file Driving Care in Word"), "Word opened it.")
            self.assertEqual(self.service.text("Open that file"), "Word opened it.")
            launch.assert_called_with("word", file)
            self.assertIn("Select a folder", self.service.text(f'Replace "old" with "new" in "{file}"'))
            self.assertIn("Select a folder", self.service.text(f'Send "{file}" to +923001234567 via WhatsApp'))
        self.assertIsNone(self.service.pending_file)

    def test_save_this_file_uses_last_opened_path_and_wont_overwrite(self):
        source = self.root / "Driving Care.docx"
        source.write_bytes(b"saved version")
        command = "Save this file with the name of new care"
        self.assertIn("open the Office file first", self.service.text(command))
        with patch("tools.office.open_application", return_value="Opened."):
            self.service.text("Open Driving Care in Word")
        code = self.approve(command)
        target = self.root / "new care.docx"
        self.assertFalse(target.exists())
        self.assertEqual(self.service.text("/approve " + code), "Saved a copy as new care.docx.")
        self.assertEqual(target.read_bytes(), source.read_bytes())
        self.assertIn("already exists", self.service.text(command))
        self.client.chat.assert_not_called()
