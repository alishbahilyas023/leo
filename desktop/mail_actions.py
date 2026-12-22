"""Explicit mail intents. Speech can prepare a send, never approve one."""
import re

from integrations.http import IntegrationError


def voice_command(text, ids):
    text = re.sub(r"^hey[, ]+leo[, ]+", "", text.strip(), flags=re.I).rstrip(".?!")
    if re.fullmatch(r"(?:please )?send (?:the |this )?(?:draft|email|mail)", text, re.I):
        return "send"
    reply = re.fullmatch(r"reply to (?:the )?(?:email|mail|message)(?: number)? (one|two|three|four|five|[1-5])[, :]+(?:saying )?(.+)", text, re.I)
    if reply:
        number, words = reply.groups()
        index = int(number)-1 if number.isdigit() else "one two three four five".split().index(number.lower())
        if index >= len(ids):
            raise IntegrationError("Check the numbered inbox and choose an available message.")
        return f"draft {ids[index]} {words}"
    match = re.fullmatch(r"(?:please )?(?:send|write|draft|compose) (?:an? )?(?:email|mail|message) to (.+?) (?:saying|that|about) (.+)", text, re.I)
    if match:
        recipient, words = match.groups()
        recipient = re.sub(r" at ", "@", recipient, flags=re.I)
        recipient = re.sub(r" dot ", ".", recipient, flags=re.I).strip(", ")
        if "|" in recipient:
            raise IntegrationError("Please repeat the email address.")
        return f"compose {recipient} | AUTO | {words}"
    return None
