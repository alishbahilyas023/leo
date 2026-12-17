"""Per-app action registration, natural-language planning and verified execution."""

import json
import re
from pathlib import Path
from threading import Event

from core.intent_router import ToolRequest, linkedin_people_request, route
from core.task_executor import execute, validate
from core.tool_registry import Tool, build_registry
from llm.ollama_client import OllamaError
from security.permissions import ToolError
from tools.browser import VIDEO_ID, claude_search, youtube_link_id
from tools.app_launcher import open_chatgpt_app, open_claude_app, open_installed_application
from tools.browser_session import ChromeSession, number
from tools.file_manager import search_files
from tools.office import OfficeFiles
from tools.workspace import Workspace, python_version
from tools.windows_control import control_window, open_settings, system_volume

LEGACY_REMOTE = {
    "help", "application", "website", "project_folder", "system_info",
    "youtube_video", "linkedin_jobs", "linkedin_job", "linkedin_people",
}
LOCAL_APPS = {"notepad", "file explorer", "vs code", "paint", "task manager", "word", "excel", "powerpoint"}
ACTION_LANGUAGE = re.compile(
    r"\b(?:open|launch|start|bring up|show|display|navigate|go to|search|find|look up|play|pause|resume|volume|close|switch|"
    r"minimize|maximize|focus|create|write|save|read|edit|rename|copy|move|organize|run|click|delete|"
    r"submit|install|send)\b", re.I,
)
COMPOUND = re.compile(r"(?:,|\b(?:and|then)\b)\s*(?:then\s+)?(?:open|search|play|create|find|go|switch)\b", re.I)
UNSUPPORTED = re.compile(r"^(?:delete|erase|remove|install|buy|purchase|submit|send)\b", re.I)


