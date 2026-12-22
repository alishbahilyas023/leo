"""Bounded local inbox for the paired WhatsApp bridge."""
import json
from datetime import datetime
from time import time

from desktop.activity import activity_directory


def previews():
    root = activity_directory()
    rows = []
    if root:
        try:
            rows = json.loads((root / "inbox.json").read_text(encoding="utf8"))
        except (OSError, ValueError):
            pass
    lines = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("at"), (float, int)):
            continue
        if "sender" in row and "text" in row and 0 <= time() - row["at"] < 86400:
            stamp = datetime.fromtimestamp(row["at"]).strftime("%H:%M")
            lines.append(f"{stamp}  {row['sender']}  /  {row['text']}")
    return "\n".join(lines) or "No recent messages from the paired bridge."
