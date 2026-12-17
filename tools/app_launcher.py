"""Launch predefined Windows applications and the project folder."""

import json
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


def installed_start_apps() -> list[dict[str, str]]:
    """Read the current Windows account's Start menu registrations."""
    if sys.platform != "win32":
        raise ToolError("The Start menu app list requires Windows.")
    command = (
        "$ErrorActionPreference = 'Stop'; "
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "ConvertTo-Json -Compress -InputObject @(Get-StartApps | Select-Object Name,AppID)"
    )
    try:
        return json.loads(start_apps(command, encoding="utf-8"))
    except (OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
        raise ToolError("Windows couldn't read the Start menu app list. Try again on the laptop.") from exc


def open_installed_application(name: str) -> str:
    """Resolve an exact Start menu name in the current Windows account."""
    if not name or len(name) > 120 or not name.isprintable() or re.search(r"[/\\:<>|*?]", name):
        raise ToolError("Use the app name shown in Windows Start, for example Open Calculator.")
    apps = installed_start_apps()
    target_name = name.casefold()
    shortened = re.sub(r"^(?:a|an|my)\s+", "", target_name).removesuffix(" app")
    for target in dict.fromkeys((target_name, shortened)):
        matches = {app["AppID"]: app["Name"] for app in apps if app["Name"].casefold() == target}
        if matches:
            break
    if not matches:
        raise ToolError(f'Windows Start has no app named "{name}". Send the exact name shown in Start.')
    if len(matches) != 1:
        raise ToolError(f'Windows lists multiple apps named "{name}". Choose the app on your laptop.')
    app_id, label = next(iter(matches.items()))
    # Accept registered shell identifiers, including Windows' known-folder-relative app IDs.
    if not re.fullmatch(r"(?:\{[0-9a-fA-F-]{36}\}\\)?[\w. !{}()\-]+(?:\\[\w. ()\-]+)*", app_id) or ".." in app_id.split("\\"):
        raise ToolError(f"Windows supplied an unsupported launch identifier for {label}.")
    try:
        os.startfile(f"shell:AppsFolder\\{app_id}")
    except OSError as exc:
        raise ToolError(f"Windows couldn't launch {label}. {exc.strerror or exc}") from exc
    return f"Windows accepted the request to open {label} on your laptop."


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
    command = (
        f"Get-StartApps | Where-Object {{ $_.Name -in {start_names} }} | "
        "Sort-Object Name | ForEach-Object AppID"
    )
    try:
        result = start_apps(command)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"Windows couldn't check the installed {name} app.") from exc
    app_id = next((line for entry in result.splitlines()
                   if re.fullmatch(approved_id, line := entry.strip(), re.I)), None)
    if app_id is None:
        raise ToolError(f"Windows doesn't have a registered {name} desktop app. Install {name} and try again.")
    os.startfile(f"shell:AppsFolder\\{app_id}")
    return f"Requested the {name} Windows app to open."


def start_apps(command: str, *, encoding=None) -> str:
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    powershell = system / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, text=True, encoding=encoding, check=True, timeout=8,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).stdout