class ApplicationControl:
    def __init__(self, client, *, chatgpt_profile="chatgpt-desktop"):
        self.client = client
        self.chrome = ChromeSession()
        self.chatgpt = ChromeSession(profile=chatgpt_profile)
        self.last_office_file: Path | None = None

    def close(self):
        self.chrome.close()
        self.chatgpt.close()

    def actions(self, roots: tuple[Path, ...], cancel: Event, *, remote: bool = False,
                phone_control: bool = False):
        workspace = Workspace(roots)
        office = OfficeFiles(workspace)
        registry = build_registry(roots)

        def add(name, params, description, handler, *, approval=None, remote_ok=False):
            registry[name] = Tool(description, handler, confirmation=approval, parameters=params, remote=remote_ok)

        chrome = self.chrome
        web = {
            "chrome.open": ((), "Open Chrome", chrome.open, True),
            "chrome.navigate": (("url",), "Go to a public web address", chrome.go, True),
            "chrome.google": (("query",), "Search Google", chrome.google, True),
            "chrome.results": (("count",), "Open first 1–3 Google result tabs", chrome.open_results, True),
            "chrome.new_tab": ((), "Open a blank tab", chrome.new_tab, True),
            "chrome.switch_tab": (("index",), "Switch to a numbered tab", chrome.switch_tab, True),
            "chrome.close_tab": ((), "Close current automation tab", chrome.close_tab, False),
            "chrome.find": (("text",), "Find visible page text", chrome.find_text, False),
            "chrome.link": (("label",), "Follow one exact link label", chrome.follow_link, False),
            "youtube.search": (("query",), "Search YouTube videos", chrome.youtube_search, True),
            "youtube.channel": (("query",), "Find a YouTube channel", chrome.youtube_channel, True),
            "youtube.result": (("index",), "Play a numbered YouTube result", chrome.youtube_rank, True),
            "youtube.play": (("id",), "Play an exact YouTube video ID", chrome.youtube_video, True),
            "youtube.title": (("title",), "Play the unique exact video title", chrome.youtube_match, True),
            "youtube.play_title": (("query",), "Search YouTube and play a matching song or video by title",
                                   chrome.youtube_search_and_play, True),
            "youtube.pause": ((), "Pause YouTube", lambda _: chrome.media("pause"), True),
            "youtube.resume": ((), "Resume YouTube", lambda _: chrome.media("play"), True),
            "youtube.volume": (("percent",), "Set YouTube volume percent", lambda args: chrome.media(
                "volume", number(args["percent"], 0, 100)), True),
        }
        for name, (params, description, handler, remote_ok) in web.items():
            add(name, params, description, lambda args, handler=handler: chrome.run(handler, args, cancel),
                approval="Close the selected Chrome tab?" if name == "chrome.close_tab" else None,
                remote_ok=remote_ok)
        add("explorer.open", ("path",), "Open an approved folder",
            lambda args: workspace.open_in("file explorer", args))
        add("explorer.folder", ("path",), "Create a new folder", workspace.create_folder)
        add("explorer.search", ("filename", "folder"), "Search for a filename in an approved folder",
            lambda args: search_files(args["filename"], (workspace.search_folder(args["folder"]),)))
        add("explorer.copy", ("source", "destination"), "Copy a file to a new path",
            lambda args: workspace.transfer(args, copy=True), approval="Copy this file?")
        add("explorer.move", ("source", "destination"), "Move or rename an item", workspace.transfer,
            approval="Move or rename this item?")
        add("vscode.open", ("path",), "Open a file or project in VS Code",
            lambda args: workspace.open_in("vs code", args))
        add("vscode.create", ("path",), "Create an empty file", workspace.create_file)
        add("vscode.read", ("path",), "Read a UTF-8 file", workspace.read_file)
        add("vscode.edit", ("path", "text"), "Replace UTF-8 file with supplied text", workspace.edit_file,
            approval="Replace the complete file with this text?")
        add("vscode.python", (), "Run the fixed Python version diagnostic", python_version,
            approval="Run the local Python version check?")
        add("notepad.open", ("path",), "Open a text file in Notepad",
            lambda args: workspace.open_in("notepad", args))
        add("notepad.write", ("path", "text"), "Save a new document and open in Notepad", workspace.notepad_document,
            approval="Save this new Notepad document?")
        add("chatgpt.search", ("query",), "Submit this web search in ChatGPT",
            lambda args: self.chatgpt.run(self.chatgpt.chatgpt, args, cancel), remote_ok=True)
        add("chatgpt.open", (), "Open the installed ChatGPT Windows app", open_chatgpt_app, remote_ok=True)
        add("chatgpt.browser", (), "Open LEO's ChatGPT browser profile",
            lambda args: self.chatgpt.run(self.chatgpt.chatgpt, args, cancel), remote_ok=True)
        add("chatgpt.resume", (), "Retry the ChatGPT search held before submission",
            lambda args: self.chatgpt.run(self.chatgpt.resume_chatgpt, args, cancel), remote_ok=True)
        add("chatgpt.sign_in_search", ("query",), "Open ChatGPT sign-in with a saved search",
            lambda args: self.chatgpt.run(self.chatgpt.prepare_chatgpt_sign_in, args, cancel), remote_ok=True)
        add("claude.search", ("query",), "Open Claude and copy this search prompt", claude_search, remote_ok=True)
        add("claude.open", (), "Open the installed Claude Windows app", open_claude_app, remote_ok=True)
        add("paint.open", ("path",), "Open an approved image in Paint", lambda args: office.open(args, paint=True))
        def open_document(value: str, app: str = "office") -> str:
            path = office.resolve_document(value, app=app, recent=self.last_office_file)
            result = office.open({"path": str(path)})
            self.last_office_file = path
            return result

        add("office.open", ("path",), "Open an approved Office document",
            lambda args: open_document(args["path"]))
        add("office.find", ("name", "app"), "Open a uniquely matching Office document by name",
            lambda args: open_document(args["name"], args["app"].casefold()))
        add("office.save_copy", ("path", "name"), "Save the existing Office file as a new copy",
            office.save_copy, approval="Save a copy of the last saved version beside the original?")
        add("office.replace", ("path", "old", "new"), "Replace exact text in Word or PowerPoint", office.replace,
            approval="Replace every exact match in this document body or slide deck and save the file?")
        add("office.cell", ("path", "cell", "value"), "Set one Excel cell and save the file", office.set_cell,
            approval="Change this Excel cell and save the workbook?")
        add("windows.settings", ("page",), "Open display, sound, WiFi or Bluetooth Settings", open_settings)
        add("windows.volume", (), "Read Windows speaker volume", lambda _: system_volume())
        add("windows.set_volume", ("percent",), "Set Windows speaker volume percent",
            lambda args: system_volume(number(args["percent"], 0, 100)),
            approval="Change the Windows speaker volume to this percentage?")
        for operation in ("focus", "minimize", "maximize"):
            add(f"windows.{operation}", ("title",), f"{operation.title()} one named window",
                lambda args, operation=operation: control_window(operation, args))
        if phone_control:
            add("windows.app_launch", ("name",), "Open a Windows Start menu app by name",
                lambda args: open_installed_application(args["name"]))
        if remote:
            return {name: tool for name, tool in registry.items()
                    if name in LEGACY_REMOTE or tool.remote or (phone_control and tool.parameters is not None)}
        return registry

    def plan(self, text: str, registry: dict[str, Tool]) -> list[ToolRequest] | str | None:
        """Use exact commands first, then ask the local model for a bounded plan."""
        command = strip_polite(strip_prefix(text))
        if people := linkedin_people_request(command.rstrip(".?!").strip()):
            return [people]
        sign_in = sign_in_plan(command)
        if sign_in is not None:
            return sign_in
        fixed = direct_plan(text)
        if fixed is not None:
            if len(fixed) == 1 and fixed[0].name == "office.save_copy":
                if self.last_office_file is None:
                    return "Ask LEO to open the Office file first, then say Save this file as followed by the new name."
                return [ToolRequest("office.save_copy", {
                    "path": str(self.last_office_file), "name": fixed[0].argument["name"],
                })]
            return fixed
        exact = route(text)
        if exact and not COMPOUND.search(strip_prefix(text)):
            if exact.name != "application" or exact.argument in LOCAL_APPS:
                return [exact]
            if exact.name == "application" and isinstance(exact.argument, str) and exact.argument.endswith((".exe", ".bat", ".cmd", ".ps1")):
                raise ToolError("That executable is outside the approved list.")
            if "windows.app_launch" in registry:
                return [ToolRequest("windows.app_launch", {"name": exact.argument})]
        if UNSUPPORTED.match(command):
            return "That desktop action is unavailable. Enter /desktop for supported actions."
        if not ACTION_LANGUAGE.match(command):
            return None
        if len(text) > 1500:
            return "Use a shorter desktop request, up to 1,500 characters."
        supported = planner_actions(command, registry)
        if not supported:
            return "This interface has no application automation actions."
        catalog = "\n".join(f"{name}({','.join(tool.parameters)}): {tool.description}"
                            for name, tool in supported.items())
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["steps"],
            "properties": {"steps": {"type": "array", "maxItems": 5, "items": {"anyOf": [
                {
                    "type": "object", "additionalProperties": False, "required": ["action", "arguments"],
                    "properties": {
                        "action": {"const": name},
                        "arguments": {"type": "object", "additionalProperties": False,
                                      "required": list(tool.parameters),
                                      "properties": {key: (
                                          {"type": "string", "pattern": f"^{VIDEO_ID.pattern}$"}
                                          if name == "youtube.play" and key == "id" else {"type": "string"}
                                      ) for key in tool.parameters}},
                    },
                } for name, tool in supported.items()
            ]}}},
        }
        instructions = (
            "Plan the user's desktop request using ONLY the listed actions. Copy user-supplied "
            "values verbatim. For numbers use digit strings. Use {} when no arguments are needed. "
            "If a detail is missing, any part is unsupported, or this is a question, return steps: []. "
            "Do not browse for private sources, prepare arbitrary commands or invent paths, text, "
            "URLs, IDs, targets or values. Choose a single action when it already opens the app. "
            "For example, navigating to a website uses chrome.navigate alone. For a song or video title "
            "use youtube.play_title with the user's title and artist. Use youtube.play only for a literal "
            "video ID. Return JSON only.\n" + catalog
        )
        try:
            raw = self.client.chat([
                {"role": "system", "content": instructions}, {"role": "user", "content": text},
            ], schema=schema)
            data = json.loads(raw)
            if not isinstance(data, dict) or set(data) != {"steps"}:
                raise ValueError
            steps = data["steps"]
            if not isinstance(steps, list) or len(steps) > 5:
                raise ValueError
            if not steps:
                return "Name the app and provide the exact target or value. Use /desktop for supported actions."
            plan = []
            for item in steps:
                if not isinstance(item, dict) or set(item) != {"action", "arguments"}:
                    raise ValueError
                action, args = item["action"], item["arguments"]
                if not isinstance(action, str) or action not in supported or not isinstance(args, dict):
                    raise ValueError
                request = ToolRequest(action, args)
                validate(request, supported)
                if action == "youtube.play" and not VIDEO_ID.fullmatch(args["id"]):
                    raise ValueError
                # A model must not silently choose any value for an action.
                normalized_input = " ".join(text.casefold().split())
                if any(not grounded(normalized_input, key, value) for key, value in args.items()):
                    raise ValueError
                plan.append(request)
            return plan
        except (OllamaError, ToolError, TypeError, ValueError):
            return "LEO could not validate that task. Specify the app, action and target, or use /desktop."

    @staticmethod
    def run(plan, registry, confirm, cancel: Event, *, record=None) -> str:
        """Validate the whole plan, then stop on the first failure, decline or cancellation."""
        if isinstance(plan, str):
            return plan
        for request in plan:
            if request.name not in registry:
                return "Use LEO on the laptop for that action. Enter /desktop for supported actions."
            validate(request, registry)
        outcomes = []
        for request in plan:
            if cancel.is_set():
                outcomes.append("Task canceled before the next action.")
                break
            try:
                output = execute(request, registry, confirm, record=record)
            except ToolError as exc:
                outcomes.append(str(exc))
                break
            outcomes.append(output)
            if output == "Action canceled.":
                break
        return "\n".join(outcomes)


