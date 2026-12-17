"""Read bounded local attachments and retrieve citation passages offline."""

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from time import monotonic
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from desktop.workspace_store import Attachment
from security.permissions import ToolError

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TEXT = 400_000
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}
_STOP = set("the a an from for and or to in of this that at is are was were be it i my we as about by on with what when where which who how me tell please document file say says does can you".split())
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read_attachment(path: Path, cancel=None) -> Attachment:
    try:
        if not path.is_file():
            raise ToolError("Choose a regular local file.")
        with path.open("rb") as file:
            raw = file.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise ToolError("LEO could not read the selected file.") from exc
    if len(raw) > MAX_FILE_BYTES:
        raise ToolError("Files must be at most 8 MiB.")
    extension = path.suffix.lower()
    if extension in IMAGE_TYPES:
        return Attachment(path.name, image=_image(raw))
    if extension in {".txt", ".md", ".csv", ".log"}:
        pages = _lines(raw)
    elif extension == ".pdf":
        pages = _pdf(raw, cancel)
    elif extension == ".docx":
        pages = _word(raw)
    else:
        raise ToolError("Choose a TXT, Markdown, CSV, log, PDF, DOCX or supported image file.")
    if not any(text.strip() for _, text in pages):
        raise ToolError("This file has no extractable text. Scanned PDFs need OCR first.")
    if sum(len(text) for _, text in pages) > MAX_TEXT:
        raise ToolError("This file contains too much text. Attach a shorter excerpt.")
    return Attachment(path.name, tuple(pages))


def _lines(raw):
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeError as exc:
        raise ToolError("Save text files with UTF-8 encoding before attaching them.") from exc
    return [(f"line {number}", line) for number, line in enumerate(lines, 1) if line.strip()]


def _pdf(raw, cancel):
    """Extract in a bounded child process with no external decoder path."""
    environment = dict(os.environ)
    environment["PATH"] = ""
    command = [sys.executable, "-I", str(Path(__file__).with_name("pdf_reader.py").resolve())]
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=environment,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
            deadline = monotonic() + 30
            data = raw
            while True:
                if (cancel is not None and cancel.is_set()) or monotonic() >= deadline:
                    child.kill()
                    raise ToolError("PDF import was canceled or exceeded 30 seconds.")
                try:
                    output, _ = child.communicate(data, timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    data = None
        result = json.loads(output)
    except (OSError, ValueError) as exc:
        raise ToolError("This PDF could not be read.") from exc
    if "error" in result:
        raise ToolError(result["error"])
    return result["pages"]


def _word(raw):
    try:
        with ZipFile(BytesIO(raw)) as document:
            entry = document.getinfo("word/document.xml")
            if entry.file_size > 2 * 1024 * 1024:
                raise ToolError("This DOCX has too much text. Attach a shorter excerpt.")
            root = ElementTree.fromstring(document.read(entry))
    except (KeyError, RuntimeError, BadZipFile, ElementTree.ParseError) as exc:
        raise ToolError("This DOCX could not be read.") from exc
    return [(f"paragraph {number}", "".join(t.text or "" for t in paragraph.iter(_W + "t")))
            for number, paragraph in enumerate(root.iter(_W + "p"), 1)]


def _image(raw):
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width * image.height > 16_000_000:
                raise ToolError("Resize the image to at most 16 megapixels before attaching it.")
            image = ImageOps.exif_transpose(image)
            image.thumbnail((768, 768))
            output = BytesIO()
            image.convert("RGB").save(output, format="JPEG", quality=85)
            return output.getvalue()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ToolError("This image could not be decoded.") from exc


@dataclass(frozen=True)
class Passage:
    name: str
    location: str
    excerpt: str

    def cite(self, index):
        return f"[S{index}] {self.name}, {self.location}\n{self.excerpt}"


def retrieve(attachments, question, *, context=""):
    """Find up to three short passages ranked on informative word matches."""
    terms = set(_WORD.findall(question.casefold())) - _STOP
    prior = set(_WORD.findall(context.casefold())) - _STOP
    matches = []
    for attachment in attachments:
        for location, text in attachment.pages:
            clean = " ".join(text.split())
            for index in range(0, len(clean), 420):
                excerpt = clean[index:index + 510]
                words = set(_WORD.findall(excerpt.casefold()))
                score = 4 * len(terms & words) + len(prior & words)
                if score:
                    matches.append((score, Passage(attachment.name, location, excerpt)))
    matches.sort(key=lambda match: match[0], reverse=True)
    return [passage for _, passage in matches[:3]]
