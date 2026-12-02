"""Gmail read and send permissions, OAuth refresh, and message decoding."""

import base64
import binascii
import json
import re
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from urllib.parse import quote, urlencode

from integrations.credentials import load, save
from integrations.http import IntegrationError, request_json, terminal_text

SCOPES = {
    "gmail-read": ["https://www.googleapis.com/auth/gmail.readonly"],
    "gmail-send": ["https://www.googleapis.com/auth/gmail.send", "openid",
                  "https://www.googleapis.com/auth/userinfo.email"],
}
_TOKEN_URI = "https://oauth2.googleapis.com/token"
_BASE = "/gmail/v1/users/me"


def access_token(account: str) -> str:
    """Load and refresh a credential restricted to its configured scope set."""
    try:
        import truststore

        truststore.inject_into_ssl()
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise IntegrationError("Install requirements-integrations.txt first.") from exc
    raw = load(account)
    if not raw:
        raise IntegrationError(f"Connect first with python -m integrations.setup {account} CLIENT_JSON.")
    try:
        data = json.loads(raw)
        if data["token_uri"] != _TOKEN_URI or set(data["scopes"]) != set(SCOPES[account]):
            raise ValueError("Unexpected credential configuration")
        credential = Credentials.from_authorized_user_info(data, scopes=SCOPES[account])
        if not credential.valid:
            credential.refresh(Request())
            save(account, credential.to_json(strip=["id_token"]))
        if not credential.token:
            raise ValueError("Missing access token")
        return credential.token
    except IntegrationError:
        raise
    except Exception as exc:
        raise IntegrationError(f"Gmail authorization could not be refreshed. Reconnect {account}.") from exc


def gmail(path: str, *, token: str, payload: dict | None = None) -> dict:
    """Call a known Gmail endpoint for the authenticated mailbox."""
    data = request_json("gmail.googleapis.com", _BASE + path, token=token, payload=payload)
    if not isinstance(data, dict):
        raise IntegrationError("Gmail returned an unexpected response.")
    return data


def send_identity(token: str) -> str:
    """Verify the sender account on Google's identity endpoint."""
    identity = request_json("openidconnect.googleapis.com", "/v1/userinfo", token=token)
    if not isinstance(identity, dict) or identity.get("email_verified") is not True:
        raise IntegrationError("Could not verify the Google account for sending.")
    return mailbox(identity.get("email", ""))


def mailbox(address: str) -> str:
    """Validate a single conservatively formatted mailbox address."""
    if not isinstance(address, str) or not re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+", address
    ):
        raise IntegrationError("The message did not identify one valid reply mailbox.")
    return address


def message_id(value: str) -> str:
    """Validate a Gmail message identifier used in an API path."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise IntegrationError("Enter one message ID from the Gmail listing.")
    return quote(value, safe="")


@dataclass(frozen=True)
class Message:
    """Plain-text view of a message and headers needed to reply."""

    thread: str
    subject: str
    sender: str
    date: str
    body: str
    reply_to: str
    original_id: str
    references: str


def get_message(identifier: str, token: str) -> Message:
    """Decode the RFC 822 message and render its inline plain text."""
    raw = gmail(f"/messages/{message_id(identifier)}?format=raw", token=token)
    try:
        encoded = raw["raw"]
        mail = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        )
        plain = mail.get_body(preferencelist=("plain",))
        body = plain.get_content() if plain is not None else raw.get("snippet", "")
        reply = mail["Reply-To"] if "Reply-To" in mail else mail["From"]
        addresses = getattr(reply, "addresses", ())
        return Message(
            raw["threadId"], terminal_text(str(mail.get("Subject", ""))),
            terminal_text(str(mail.get("From", ""))), terminal_text(str(mail.get("Date", ""))),
            terminal_text(body)[:12_000],
            addresses[0].addr_spec if len(addresses) == 1 else "",
            str(mail.get("Message-ID", "")), str(mail.get("References", "")),
        )
    except (KeyError, TypeError, ValueError, LookupError, binascii.Error) as exc:
        raise IntegrationError("Could not decode that email.") from exc


def list_messages(query: str, token: str) -> list[tuple[str, str, str, str]]:
    """Read up to five inbox results with selected metadata headers."""
    search = "in:inbox" + (f" ({query})" if query else "")
    page = gmail("/messages?" + urlencode({"q": search, "maxResults": 5}), token=token)
    result = []
    for item in page.get("messages", []):
        identifier = message_id(item["id"])
        detail = gmail(
            f"/messages/{identifier}?format=metadata&metadataHeaders=From"
            "&metadataHeaders=Subject&metadataHeaders=Date", token=token,
        )
        fields = {row["name"].lower(): terminal_text(row["value"]) for row in detail["payload"]["headers"]}
        result.append((identifier, fields.get("from", ""), fields.get("subject", ""), fields.get("date", "")))
    return result
