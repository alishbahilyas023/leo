"""Stage exact file contents for a single, user-approved external delivery."""

import base64
import re
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from time import monotonic

from integrations.gmail.client import access_token, gmail, mailbox, send_identity
from integrations.http import IntegrationError
from security.permissions import ToolError
from tools.office import OfficeFiles

MAX_ATTACHMENT = 8 * 1024 * 1024
SEND_REQUEST = re.compile(r"send\s+(?:the file\s+|file\s+)?(.+?)\s+to\s+(.+?)\s+(?:via|on|using)\s+(whatsapp|gmail)[.!?]?",
                          re.I | re.S)
SELF_SEND = re.compile(r"send\s+(?:me\s+(?:(?:the\s+)?(?:edited\s+)?file\s+)?(.+?)|"
                       r"(.+?)\s+to\s+me)\s+(?:on|via|using)\s+wha?ts\s*app[.!?]?", re.I)


@dataclass(frozen=True)
class PendingFile:
    channel: str
    recipient: str
    filename: str
    data: bytes
    expires: float

    def preview(self) -> str:
        detail = (f" Email subject: File: {self.filename}. Message: Please find the requested file attached."
                  if self.channel == "gmail" else "")
        destination = "your WhatsApp Message yourself chat" if self.recipient == "self" else (
            f"{self.recipient} through {self.channel}"
        )
        return (f"Send {self.filename} ({len(self.data):,} bytes) to {destination}? "
                f"{detail} Type yes within five minutes to send this exact copy, or no to cancel.")


def prepare_file(workspace, match):
    name, target, channel = match.groups()
    channel = channel.lower()
    recipient = target.strip()
    if channel == "whatsapp":
        if not re.fullmatch(r"\+[1-9][0-9]{7,14}", recipient):
            raise ToolError("Use the recipient's full WhatsApp number with its country code, such as +923001234567.")
    else:
        if "@" not in recipient or len(recipient) > 254:
            raise ToolError("Give the recipient's exact Gmail or other email address.")
        recipient = mailbox(recipient)
    path = workspace.path(name.strip().strip('"“”'))
    return stage_file(path, channel, recipient)


def prepare_self_file(workspace, name):
    path = OfficeFiles(workspace).resolve_document(name)
    return stage_file(path, "WhatsApp", "self")


def stage_file(path, channel, recipient):
    if not path.is_file():
        raise ToolError("Choose one file inside an approved folder.")
    with path.open("rb") as handle:
        data = handle.read(MAX_ATTACHMENT + 1)
    if not data or len(data) > MAX_ATTACHMENT:
        raise ToolError("Choose a nonempty file up to 8 MiB.")
    return PendingFile(channel, recipient, path.name, data, monotonic() + 300)


def send_gmail_file(pending: PendingFile) -> str:
    token = access_token("gmail-send")
    sender = send_identity(token)
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = sender
    message["To"] = pending.recipient
    message["Subject"] = f"File: {pending.filename}"
    message.set_content("Please find the requested file attached.")
    message.add_attachment(pending.data, maintype="application", subtype="octet-stream", filename=pending.filename)
    encoded = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    try:
        receipt = gmail("/messages/send", token=token, payload={"raw": encoded})
    except IntegrationError as exc:
        raise IntegrationError("Could not verify the attachment send. Check Gmail Sent before trying again.") from exc
    if not receipt.get("id"):
        raise IntegrationError("Could not verify the attachment send. Check Gmail Sent before trying again.")
    return f"Gmail accepted {pending.filename} for {pending.recipient}."
