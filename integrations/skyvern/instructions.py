"""Convert explicit browser instructions into bounded, reviewable steps."""

import json
import re
from urllib.parse import urlsplit

from security.permissions import ToolError
from tools.browser_session import public_url

OPERATIONS = ("open", "jobs", "click", "fill", "scroll", "inspect", "extract", "validate", "download")
SECRET = re.compile(
    r"pass[\s_-]*(?:word|phrase|code)|\b(?:pwd|otp|cvv|cvc|pin|credential|secret)\b|"
    r"(?:api|private|access)[\s_-]*key|(?:auth|access|refresh)[\s_-]*token|"
    r"one[\s_-]*time[\s_-]*(?:code|password)|recovery[\s_-]*(?:code|phrase)|credit[\s_-]*card|"
    r"session[\s_-]*(?:token|id)|\b(?:authorization|bearer|cookie)\b",
    re.I,
)
SCHEMA = {"type": "object", "required": ["steps"], "properties": {
    "steps": {"type": "array", "maxItems": 12, "items": {
        "type": "object", "additionalProperties": False, "required": ["action", "target", "value"],
        "properties": {"action": {"enum": list(OPERATIONS)},
                       "target": {"type": "string"}, "value": {"type": "string"}},
    }},
}}
LINES = (
    (r"(?:open|go to|visit|navigate to)\s+(\S+)", "open"),
    (r"(?:search for|find)\s+(.+)\s+jobs", "jobs"),
    (r"click\s+(.+)", "click"),
    (r"fill\s+(.+?)\s+(?:with|:)\s+(.+)", "fill"),
    (r"scroll\s+(up|down)", "scroll"),
    (r"inspect(?: the page| the browser)?", "inspect"),
    (r"extract\s+(headings|links|tables|jobs)", "extract"),
    (r"(?:validate|check)(?: that)?\s+(?:the page contains|page contains|contains)\s+(.+)", "validate"),
    (r"download\s+(.+)", "download"),
)


def allowed_url(value):
    url = public_url(value)
    if SECRET.search(urlsplit(url).query):
        raise ToolError("Use a public page URL without authentication parameters.")
    return url


def validate_steps(steps):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise ToolError("Provide between one and twelve browser steps.")
    validated = []
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"action", "target", "value"}:
            raise ToolError("The browser plan has an invalid step.")
        action, target, value = (step[key] for key in ("action", "target", "value"))
        if action not in OPERATIONS or not all(isinstance(part, str) for part in (target, value)):
            raise ToolError("The browser plan has an unsupported action.")
        if any(len(part) > 500 or (part and not part.isprintable()) or SECRET.search(part)
               for part in (target, value)):
            raise ToolError("Browser steps must be short and must exclude private authentication data.")
        if (action == "fill") != bool(value) or (action == "inspect") != (not target):
            raise ToolError("The browser step is missing its target or text.")
        if action == "open":
            allowed_url(target)
        if (action == "scroll" and target not in {"up", "down"}
                or action == "extract" and target not in {"headings", "links", "tables", "jobs"}):
            raise ToolError("Choose up/down for scrolling or headings/links/tables/jobs for extraction.")
        validated.append({"action": action, "target": target, "value": value})
    if validated[0]["action"] not in {"open", "jobs"}:
        raise ToolError("Start the workflow by opening a public website or searching for jobs.")
    return validated


def plan(text, client=None):
    text = text.strip()
    if not text or len(text) > 2200 or SECRET.search(text):
        raise ToolError("Enter a short browser instruction without passwords, tokens or authentication codes.")
    steps = []
    for directive in filter(None, map(str.strip, text.splitlines())):
        for expression, action in LINES:
            match = re.fullmatch(expression, directive, re.I)
            if match:
                arguments = [part.strip().strip('"') for part in match.groups()]
                if action in {"scroll", "extract"}:
                    arguments[0] = arguments[0].lower()
                steps.append(dict(action=action, target=arguments[0] if arguments else "",
                                  value=arguments[1] if len(arguments) > 1 else ""))
                break
        else:
            if client is None:
                raise ToolError("Use explicit browser steps, one per line. See the Browser page examples.")
            return _interpret(text, client)
    return validate_steps(steps)


def _interpret(text, client):
    client.check_model()
    answer = client.chat([
        {"role": "system", "content": (
            "Translate the user's request to sequential browser steps. Use exact words from the user for "
            "open URLs, job queries, button or link labels, field labels and values. Never invent a site, "
            "a click, a download label, or form data. Use jobs for a job query and extract target jobs "
            "for structured results. Other extract targets are links, headings, tables. Use inspect with "
            "empty target. Use validate with visible text. Use scroll with up or down. Every step has "
            "action, target, value; value is empty except for fill. Return no steps if ambiguous. "
            "The browser is initially blank. Start with open or jobs. Open includes navigating to, "
            "visiting and loading a named website. A website address is never a click label. "
            'Example: "Could you visit example.com?" yields {"steps":[{"action":"open",'
            '"target":"example.com","value":""}]}.'
        )},
        {"role": "user", "content": text},
    ], schema=SCHEMA)
    try:
        steps = validate_steps(json.loads(answer)["steps"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ToolError("The local model did not produce a usable browser plan.") from exc
    for step in steps:
        if step["action"] not in {"scroll", "extract", "inspect"}:
            if any(part.casefold() not in text.casefold() for part in (step["target"], step["value"])):
                raise ToolError("The local model introduced a target or value outside your instruction.")
    return steps


def browser_instruction(text):
    """Reserve the desktop /browser prefix without changing existing app routes."""
    parts = text.split(maxsplit=1)
    if parts and parts[0].casefold() == "/browser":
        return parts[1].strip() if len(parts) == 2 else ""
    return None