def strip_polite(text: str) -> str:
    return re.sub(r"^\s*(?:(?:can|could|would) you\s+)?(?:please\s+)?", "", text, flags=re.I)


def strip_prefix(text: str) -> str:
    return re.sub(r"^\s*(?:hey\s+)?leo[,!:\s]+", "", text.strip(), flags=re.I)


def sign_in_plan(text: str) -> list[ToolRequest] | str | None:
    request = re.match(r"^(?:help me\s+)?(?:first\s+)?(?:sign|log)\s*(?:in(?:to)?|on)\b", text, re.I)
    if not request:
        return None
    parts = re.split(r"\s+(?:and then|and|then)\s+", text[request.end():], maxsplit=1, flags=re.I)
    target, follow_up = parts[0], parts[1] if len(parts) == 2 else ""
    app = re.search(r"\b(claude|chat\s*gpt)\b", target, re.I)
    if app is None:
        return "Sign in directly in the app or website on your laptop. Keep passwords and verification codes in the app."
    name = app[1].casefold().replace(" ", "")
    search = re.fullmatch(r"(?:search|look up|find)(?:\s+for)?\s+(.+)", follow_up.strip().rstrip(".!?"), re.I)
    sensitive = re.search(r"\b(?:password|passcode|passkey|otp|verification code)\b", text, re.I)
    if search and not sensitive:
        action = "claude.search" if name == "claude" else "chatgpt.sign_in_search"
        return [ToolRequest(action, {"query": search[1]})]
    return [ToolRequest("claude.open" if name == "claude" else "chatgpt.browser", {})]


