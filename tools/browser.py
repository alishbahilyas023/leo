"""Open fixed websites in the system browser."""

import os
import re
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from security.permissions import ToolError
from tools.app_launcher import open_claude_app

WEBSITES = {
    "chatgpt": "https://chatgpt.com/",
    "claude": "https://claude.ai/new",
    "github": "https://github.com/",
    "linkedin": "https://www.linkedin.com/",
    "youtube": "https://www.youtube.com/",
}
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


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
    return _open_browser(name, url)


def youtube_link_id(value: str) -> str | None:
    """Extract a video ID from the approved YouTube link formats."""
    try:
        link = urlsplit(value)
    except ValueError:
        return None
    if link.scheme not in {"http", "https"}:
        return None
    identifier = ""
    if link.netloc.lower() == "youtu.be":
        identifier = link.path.removeprefix("/")
    elif link.netloc.lower() in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if link.path == "/watch":
            identifier = parse_qs(link.query).get("v", [""])[0]
        elif link.path.startswith(("/shorts/", "/live/")):
            identifier = link.path.split("/")[-1]
    return identifier if VIDEO_ID.fullmatch(identifier) else None


def open_youtube_video(value: str) -> str:
    """Open an exact video when given its ID or link, or search by title."""
    value = value.strip()
    if VIDEO_ID.fullmatch(value):
        identifier = value
    elif value.startswith(("https://", "http://")):
        identifier = youtube_link_id(value)
        if identifier is None:
            raise ToolError("Enter a YouTube video link or search by title.")
    else:
        return _open_browser("YouTube search results", WEBSITES["youtube"] + "results?" +
                             urlencode({"search_query": value}))
    return _open_browser("the YouTube video", WEBSITES["youtube"] + "watch?" +
                         urlencode({"v": identifier}))


def open_linkedin_jobs(query: str) -> str:
    """Open the LinkedIn Jobs search results for the requested keywords."""
    return _open_browser("LinkedIn job results", WEBSITES["linkedin"] + "jobs/search/?" +
                         urlencode({"keywords": query}))


def open_linkedin_job(identifier: str) -> str:
    """Open an exact listing for review in the user's LinkedIn session."""
    if not re.fullmatch(r"[0-9]{1,20}", identifier):
        raise ToolError("Enter the numeric LinkedIn job ID.")
    return _open_browser("the LinkedIn job listing", WEBSITES["linkedin"] + f"jobs/view/{identifier}/")


def open_linkedin_people(query: str) -> str:
    """Open a user-directed People search and return an editable invitation draft."""
    query = " ".join(query.split())
    if not query or len(query) > 140 or not query.isprintable():
        raise ToolError("Enter a short role, industry or location to search on LinkedIn.")
    status = _open_browser("LinkedIn People results", WEBSITES["linkedin"] + "search/results/people/?" +
                           urlencode({"keywords": query}))
    return (
        f"{status}\n\n"
        "Choose a profile, replace the placeholders, and use Connect → Add a note to review and send.\n\n"
        "Hi [Name], I’m interested in [specific work] at [Company] and would welcome the chance to "
        "connect and follow your work. Best, [Your name]"
    )


def claude_search(args: dict[str, str]) -> str:
    """Open Claude and put the explicit search prompt on the Windows clipboard."""
    if sys.platform != "win32":
        raise ToolError("Clipboard handoff to Claude is available on Windows.")
    status = open_claude_app({})
    clipboard = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "clip.exe"
    payload = ("Search the web for " + args["query"]).encode("utf-16")
    try:
        subprocess.run([str(clipboard)], input=payload, check=True, timeout=4,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError("Could not copy the Claude search prompt to the clipboard.") from exc
    return status + " Paste the search prompt and send it in Claude."


def _open_browser(name: str, url: str) -> str:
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
