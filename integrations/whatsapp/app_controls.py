"""Discover and use individual Windows accessibility controls from self-chat."""

import re
import sys
from collections import Counter
from dataclasses import dataclass
from threading import Event

from core.intent_router import ToolRequest
from core.task_executor import execute
from core.tool_registry import Tool
from security.permissions import ToolError
from tools.app_launcher import installed_start_apps
from tools.window_accessibility import Control, run, windows


APP_LIST = re.compile(r"(?:list|show)(?: me)? (?:installed )?apps(?: page ([1-9][0-9]{0,2}))?", re.I)
WINDOW_LIST = re.compile(r"(?:list|show)(?: me)? open windows", re.I)
DISCOVER = re.compile(r"(?:(?:list|show)(?: me)? (?:app )?controls (?:in|for)|what can (?:i|you|leo) do in)\s+(.+?)(?: page ([1-9][0-9]{0,2}))?", re.I)
ACT = re.compile(r'(click|press|select|switch to|scroll up|scroll down)\s+(?:["“]([^"”]+)["”]|([^"“”]+?))\s+in\s+(.+)', re.I)
TYPE = re.compile(r'type\s+["“]([^"”]+)["”]\s+into\s+["“]([^"”]+)["”]\s+in\s+(.+)', re.I)
PAGE_SIZE = 35


@dataclass(frozen=True)
class AppAction:
    window: tuple[int, int, str]
    control: Control
    operation: str
    value: str = ""

    def preview(self) -> str:
        caption = self.window[2]
        target = f'{self.control.name} ({self.control.kind}) in {caption}'
        if self.operation == "type":
            return f"Replace the text in {target} with\n{self.value}"
        if self.operation in {"up", "down"}:
            return f"Scroll {self.operation} in {target}"
        return f"Click {target}. This can trigger the app's action."

    def perform(self) -> str:
        # Revalidate the window and control identity after approval, even if another app has focus.
        name = "windows.app_control"
        tool = Tool("Use the selected Windows control", lambda _: run(
            self.window, self.operation, self.control, self.value, Event(),
        ))
        return execute(ToolRequest(name), {name: tool}, lambda _: True)


def app_command(text: str) -> str | AppAction | None:
    """Recognize explicit app commands without delegating control selection to a model."""
    command = text.strip().rstrip(".?!").rstrip()
    if match := APP_LIST.fullmatch(command):
        return list_apps(int(match[1] or 1))
    if WINDOW_LIST.fullmatch(command):
        titles = [title for _, _, title in open_windows()]
        return "\n".join(f"• {title}" for title in titles[:50]) or "No open windows found."
    if match := DISCOVER.fullmatch(command):
        window = find_window(match[1])
        return describe_controls(window, run(window, "discover", None, "", Event()), int(match[2] or 1))
    if match := TYPE.fullmatch(command):
        value, label, app = match.groups()
        if len(value) > 1000 or not value.isprintable():
            raise ToolError("Enter up to 1,000 printable characters to type into the app.")
        return resolve_action(app, label, "type", value)
    if match := ACT.fullmatch(command):
        operation, quoted, plain, app = match.groups()
        operation = operation.casefold().removeprefix("scroll ")
        return resolve_action(app, quoted or plain, "click" if operation in {"press", "select", "switch to"} else operation)
    return None


def list_apps(page: int) -> str:
    names = Counter(app["Name"] for app in installed_start_apps())
    labels = sorted(names, key=str.casefold)
    count = len(labels)
    if not count:
        return "Windows returned no Start menu apps."
    pages = (count + PAGE_SIZE - 1) // PAGE_SIZE
    if page > pages:
        raise ToolError(f"The Start menu has {pages} pages. Send List apps page {pages}.")
    label_lines = [f"• {name}" + (f" ({names[name]} entries)" if names[name] > 1 else "")
                   for name in labels[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]]
    return "\n".join((f"{count} Start menu app names · page {page} of {pages}", *label_lines))


def open_windows():
    if sys.platform != "win32":
        raise ToolError("App controls require Windows.")
    return windows()


def find_window(app: str) -> tuple[int, int, str]:
    title = app.strip().strip('"“”')
    if not title or len(title) > 220 or not title.isprintable():
        raise ToolError("Enter an app name or its full window title.")
    candidates = open_windows()
    key = title.casefold()
    exact = [window for window in candidates if window[2].casefold() == key]
    matching = exact or [window for window in candidates
                         if key in re.split(r"\s+[-–—]\s+|\s*\|\s*", window[2].casefold())]
    if not matching:
        raise ToolError(f'I couldn’t find a visible window for "{title}". Open the app first or use its full window title.')
    if len(matching) > 1:
        raise ToolError(f'I found multiple windows for "{title}". Use the full window title or close the extra windows.')
    return matching[0]


def describe_controls(window, controls: list[Control], page: int) -> str:
    if not controls:
        return f"Windows did not expose supported controls in {window[2]}. Try a different screen in the app."
    labels = Counter(control.name.casefold() for control in controls)
    usable = [control for control in controls if labels[control.name.casefold()] == 1
              and not re.search('["“”]', control.name)]
    if not usable:
        return f"Windows did not expose uniquely named controls in {window[2]}. Try a different screen in the app."
    pages = (len(usable) + PAGE_SIZE - 1) // PAGE_SIZE
    if page > pages:
        raise ToolError(f"This window has {pages} pages of controls.")
    lines = []
    for control in usable[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]:
        verbs = [verb for verb in ("click", "type") if verb in control.actions]
        if "down" in control.actions:
            verbs.append("scroll")
        lines.append(f'• "{control.name}" · {", ".join(verbs)}')
    return "\n".join((f"Controls in {window[2]} · page {page} of {pages}", *lines))


def resolve_action(app: str, label: str, operation: str, value: str = "") -> AppAction:
    window = find_window(app)
    controls = run(window, "discover", None, "", Event())
    matches = [control for control in controls if control.name.casefold() == label.strip().casefold()]
    if len(matches) != 1 or operation not in matches[0].actions:
        raise ToolError('Use a unique label and a supported action from "Show controls in APP".')
    return AppAction(window, matches[0], operation, value)