def grounded(user_input: str, key: str, value: str) -> bool:
    normalized = " ".join(value.casefold().split())
    if key == "url":
        normalized = normalized.removeprefix("https://").removeprefix("http://")
    return bool(re.search(r"(?<![\w.-])" + re.escape(normalized) + r"(?![\w-])", user_input))


def planner_actions(text: str, registry: dict[str, Tool]) -> dict[str, Tool]:
    apps = set()
    for pattern, group in (
        (r"\b(?:chrome|google|browser|website|webpage|web page|tabs?)\b", ("chrome",)),
        (r"\byou\s*tube\b", ("youtube", "chrome")),
        (r"\b(?:vs code|vscode|visual studio code)\b", ("vscode", "explorer")),
        (r"\b(?:explorer|documents)\b", ("explorer",)),
        (r"\bnotepad\b", ("notepad",)),
        (r"\b(?:window|windows|settings)\b", ("windows",)),
    ):
        if re.search(pattern, text, re.I):
            apps.update(group)
    return {name: tool for name, tool in registry.items()
            if tool.parameters is not None and name != "windows.app_launch"
            and (not apps or name.split(".", 1)[0] in apps)}


def youtube_play_request(text: str) -> ToolRequest | None:
    """Keep titles, search-result numbers, and literal video IDs separate."""
    open_youtube = r"(?:(?:open(?: up)?|go to)\s+(?:the\s+)?you\s*tube\s*(?:,\s*|\s+)(?:(?:and|then)\s+)?)?"
    request = re.sub(rf"^{open_youtube}", "", text, flags=re.I)
    search_then_play = re.fullmatch(
        r"(?:search(?:\s+you\s*tube)?\s+for|find|look for)\s+(.+?)\s*,?\s+"
        r"(?:(?:and|then)\s+)+(?:play(?:\s+(?:it|that song|the song|the video))?)(?:\s+on\s+you\s*tube)?",
        request, re.I,
    )
    if search_then_play:
        request = f"play {search_then_play[1]}"
    match = re.fullmatch(r"play\s+(?:me\s+)?(.+?)(?:\s+on\s+you\s*tube)?", request, re.I)
    if not match:
        return None
    target = match[1].strip().strip("\"“”")
    if not target:
        return None
    exact = re.fullmatch(r"exact youtube title\s+(.+)", target, re.I)
    if exact:
        return ToolRequest("youtube.title", {"title": exact[1]})
    rank = re.fullmatch(r"(?:(?:youtube )?(?:video|result)\s+([0-9]{1,2})|(?:the )?first (?:video|result))",
                        target, re.I)
    if rank:
        return ToolRequest("youtube.result", {"index": rank[1] or "1"})
    identifier = youtube_link_id(target)
    if identifier:
        return ToolRequest("youtube.play", {"id": identifier})
    explicit = re.fullmatch(r"(?:youtube )?video id\s+(.+)", target, re.I)
    if explicit:
        return ToolRequest("youtube.play", {"id": explicit[1]})
    if target.startswith(("http://", "https://")):
        return None
    title = re.sub(r"^(?:(?:the|a)\s+)?(?:song|video)(?:\s+(?:called|named))?\s+", "", target, flags=re.I)
    return ToolRequest("youtube.play_title", {"query": title.rstrip().strip("\"“”") or target})


