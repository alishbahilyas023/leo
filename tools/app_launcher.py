"""Launch predefined Windows applications and the project folder."""

import os
import subprocess
from pathlib import Path

from security.permissions import PROJECT, ToolError
from tools.windows_control import show_word_window


def approved_applications() -> dict[str, tuple[Path, ...]]:
    """Return fixed executable locations for supported Windows applications."""
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    vscode = (
        ("LOCALAPPDATA", ("Programs", "Microsoft VS Code", "Code.exe")),
        ("ProgramFiles", ("Microsoft VS Code", "Code.exe")),
    )
    office = {
        name: tuple(
            Path(os.environ[key]) / "Microsoft Office" / folder / executable
            for key in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(key)
            for folder in ("root/Office16", "Office16")
        )
        for name, executable in {"word": "WINWORD.EXE", "excel": "EXCEL.EXE",
                                 "powerpoint": "POWERPNT.EXE"}.items()
    }
    return {
        **office,
        "paint": (system / "System32" / "mspaint.exe",),
        "notepad": (system / "System32" / "notepad.exe",),
        "file explorer": (system / "explorer.exe",),
        "vs code": tuple(
            Path(os.environ[key]).joinpath(*parts) for key, parts in vscode if os.environ.get(key)
        ),
    }


def open_application(name: str, path: Path | None = None) -> str:
    """Start an approved executable and check for an immediate launch error."""
    paths = approved_applications().get(name)
    if paths is None:
        raise ToolError(f"Application is outside the approved list: {name}.")
    executable = next((path for path in paths if path.is_absolute() and path.is_file()), None)
    if executable is None:
        raise ToolError(f"{name} was not found at an approved install location.")
    if name == "word" and path is None and show_word_window():
        return "Brought Word forward."
    arguments = [str(executable)]
    if path is not None:
        arguments.append(str(path))
    process = subprocess.Popen(arguments, cwd=executable.parent)
    try:
        status = process.wait(timeout=0.4)
    except subprocess.TimeoutExpired:
        status = 0
    if status:
        raise ToolError(f"{name} exited during launch with code {status}.")
    if name == "word":
        if show_word_window(path, timeout=8):
            return f"Brought {path.name} forward in Word." if path is not None else "Brought Word forward."
        raise ToolError("Word was launched, but LEO couldn't verify its window. Check Word for a prompt.")
    return (f"Requested {name} to open {path.name}." if path is not None
            else f"Windows accepted the launch for {name}.")


def open_project_folder() -> str:
    """Ask Windows Explorer to open the fixed LEO workspace."""
    if not PROJECT.is_dir():
        raise ToolError("The LEO project folder is unavailable.")
    os.startfile(PROJECT, "explore")
    return f"Requested Explorer to open {PROJECT}."
