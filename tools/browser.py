"""Open fixed websites in the system browser."""

import os
import subprocess
import sys
import webbrowser
from pathlib import Path

from security.permissions import ToolError

WEBSITES = {
    "github": "https://github.com/",
    "linkedin": "https://www.linkedin.com/",
    "youtube": "https://www.youtube.com/",
}


def installed_windows_browser() -> tuple[str, Path] | None:
    """Find a browser in a standard Windows installation directory."""
    browsers = (
        ("Chrome", ("Google", "Chrome", "Application", "chrome.exe")),
        ("Edge", ("Microsoft", "Edge", "Application", "msedge.exe")),
    )
    for name, parts in browsers:
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(variable)
            if root:
                executable = Path(root).joinpath(*parts)
                if executable.is_absolute() and executable.is_file():
                    return name, executable
    return None


def open_website(name: str) -> str:
    """Open an approved URL in a new Windows browser window when possible."""
    url = WEBSITES.get(name)
    if url is None:
        raise ToolError(f"Website is outside the approved list: {name}.")
    browser = installed_windows_browser() if sys.platform == "win32" else None
    if browser:
        browser_name, executable = browser
        process = subprocess.Popen([str(executable), "--new-window", url])
        try:
            status = process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            status = 0
        if status:
            raise ToolError(f"{browser_name} exited with code {status} while opening {name}.")
        return f"Requested a new {browser_name} window for {name}."
    if not webbrowser.open(url, new=2):
        raise ToolError(f"Windows could not open the default browser for {name}.")
    return f"Sent {name} to the default browser."