def direct_plan(text: str) -> list[ToolRequest] | None:
    """Cover common voice phrases without invoking the model."""
    clean = strip_polite(strip_prefix(text)).rstrip(".?!")
    exact = {
        "open chrome": "chrome.open", "open a new tab": "chrome.new_tab", "open a new chrome tab": "chrome.new_tab",
        "close the tab": "chrome.close_tab", "close this tab": "chrome.close_tab", "close tab": "chrome.close_tab",
        "pause youtube": "youtube.pause", "resume youtube": "youtube.resume",
        "play the first video": "youtube.result", "check windows volume": "windows.volume",
        "what is my windows volume": "windows.volume",
        "pause the video": "youtube.pause", "pause video": "youtube.pause",
        "resume the video": "youtube.resume", "resume video": "youtube.resume",
    }
    key = clean.casefold().removesuffix(".")
    clean = re.sub(r"^open (?:my |microsoft |ms )?(word|excel|power ?point|paint|chat ?gpt|claude)$",
                   lambda match: "open " + match[1].lower().replace(" ", ""), clean, flags=re.I)
    match = re.fullmatch(
        r"(?:go\s+and\s+)?(?:search|look up|find|ask)(?: for)?\s+(.+?)\s+(?:on|in|using)\s+"
        r"(?:my\s+)?(chat\s*gpt|chatbot|claude)",
        clean, re.I,
    )
    if match:
        app = match[2].casefold().replace(" ", "").replace("chatbot", "chatgpt")
        return [ToolRequest(f"{app}.search", {"query": match[1]})]
    match = re.fullmatch(
        r"(?:ask\s+(?:my\s+)?(chat\s*gpt|claude)\s+to\s+search\s+for|"
        r"search\s+(?:on\s+)?(?:my\s+)?(chat\s*gpt|claude)\s+for)\s+(.+)", clean, re.I,
    )
    if match:
        app = (match[1] or match[2]).casefold().replace(" ", "")
        return [ToolRequest(f"{app}.search", {"query": match[3]})]
    match = re.fullmatch(
        r"open\s+(?:my\s+)?(chat\s*gpt|claude)[, ]+(?:and\s+)?(?:search|look up|find)(?:\s+for)?\s+(.+)", clean, re.I,
    )
    if match:
        return [ToolRequest(f"{match[1].casefold().replace(' ', '')}.search", {"query": match[2]})]
    office = office_request(clean)
    if office:
        if office.name == "office.replace" and clean.casefold().startswith("open "):
            return [office, ToolRequest("office.open", {"path": office.argument["path"]})]
        return [office]
    if clean.casefold() == "open chatgpt":
        return [ToolRequest("chatgpt.open", {})]
    if re.fullmatch(r"(?:resume|retry|continue) (?:the )?chat\s*gpt search", clean, re.I):
        return [ToolRequest("chatgpt.resume", {})]
    if re.fullmatch(r"open (?:my )?chat\s*gpt (?:desktop )?app", clean, re.I):
        return [ToolRequest("chatgpt.open", {})]
    if re.fullmatch(r"open chat\s*gpt in (?:chrome|(?:the )?browser)", clean, re.I):
        return [ToolRequest("chatgpt.browser", {})]
    if re.fullmatch(r"open (?:my )?claude(?: desktop)?(?: app)?", clean, re.I):
        return [ToolRequest("claude.open", {})]
    if re.fullmatch(r"open claude in (?:chrome|(?:the )?browser)", clean, re.I):
        return [ToolRequest("website", "claude")]
    if re.fullmatch(r"open (?:paint|word|excel|powerpoint)", clean, re.I):
        name = clean[5:].casefold()
        return [ToolRequest("application", name)]
    if key in exact:
        return [ToolRequest(exact[key], {"index": "1"} if key == "play the first video" else {})]
    playback = youtube_play_request(clean)
    if playback is not None:
        return [playback]
    match = re.fullmatch(
        r"(?:open you\s*tube[, ]+(?:and\s+)?(?:search for|find)|search you\s*tube for)\s+(.+)", clean, re.I,
    )
    if match:
        return [ToolRequest("youtube.search", {"query": match[1]})]
    match = re.fullmatch(
        r"(?:open linkedin[, ]+(?:and\s+)?(?:search for|find)|(?:search for|find|look for))\s+"
        r"(.+?)(?:\s+on linkedin)?", clean, re.I,
    )
    if match and ("linkedin" in key and re.search(r"\bjobs?\b", match[1], re.I)):
        return [ToolRequest("linkedin_jobs", match[1])]
    count_words = {"one": "1", "two": "2", "three": "3"}
    match = re.fullmatch(r"open the first (one|two|three|[123])(?: relevant)? results?", clean, re.I)
    if match:
        count = count_words.get(match[1].casefold(), match[1])
        return [ToolRequest("chrome.results", {"count": count})]
    match = re.fullmatch(
        r"(?:open chrome\s*(?:,\s*|\s+)(?:and\s+)?)?(?:google|search google for|search for)\s+"
        r"(.+?)(?:\s*,?\s+and open the first (one|two|three|[123])(?: relevant)? results?)?",
        clean, re.I,
    )
    if match and (key.startswith(("google ", "search google for ", "open chrome"))
                  or match[2] or re.search(r"\b(?:tutorials?|online|on the web)\b", match[1], re.I)):
        steps = [ToolRequest("chrome.google", {"query": match[1].rstrip()})]
        if match[2]:
            count = count_words.get(match[2].casefold(), match[2])
            steps.append(ToolRequest("chrome.results", {"count": count}))
        return steps
    patterns = (
        (r"open (?:the )?website\s+(\S+)", "chrome.navigate", "url"),
        (r"(?:go to|navigate to)\s+(\S+)", "chrome.navigate", "url"),
        (r"switch to (?:chrome )?tab\s+([0-9]+)", "chrome.switch_tab", "index"),
        (r"(?:search|find)\s+(?:for\s+)?(?:the\s+)?(.+?)\s+channel on youtube", "youtube.channel", "query"),
        (r"search youtube for\s+(.+)", "youtube.search", "query"),
        (r"(?:set )?youtube volume (?:to )?([0-9]{1,3})\s*%?", "youtube.volume", "percent"),
        (r"set (?:windows|system|speaker) volume to\s+([0-9]{1,3})\s*(?:%|percent)?",
         "windows.set_volume", "percent"),
        (r"find\s+(.+?)\s+on\s+(?:this|the current)\s+page", "chrome.find", "text"),
        (r"(?:click|follow|open)\s+(?:the\s+)?link\s+(?:named\s+|labeled\s+)?(.+)", "chrome.link", "label"),
        (r"open\s+(display|sound|wifi|bluetooth)\s+settings", "windows.settings", "page"),
        (r"(?:focus|switch to)\s+(?:the\s+)?(.+?)\s+window", "windows.focus", "title"),
        (r"minimize\s+(?:the\s+)?(.+?)\s+window", "windows.minimize", "title"),
        (r"maximize\s+(?:the\s+)?(.+?)\s+window", "windows.maximize", "title"),
        (r"create (?:a )?folder (?:called|named)\s+(.+)", "explorer.folder", "path"),
        (r"create (?:a )?(?:python )?file (?:called|named)\s+(.+)", "vscode.create", "path"),
        (r"open\s+(?:my\s+)?(.+?)(?:\s+project)?\s+in\s+(?:vs code|vscode|visual studio code)",
         "vscode.open", "path"),
    )
    for pattern, action, parameter in patterns:
        match = re.fullmatch(pattern, clean, re.I)
        if match:
            return [ToolRequest(action, {parameter: match[1].strip().strip('"')})]
    match = re.fullmatch(r"find\s+(?:my\s+)?(.+?)\s+in\s+(.+)", clean, re.I)
    if match:
        return [ToolRequest("explorer.search", {"filename": match[1], "folder": match[2]})]
    return None


