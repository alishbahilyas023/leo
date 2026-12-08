"""Bounded edits to approved Office Open XML files, without running Office macros."""

import os
import posixpath
import re
from io import BytesIO
from functools import cached_property
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

from security.permissions import PROJECT, ToolError, is_link_or_reparse
from tools.app_launcher import open_application
from tools.workspace import Workspace

EXTENSIONS = {".docx": "word", ".xlsx": "excel", ".pptx": "powerpoint"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp", ".ico"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAX_FILE = 16 * 1024 * 1024
MAX_PACKAGE = 64 * 1024 * 1024
MAX_REPLACEMENTS = 500
SKIP_LOOKUP_FOLDERS = {"node_modules", "__pycache__", "site-packages"}


def default_document_roots() -> tuple[Path, ...]:
    """Look in normal personal file locations when no folders were configured."""
    home = Path.home()
    locations = [home / folder for folder in ("Downloads", "Documents", "Desktop")]
    one_drive = [home / "OneDrive"]
    one_drive.extend(Path(path) for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
                     if (path := os.environ.get(key)))
    if PROJECT.parent.name.casefold() == "desktop" and PROJECT.parent.parent.name.casefold() == "onedrive":
        one_drive.append(PROJECT.parent.parent)
    for root in one_drive:
        locations.extend(root / folder for folder in ("Documents", "Desktop"))
    roots = []
    for location in locations:
        try:
            if location.is_dir() and not is_link_or_reparse(location.lstat()):
                roots.append(location.resolve(strict=True))
        except OSError:
            continue
    return tuple(dict.fromkeys(roots))


class OfficeFiles:
    def __init__(self, workspace):
        self.workspace = workspace

    @cached_property
    def open_workspace(self):
        return self.workspace if self.workspace.roots else Workspace(default_document_roots())

    def open(self, args, *, paint=False):
        workspace = self.workspace if paint else self.open_workspace
        path = workspace.path(args["path"])
        extension = path.suffix.lower()
        app = "paint" if paint and extension in IMAGE_EXTENSIONS else EXTENSIONS.get(extension) if not paint else None
        if not app or not path.is_file():
            raise ToolError("Choose an approved image file." if paint else "Choose a .docx, .xlsx or .pptx file.")
        return open_application(app, path)

    def resolve_document(self, name, *, app="office", recent=None):
        """Find a unique exact or contextual name in the document opening scope."""
        workspace = self.open_workspace
        extensions = {suffix for suffix, handler in EXTENSIONS.items() if app in {"office", handler}}
        name = name.strip().strip('"“”')
        if name.casefold() in {"it", "that file", "the file", "that document", "the document",
                               "last document", "last file", "same file", "same document"}:
            if recent is None or recent.suffix.lower() not in extensions:
                raise ToolError("Tell me part of the document's name so I can find it.")
            return self.validate_open_path(workspace.path(str(recent)), extensions)
        candidate = Path(name)
        if candidate.is_absolute() or candidate.parent != Path("."):
            return self.validate_open_path(workspace.path(name), extensions)
        if not workspace.roots:
            raise ToolError("I couldn't find the usual document folders on this laptop.")
        wanted = document_words(candidate.stem if candidate.suffix.lower() in extensions else name)
        if not wanted:
            raise ToolError("Tell me a few words from the document's name.")
        matches: dict[Path, int] = {}
        inspected = 0
        for root in workspace.roots:
            for directory, folders, files in os.walk(root, followlinks=False):
                inspected += len(folders) + len(files)
                if inspected > 12000:
                    raise ToolError("Too many files to search. Choose a narrower folder or give the full path.")
                for folder in folders[:]:
                    try:
                        path = Path(directory) / folder
                        if (folder.startswith(".") or folder.casefold() in SKIP_LOOKUP_FOLDERS
                                or is_link_or_reparse(path.lstat())):
                            folders.remove(folder)
                    except OSError:
                        folders.remove(folder)
                for filename in files:
                    path = Path(directory) / filename
                    if filename.startswith("~$") or path.suffix.lower() not in extensions:
                        continue
                    words = document_words(path.stem)
                    if candidate.suffix.lower() in extensions and candidate.suffix.lower() != path.suffix.lower():
                        continue
                    if filename.casefold() == name.casefold():
                        score = 3
                    elif wanted == words:
                        score = 2
                    elif set(wanted).issubset(words):
                        score = 1
                    else:
                        continue
                    try:
                        approved = workspace.path(str(path))
                    except (OSError, ToolError):
                        continue
                    matches[approved] = score
        if not matches:
            raise ToolError("I couldn't find a matching document in the folders I searched. Give me another word from its name.")
        winning_score = max(matches.values())
        best = [path for path, score in matches.items() if score == winning_score]
        if len(best) != 1:
            names = ", ".join(str(path) for path in sorted(best)[:4])
            raise ToolError(f"Several documents match. Which one should I open? {names}")
        return best[0]

    @staticmethod
    def validate_open_path(path, extensions):
        if not path.is_file() or path.suffix.lower() not in extensions:
            raise ToolError("That file doesn't match the requested Office app.")
        return path

    def copy_paths(self, args):
        source = self.selected(args, EXTENSIONS)
        name = args["name"].strip().strip('"“”')
        if not name or any(char in name for char in "/\\:"):
            raise ToolError("Give just the new filename. LEO saves the copy beside the original.")
        suffix = Path(name).suffix
        if suffix and suffix.casefold() != source.suffix.casefold():
            raise ToolError(f"Keep the original {source.suffix} file type.")
        if not suffix:
            name += source.suffix
        return source, self.workspace.path(str(source.with_name(name)), new=True)

    def save_copy(self, args):
        """Copy the saved version to a new filename without replacing an existing file."""
        source, target = self.copy_paths(args)
        with source.open("rb") as handle:
            data = handle.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ToolError("Choose an Office file up to 16 MiB.")
        with target.open("xb") as handle:
            handle.write(data)
        if target.read_bytes() != data:
            raise ToolError("Could not verify the saved copy.")
        return f"Saved a copy as {target.name}."

    def replace(self, args):
        old, new = args["old"], args["new"]
        if old == new or any(char in old + new for char in "\n\r\t"):
            raise ToolError("Provide two different, single-line pieces of text.")

        def edit(package, read_xml):
            updated = {}
            count = 0
            if path.suffix.lower() == ".docx":
                if ("word/settings.xml" in package.namelist()
                        and read_xml("word/settings.xml").find(W + "documentProtection") is not None):
                    raise ToolError("This Word document is protected. Nothing was saved.")
                selected = ["word/document.xml"]
                namespace = W
            else:
                selected = [name for name in package.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
                namespace = A
            for name in selected:
                root = read_xml(name)
                changes = replace_paragraph_text(root, namespace, old, new, MAX_REPLACEMENTS - count)
                if changes:
                    updated[name] = root
                    count += changes
            if not count:
                raise ToolError("That exact text wasn't found in the document body or slides. Nothing was saved.")
            return updated, f"Replaced {count} match{'es' if count != 1 else ''}"

        path = self.selected(args, {".docx", ".pptx"})
        return self.save(path, edit)

    def set_cell(self, args):
        target = re.fullmatch(r"(.+)!([A-Za-z]{1,3})([1-9][0-9]{0,6})", args["cell"])
        if not target:
            raise ToolError("Enter the sheet and one cell, for example Sheet1!B2.")
        sheet, letters, row_number = target.groups()
        column = column_number(letters.upper())
        row_index = int(row_number)
        if column > 16384 or row_index > 1048576:
            raise ToolError("The requested cell is outside the Excel sheet.")

        def edit(_, read_xml):
            workbook = read_xml("xl/workbook.xml")
            selected = [node for node in workbook.iter(S + "sheet") if node.get("name", "").casefold() == sheet.casefold()]
            if len(selected) != 1:
                raise ToolError("That workbook doesn't have exactly one sheet with that name.")
            identifier = selected[0].get(R + "id")
            relationships = read_xml("xl/_rels/workbook.xml.rels")
            relation = next((node for node in relationships if node.get("Id") == identifier), None)
            if relation is None or relation.get("TargetMode") == "External":
                raise ToolError("Could not locate the requested worksheet.")
            location = relation.get("Target", "")
            name = posixpath.normpath(location.lstrip("/") if location.startswith("/") else "xl/" + location)
            if not re.fullmatch(r"xl/worksheets/[^/]+\.xml", name):
                raise ToolError("The requested worksheet is unavailable.")
            root = read_xml(name)
            write_cell(root, column, row_index, letters.upper() + row_number, args["value"])
            return {name: root}, f"Updated {sheet}!{letters.upper()}{row_number}"

        return self.save(self.selected(args, {".xlsx"}), edit)

    def selected(self, args, extensions):
        path = self.workspace.path(args["path"])
        if not path.is_file() or path.suffix.lower() not in extensions:
            raise ToolError("Choose a supported Office file for this edit.")
        if path.stat().st_size > MAX_FILE:
            raise ToolError("Choose an Office file up to 16 MiB.")
        return path

    def save(self, path, edit):
        try:
            from lxml import etree
        except ImportError as exc:
            raise ToolError("Install requirements-office.txt to edit Office files.") from exc

        temporary = None
        try:
            with path.open("rb") as source:
                revision = os.fstat(source.fileno())
                data = source.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                raise ToolError("Choose an Office file up to 16 MiB.")
            with ZipFile(BytesIO(data)) as package:
                entries = package.infolist()
                names = package.namelist()
                if (len(names) != len(set(names)) or sum(entry.file_size for entry in entries) > MAX_PACKAGE
                        or any(name.startswith("_xmlsignatures/") for name in names)):
                    raise ToolError("This Office package is too large, signed, or has duplicate parts.")

                def read_xml(name):
                    parser = etree.XMLParser(resolve_entities=False, no_network=True)
                    root = etree.fromstring(package.read(name), parser)
                    if root.getroottree().docinfo.doctype:
                        raise ToolError("This Office file contains an unsupported XML declaration.")
                    return root

                updated, message = edit(package, read_xml)
                with NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as handle:
                    temporary = Path(handle.name)
                    with ZipFile(handle, "w") as output:
                        for entry in entries:
                            data = (etree.tostring(updated[entry.filename], encoding="UTF-8", xml_declaration=True)
                                    if entry.filename in updated else package.read(entry))
                            output.writestr(entry, data)
            with ZipFile(temporary) as result:
                if result.testzip() is not None:
                    raise ToolError("Could not verify the edited Office package.")
            current = self.workspace.path(str(path)).stat()
            if (current.st_mtime_ns, current.st_size, current.st_ino) != (
                revision.st_mtime_ns, revision.st_size, revision.st_ino
            ):
                raise ToolError("The file changed while editing. Nothing was overwritten.")
            os.replace(temporary, path)
            return f"{message} and saved {path.name}."
        except PermissionError as exc:
            raise ToolError("Windows could not save the file. Close it in Office and try again.") from exc
        except (BadZipFile, KeyError, ValueError, RuntimeError, etree.XMLSyntaxError) as exc:
            raise ToolError("This Office file could not be edited. The original was left in place.") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def document_words(value):
    return [word for word in re.findall(r"[^\W_]+", value.casefold())
            if word not in {"the", "my", "a", "file", "document", "about", "called", "named"}]


def replace_paragraph_text(root, namespace, old, new, limit):
    count = 0
    paragraph_tag = namespace + "p"
    text_tag = namespace + "t"
    breaks = {namespace + tag for tag in ("tab", "br", "cr", "fldChar", "instrText")}
    for paragraph in root.iter(paragraph_tag):
        runs = []
        pieces = []
        start = 0
        for text in paragraph.iter():
            if next(text.iterancestors(paragraph_tag), None) != paragraph:
                continue
            if text.tag in breaks:
                pieces.append("\n")
                start += 1
            if text.tag != text_tag or not text.text:
                continue
            end = start + len(text.text)
            runs.append((start, end, text))
            pieces.append(text.text)
            start = end
        combined = "".join(pieces)
        matches = list(islice(re.finditer(re.escape(old), combined), limit - count + 1))
        if count + len(matches) > limit:
            raise ToolError("That edit has more than 500 text matches. Nothing was saved.")
        for match in reversed(matches):
            left, right = match.span()
            for start, end, node in runs:
                if start < right and left < end:
                    before = node.text[:max(0, left - start)]
                    after = node.text[right - start:] if right < end else ""
                    node.text = before + (new if start <= left else "") + after
                    node.set(XML_SPACE, "preserve")
            count += 1
    return count


def column_number(letters):
    value = 0
    for letter in letters:
        value = value * 26 + ord(letter) - ord("A") + 1
    return value


def write_cell(root, column, row_index, address, value):
    from lxml import etree

    data = root.find(S + "sheetData")
    if root.find(S + "sheetProtection") is not None:
        raise ToolError("This Excel sheet is protected. Nothing was saved.")
    if data is None:
        raise ToolError("This sheet has no editable cells.")
    row = next((node for node in data if node.get("r") == str(row_index)), None)
    if row is None:
        row = etree.Element(S + "row", r=str(row_index))
        later = next((node for node in data if int(node.get("r", "0")) > row_index), None)
        data.append(row) if later is None else later.addprevious(row)
    cell = next((node for node in row if node.get("r") == address), None)
    if cell is None:
        cell = etree.Element(S + "c", r=address)
        later = next((node for node in row if node.tag != S + "c" or
                      column_number(re.sub(r"\d+", "", node.get("r", ""))) > column), None)
        row.append(cell) if later is None else later.addprevious(cell)
    if cell.find(S + "f") is not None:
        raise ToolError("That Excel cell contains a formula. LEO won't replace it.")
    for node in list(cell):
        if node.tag in {S + "v", S + "is"}:
            cell.remove(node)
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value) and sum(ch.isdigit() for ch in value) <= 15:
        cell.set("t", "n")
        etree.SubElement(cell, S + "v").text = value
    else:
        cell.set("t", "inlineStr")
        content = etree.SubElement(etree.SubElement(cell, S + "is"), S + "t")
        content.set(XML_SPACE, "preserve")
        content.text = value
