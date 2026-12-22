"""Recognize explicit PSX news requests from the paired WhatsApp self-chat."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

START = re.compile(r"^(?:(?:hey|hi|ok|okay|please|harry|hari|hurry|leo)\s+)*")
REQUEST = re.compile(
    r"(?:keep me (?:update|updated|up to date)(?: (?:on|with|about) (?:the )?(?:psx|stock market|market|financial|pakistan) news)?"
    r"|(?:psx|pakistan stock market|stock market) (?:news|news update|update)"
    r"|(?:show|send|give|tell) me (?:the )?(?:latest |new )?(?:psx|stock market|financial) news)"
)


def is_news_request(question: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", " ", question.casefold()).strip()
    normalized = re.sub(r"\bkeepme\b", "keep me", normalized)
    normalized = START.sub("", normalized)
    normalized = re.sub(r"\s+please$", "", normalized)
    return bool(REQUEST.fullmatch(normalized))


def request_news_update(question: str) -> str | None:
    if not is_news_request(question):
        return None
    root = os.environ.get("LOCALAPPDATA")
    if not root:
        return "The local news monitor is unavailable on this computer."
    directory = Path(root) / "LEO" / "whatsapp" / "psx-news" / "commands"
    identifier = uuid4().hex
    try:
        directory.mkdir(parents=True, exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            return "The local news request queue is unavailable."
        packet = {"id": identifier, "requested_at": datetime.now(timezone.utc).isoformat()}
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as output:
            temporary = Path(output.name)
            json.dump(packet, output)
        try:
            os.replace(temporary, directory / f"{identifier}.command.json")
        finally:
            temporary.unlink(missing_ok=True)
    except OSError:
        return "I could not queue the PSX news request. Please try again."
    return "Got it. I'm checking the latest PSX news and will send the update here shortly."