def office_request(text: str) -> ToolRequest | None:
    save = re.fullmatch(r"save\s+(?:(?:this|that|the|current)\s+(?:file|document)\s+|it\s+)?"
                        r"(?:as|with the name(?: of)?|under the name(?: of)?)\s+(.+)", text, re.I)
    if save:
        return ToolRequest("office.save_copy", {"name": save[1].strip('"')})
    path = r'(?:"([^"]+\.(?:docx|pptx|xlsx))"|(.+?\.(?:docx|pptx|xlsx)))'
    match = re.fullmatch(r'open\s+(?:file\s+)?' + path, text, re.I)
    if match:
        return ToolRequest("office.open", {"path": match[1] or match[2]})
    match = re.fullmatch(r'(?:open|show(?: me)?)\s+(.+?)\s+in\s+(?:microsoft\s+)?'
                         r'(word|excel|power\s*point)', text, re.I)
    if match:
        return ToolRequest("office.find", {"name": match[1].strip('"'), "app": match[2].lower().replace(" ", "")})
    match = re.fullmatch(r'(?:open|show(?: me)?)\s+((?:that|the|last|same)\s+(?:file|document)|it)', text, re.I)
    if match:
        return ToolRequest("office.find", {"name": match[1], "app": "office"})
    match = re.fullmatch(r'(?:open|show me)\s+((?:my|the)\s+.+)', text, re.I)
    if match and re.search(r"\b(?:report|resume|résumé|cv|proposal|contract|document|letter|presentation|spreadsheet)\b",
                           match[1], re.I):
        return ToolRequest("office.find", {"name": match[1], "app": "office"})
    match = re.fullmatch(r'open\s+(.+?)\s+in\s+(?:microsoft\s+)?paint', text, re.I)
    if match:
        return ToolRequest("paint.open", {"path": match[1].strip('"')})
    match = re.fullmatch(r'replace\s+["“]([^"”]+)["”]\s+with\s+["“]([^"”]+)["”]\s+in\s+' + path,
                         text, re.I)
    if match:
        return ToolRequest("office.replace", {"path": match[3] or match[4], "old": match[1], "new": match[2]})
    match = re.fullmatch(r'(?:edit|open)\s+' + path +
                         r'(?:\s*[:,]\s*|\s+and\s+)(?:replace|change)\s+["“]([^"”]+)["”]'
                         r'\s+(?:with|to)\s+["“]([^"”]+)["”]', text, re.I)
    if match:
        return ToolRequest("office.replace", {"path": match[1] or match[2], "old": match[3], "new": match[4]})
    match = re.fullmatch(r'set\s+(?:cell\s+)?(.+?![A-Za-z]{1,3}[1-9][0-9]*)\s+to\s+(.+?)\s+in\s+' + path, text, re.I)
    if match:
        return ToolRequest("office.cell", {"path": match[3] or match[4], "cell": match[1].strip('"'),
                                           "value": match[2].strip('"')})
    return None
