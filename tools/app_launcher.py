"""Launch predefined Windows applications and the project folder."""

import os
import re
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep

from security.permissions import PROJECT, ToolError
from tools.windows_control import show_app_window, show_word_window


WINDOWS_UTILITIES = {"task manager": ("Task Manager", "Taskmgr.exe"), "paint": ("Paint", "mspaint.exe")}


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
        "task manager": (system / "System32" / "Taskmgr.exe",),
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
    if name in WINDOWS_UTILITIES and path is None:
        label, process_name = WINDOWS_UTILITIES[name]
        if show_app_window(process_name):
            return f"{label} is open."
        try:
            os.startfile(executable)
        except OSError as exc:
            raise ToolError(f"Windows couldn't launch {label}. {exc.strerror or exc}") from exc
        deadline = monotonic() + 6
        while monotonic() < deadline:
            if show_app_window(process_name):
                return f"{label} is open."
            sleep(0.1)
        raise ToolError(f"Windows accepted the {label} launch, but LEO couldn't find its window.")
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


def open_chatgpt_app(_):
    return open_start_app(
        "ChatGPT", "'ChatGPT','ChatGPT Classic'",
        r"OpenAI\.(?:Codex|ChatGPT(?:-Desktop)?)_2p2nqsd0c76g0![\w.-]+",
    )


def open_claude_app(_):
    return open_start_app("Claude", "'Claude','Claude Desktop'", r"Claude_pzs8sxrjxfjjc!Claude")


def open_start_app(name, start_names, approved_id):
    """Launch a registered, publisher-checked app through Windows AppsFolder."""
    if sys.platform != "win32":
        raise ToolError(f"The {name} Windows app can only be opened on Windows.")
    windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    powershell = windows / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    command = (
        f"Get-StartApps | Where-Object {{ $_.Name -in {start_names} }} | "
        "Sort-Object Name | ForEach-Object AppID"
    )
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, check=True, timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"Windows couldn't check the installed {name} app.") from exc
    app_id = next((line for entry in result.stdout.splitlines()
                   if re.fullmatch(approved_id, line := entry.strip(), re.I)), None)
    if app_id is None:
        raise ToolError(f"Windows doesn't have a registered {name} desktop app. Install {name} and try again.")
    os.startfile(f"shell:AppsFolder\\{app_id}")
    return f"Requested the {name} Windows app to open."
