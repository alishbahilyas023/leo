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

    def approve(self, prompt):
        preview = self.service.text(prompt)
        self.assertIn("/approve ", preview)
        return preview.partition("/approve ")[2].split()[0]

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

    def test_chatgpt_bypasses_qwen_and_encodes_query(self):
        with patch("tools.browser._open_browser", return_value="Opened") as browser:
            self.assertEqual(self.service.text("Search for Python & Excel on ChatGPT"), "Opened")
            browser.assert_called_once_with("your ChatGPT search",
                                            "https://chatgpt.com/?q=Python+%26+Excel&hints=search")
        self.client.chat.assert_not_called()
