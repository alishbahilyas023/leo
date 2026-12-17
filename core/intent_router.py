"""Recognize supported desktop commands directly from user input."""

import re
from dataclasses import dataclass

from security.permissions import ToolError
from tools.browser import WEBSITES


@dataclass(frozen=True)
class ToolRequest:
    """A desktop tool name and its optional text input."""

    name: str
    argument: str | dict[str, str] = ""


_APPS = {"vscode": "vs code", "visual studio code": "vs code", "explorer": "file explorer"}
_WINDOWS_UTILITY = re.compile(
    r"(?:(?:hey\s+)?leo(?:\s*[,!:]\s*|\s+))?(?:(?:can|could|would)\s+(?:you|u)\s+)?(?:please\s+)?"
    r"(?:open(?:\s+up)?|start|launch|show(?:\s+me)?|bring\s+up)\s+"
    r"(?:(?:the|a|my)\s+)?(?P<app>task\s*manager|taskmgr|(?:(?:ms|microsoft)\s+)?paints?)"
    r"(?:\s+app)?(?:\s+for\s+me)?(?:\s+please)?[.?!]*", re.I,
)


def windows_utility_request(text: str) -> ToolRequest | None:
    """Recognize direct requests for the verified Windows launchers."""
    match = _WINDOWS_UTILITY.fullmatch(" ".join(text.split()))
    if match:
        name = "task manager" if match["app"].lower().startswith("task") else "paint"
        return ToolRequest("application", name)
    return None


_METRICS = {
    "battery": {"battery", "battery percentage", "battery status"},
    "storage": {"storage", "available storage", "disk space", "free disk space"},
    "processes": {"running apps", "running processes", "which applications are running"},
    "health": {"system status", "system health", "cpu usage", "ram usage", "cpu and ram"},
}

_LINKEDIN = r"link(?:ed|d)?in"


def linkedin_people_request(command: str) -> ToolRequest | None:
    """Recognize a People search before generic multi-app planning."""
    command = re.sub(r"^(?:can|could|would) u\s+", "", command, flags=re.I)
    match = re.fullmatch(rf"search {_LINKEDIN} people for\s+(.+)", command, re.I)
    if not match:
        match = re.fullmatch(
            rf"(?:open (?:my )?{_LINKEDIN}[\s,]+(?:and )?(?:search for|find)\s+|"
            rf"(?:search for|find)\s+)(.+?)(?:\s+on {_LINKEDIN})?"
            rf"(?:[\s,]+(?:and|then)\s+connect\b.+)?",
            command, re.I,
        )
        if not match or not re.search(rf"\b{_LINKEDIN}\b", command, re.I):
            return None
        if not re.search(r"\b(?:ceos?|chief executive officers?|founders?)\b", match[1], re.I):
            return None
    query = re.sub(r"^the\s+", "", match[1], flags=re.I).strip()
    return ToolRequest("linkedin_people", query)


def route(text: str) -> ToolRequest | None:
    """Return an approved request, or leave ordinary text with the chat model."""
    if request := windows_utility_request(text):
        return request
    text = re.sub(r"^(?:hey\s+)?leo(?:\s*[,!:]\s*|\s+)", "", text.strip(), flags=re.I)
    text = text.strip().rstrip(".?!").strip()
    text = re.sub(r"^(?:(?:can|could|would) (?:you|u) (?:please )?|please )", "", text, flags=re.I)
    normalized = " ".join(text.lower().split())
    if normalized == "/desktop":
        return ToolRequest("help")
    if people := linkedin_people_request(text):
        return people
    if normalized in {"screenshot", "take a screenshot", "take screenshot"}:
        return ToolRequest("screenshot")
    match = re.fullmatch(r"(?:play|search for|find)\s+(.+?)\s+on\s+you\s*tube", text, re.I)
    if match:
        return ToolRequest("youtube_video", match[1])
    match = re.fullmatch(
        r"(?:play|open)\s+(https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/\S+)", text, re.I,
    )
    if match:
        return ToolRequest("youtube_video", match[1])
    match = re.fullmatch(
        r"(?:search linkedin jobs for\s+(.+)|(?:find|search for)\s+(.+?)\s+jobs? on linkedin)",
        text, re.I,
    )
    if match:
        return ToolRequest("linkedin_jobs", match[1] or match[2])
    match = re.fullmatch(r"open linkedin job\s+([0-9]+)", text, re.I)
    if match:
        return ToolRequest("linkedin_job", match[1])
    launch = re.fullmatch(r"(?:open(?: up)?|launch|start) (.+)", normalized)
    if launch:
        target = launch[1].removeprefix("the ").removesuffix(" for me").strip('"“”')
        target = {"theyoutube": "youtube", "you tube": "youtube"}.get(target, target)
        if target in {"my project folder", "project folder", "leo folder"}:
            return ToolRequest("project_folder")
        if target in WEBSITES:
            return ToolRequest("website", target)
        return ToolRequest("application", _APPS.get(target, target))
    match = re.fullmatch(r"(?:find files? (?:named|matching)|search for)\s+(.+)", text, re.I)
    if match:
        query = re.sub(r"^my\s+", "", match[1].strip(), flags=re.I)
        return ToolRequest("file_search", query.strip("\"'"))
    metric = re.sub(r"^(?:(?:what is|check|show me|tell me)\s+)?(?:my\s+)?", "", normalized)
    for key, aliases in _METRICS.items():
        if metric in aliases:
            return ToolRequest("system_info", key)
    if normalized.startswith(("/run", "/exec")):
        raise ToolError("Shell execution is unavailable. Enter /desktop for supported actions.")
    return None
