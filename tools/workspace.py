"""File Explorer, Notepad, and VS Code operations inside approved folders."""

import filecmp
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from security.permissions import ToolError, is_link_or_reparse
from tools.app_launcher import approved_applications

MAX_TEXT_BYTES = 64_000
MAX_COPY_BYTES = 16 * 1024 * 1024


class Workspace:
    def __init__(self, roots: tuple[Path, ...]):
        self.roots = roots

    def path(self, value: str, *, new: bool = False) -> Path:
        """Resolve only under a selected root and reject redirected components."""
        if not self.roots:
            raise ToolError("Select a folder on the laptop first. In the terminal use --search-root PATH.")
        path = Path(value)
        if path.drive and not path.is_absolute():
            raise ToolError("Use a full path or a path relative to the selected folder.")
        if not path.is_absolute() and len(self.roots) != 1:
            raise ToolError("Use a full path when multiple folders are selected.")
        candidate = path if path.is_absolute() else self.roots[0] / path
        for root in self.roots:
            if not candidate.is_relative_to(root):
                continue
            parts = candidate.relative_to(root).parts
            current = root
            if is_link_or_reparse(root.lstat()) or root.resolve() != root:
                raise ToolError("The selected folder is no longer available as an ordinary directory.")
            for index, part in enumerate(parts):
                if (
                    part in {".", ".."} or part.endswith((".", " ")) or
                    re.search(r'[<>:"|?*\x00-\x1f]', part) or
                    re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", part, re.I)
                ):
                    raise ToolError("Use a regular file or folder name.")
                lowered = part.casefold()
                if (lowered in {".git", ".ssh", ".aws", ".codex", "credentials", "secrets"}
                        or lowered.startswith((".env", "client_secret", "credentials."))
                        or lowered.endswith((".key", ".pem", ".pfx", ".kdbx"))):
                    raise ToolError("Credential and repository metadata paths are unavailable.")
                current /= part
                try:
                    metadata = current.lstat()
                except FileNotFoundError:
                    if new and index == len(parts) - 1:
                        return current
                    raise ToolError("The requested path or its parent does not exist.") from None
                if is_link_or_reparse(metadata):
                    raise ToolError("Linked or redirected paths are outside the selected folder.")
            if new:
                raise ToolError("The destination already exists.")
            return current
        raise ToolError("Choose a path inside a folder you selected on the laptop.")

    def search_folder(self, value: str) -> Path:
        matches = [root for root in self.roots if root.name.casefold() == value.casefold()]
        folder = self.path(str(matches[0]) if len(matches) == 1 else value)
        if not folder.is_dir():
            raise ToolError("Choose a selected folder to search.")
        return folder

    def create_folder(self, args):
        path = self.path(args["path"], new=True)
        path.mkdir()
        if not path.is_dir():
            raise ToolError("Could not verify the new folder.")
        return f"Created folder {path.name}."

    def create_file(self, args):
        path = self.path(args["path"], new=True)
        self.write(path, args.get("text", ""), new=True)
        return f"Created {path.name}."

    def read_file(self, args):
        path = self.path(args["path"])
        if not path.is_file():
            raise ToolError("Choose a regular text file.")
        with path.open("rb") as stream:
            data = stream.read(MAX_TEXT_BYTES + 1)
        if len(data) > MAX_TEXT_BYTES:
            raise ToolError("The file is too large to read here.")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise ToolError("Choose a UTF-8 text file.") from exc
        if any(not (char.isprintable() or char in "\n\r\t") for char in text):
            raise ToolError("This file contains binary or control data.")
        return f"{path.name}\n{text[:2500]}" + ("\n[Preview truncated]" if len(text) > 2500 else "")

    def edit_file(self, args):
        path = self.path(args["path"])
        if not path.is_file():
            raise ToolError("Choose a regular text file.")
        self.write(path, args["text"], new=False)
        return f"Saved and verified {path.name}."

    @staticmethod
    def write(path: Path, text: str, *, new: bool) -> None:
        data = text.encode("utf-8")
        if new:
            with path.open("xb") as stream:
                stream.write(data)
        else:
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
            try:
                temporary.write_bytes(data)
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
        if path.read_bytes() != data:
            raise ToolError("Could not verify the saved content.")

    def transfer(self, args, *, copy: bool = False):
        source = self.path(args["source"])
        target = self.path(args["destination"], new=True)
        if source in self.roots or source in target.parents:
            raise ToolError("Choose an item below the selected folder and a separate destination.")
        if copy:
            if not source.is_file() or source.stat().st_size > MAX_COPY_BYTES:
                raise ToolError("Choose a regular file up to 16 MiB to copy.")
            with source.open("rb") as incoming, target.open("xb") as outgoing:
                shutil.copyfileobj(incoming, outgoing)
            if not filecmp.cmp(source, target, shallow=False):
                raise ToolError("Could not verify the copied file contents.")
        else:
            if os.name != "nt":
                raise ToolError("Renaming and moving are available on Windows.")
            source.rename(target)
            if not target.exists() or source.exists():
                raise ToolError("Could not verify the move.")
        return f"{'Copied' if copy else 'Moved'} {source.name} to {target.name}."

    def open_in(self, app: str, args):
        path = self.path(args["path"])
        if app == "file explorer":
            if not path.is_dir():
                raise ToolError("Use a folder for Explorer, or open a file with Notepad or VS Code.")
            os.startfile(path, "explore")
            return f"Requested Explorer to open {path.name}."
        if app == "notepad" and not path.is_file():
            raise ToolError("Choose a text file for Notepad.")
        executable = next((item for item in approved_applications()[app] if item.is_file()), None)
        if executable is None:
            raise ToolError(f"{app} is unavailable at its approved installation locations.")
        process = subprocess.Popen([str(executable), str(path)], cwd=executable.parent)
        try:
            status = process.wait(timeout=0.4)
        except subprocess.TimeoutExpired:
            status = 0
        if status:
            raise ToolError(f"{app} exited while opening {path.name}.")
        return f"Requested {app} to open {path.name}."

    def notepad_document(self, args):
        result = self.create_file(args)
        try:
            opened = self.open_in("notepad", args)
        except (OSError, ToolError):
            return result + " Notepad could not be launched."
        return f"{result} {opened}"


def python_version(_):
    """Run one fixed diagnostic. User/model text never enters the process arguments."""
    try:
        result = subprocess.run([sys.executable, "-I", "--version"], timeout=5,
                                capture_output=True, text=True, check=True)
    except (subprocess.SubprocessError, OSError) as exc:
        raise ToolError("Could not verify the Python version.") from exc
    return result.stdout.strip() or "Python exited without providing its version."
