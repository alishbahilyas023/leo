"""Validate, authorize, execute and audit desktop requests."""

import json
from collections.abc import Callable
from datetime import datetime, timezone

from core.intent_router import ToolRequest
from core.tool_registry import Tool
from security.permissions import ToolError, is_link_or_reparse, output_directory


def audit(action: str, outcome: str) -> None:
    """Append minimal metadata without saving prompts, filenames or output."""
    try:
        path = output_directory("data", "logs") / "desktop.jsonl"
        try:
            redirected = is_link_or_reparse(path.lstat())
        except FileNotFoundError:
            redirected = False
        if redirected:
            raise ToolError("The desktop audit log must be a regular project file.")
        with path.open("a", encoding="utf-8") as log:
            log.write(json.dumps({
                "time": datetime.now(timezone.utc).isoformat(),
                "action": action,
                "outcome": outcome,
            }) + "\n")
    except OSError as exc:
        raise ToolError("Could not write the desktop audit log.") from exc


def execute(
    request: ToolRequest,
    registry: dict[str, Tool],
    confirm: Callable[[str], bool],
    *,
    record: Callable[[str, str], None] | None = None,
) -> str:
    """Run one registered action, obtaining confirmation from the terminal if needed."""
    tool = registry.get(request.name)
    if tool is None:
        raise ToolError("This desktop action is unavailable.")
    argument = request.argument
    if (
        not isinstance(argument, str)
        or bool(argument) != tool.takes_argument
        or len(argument) > 120
        or not (argument.isprintable() or not argument)
    ):
        raise ToolError("Invalid input for this desktop action.")
    if tool.confirmation and not confirm(tool.confirmation):
        audit(request.name, "declined")
        if record is not None:
            record(request.name, "declined")
        return "Action canceled."
    audit(request.name, "requested")
    outcome = "failed"
    try:
        result = tool.handler(argument)
        outcome = "completed"
    except ImportError as exc:
        audit(request.name, "failed")
        raise ToolError("Install the packages in requirements-desktop.txt first.") from exc
    except OSError as exc:
        audit(request.name, "failed")
        raise ToolError(f"{tool.description} failed. {exc}") from exc
    except ToolError:
        audit(request.name, "failed")
        raise
    except KeyboardInterrupt:
        outcome = "interrupted"
        audit(request.name, outcome)
        raise
    finally:
        if record is not None:
            record(request.name, outcome)
    try:
        audit(request.name, "completed")
    except ToolError:
        return f"{result}\nLEO could not record the final audit entry."
    return result
