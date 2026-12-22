"""Private loopback webhook joining Baileys to LEO's local chat and voice stack."""

import hmac
import base64
import json
import os
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from collections.abc import Callable
from threading import Event, Thread
from time import monotonic, sleep
from contextlib import suppress

from config import DEFAULT_MODEL
from core.application_control import ApplicationControl, strip_polite, strip_prefix
from core.assistant import Assistant
from core.task_executor import execute
from core.task_executor import validate
from core.tool_registry import build_registry
from integrations.github.client import handle_github
from integrations.gmail.commands import GmailCommands
from integrations.http import IntegrationError
from integrations.whatsapp.app_controls import AppAction, app_command
from integrations.whatsapp.audio import MAX_VOICE_BYTES, decode_note, synthesize_note
from integrations.whatsapp.psx_news import request_news_update
from integrations.whatsapp.file_delivery import (
    SELF_SEND, SEND_REQUEST, PendingFile, prepare_file, prepare_self_file, send_gmail_file,
)
from llm.ollama_client import OllamaClient, OllamaError
from security.permissions import ToolError
from tools.workspace import Workspace
from tools.office import OfficeFiles
from voice.microphone import VoiceError
from voice.speech_to_text import Transcriber

MAX_PROMPT_LENGTH = 4000
DESKTOP_ACTIONS = {
    "application", "website", "project_folder", "system_info",
    "youtube_video", "linkedin_jobs", "linkedin_job",
}
DESKTOP_HELP = (
    "Send Open followed by an app's Windows Start menu name, for example Open Calculator. "
    "Send List apps to see installed names, or Show controls in Calculator to see available actions. "
    "You can also open YouTube, GitHub, LinkedIn or the LEO project folder, and ask for battery status, "
    "available storage, system health or running apps. Say Open YouTube and play TITLE to search and play, "
    "Search LinkedIn jobs for ROLE, or Open LinkedIn job ID. "
    "Try Search YouTube for TITLE and then Play the first video in LEO's Chrome session. "
    "Type /github or /gmail for account commands. "
    "Search for TOPIC on ChatGPT or Claude, open an approved Office file, or send FILE to NUMBER via WhatsApp. "
    "For sensitive actions, follow the approval instructions in the preview."
)


class WhatsAppAssistant:
    """Keep a separate short chat history with local inference and voice processing."""

    def __init__(self, client: OllamaClient):
        self.assistant = Assistant(client)
        self.automation = ApplicationControl(client, chatgpt_profile="chatgpt-whatsapp")
        self.transcriber = Transcriber()
        self.desktop = build_registry(())
        self.gmail = GmailCommands(client)
        self.mail_confirmation: tuple[str, str, float] | None = None
        self.desktop_confirmation = None
        self.pending_file: PendingFile | None = None
        self.roots = self.load_roots()

    def warm(self) -> None:
        """Preload models without blocking startup or requiring a voice model."""
        with suppress(OllamaError):
            self.assistant.client.warm()
        with suppress(VoiceError):
            self.transcriber.load("en")

    @staticmethod
    def load_roots() -> tuple[Path, ...]:
        """Read explicitly selected roots from the local launcher environment."""
        roots = []
        for value in filter(None, os.environ.get("LEO_WHATSAPP_ROOTS", "").split(os.pathsep)):
            try:
                folder = Path(value).resolve(strict=True)
            except (OSError, RuntimeError, ValueError):
                continue
            if folder.is_dir() and folder != Path(folder.anchor):
                roots.append(folder)
        return tuple(dict.fromkeys(roots))

    def text(self, question: str) -> str | dict[str, str]:
        return self.reply(question)

    def reply(self, question: str, *, voice: bool = False) -> str | dict[str, str]:
        try:
            if re.match(r"^\s*hey[ ,]+leo\b", question, re.I):
                from desktop.activity import activity_directory
                folder = activity_directory()
                if folder:
                    with suppress(OSError):
                        folder.mkdir(parents=True, exist_ok=True)
                        (folder / "dashboard.pulse").touch()
                if re.fullmatch(r"\s*hey[ ,]+leo[.!?, ]*", question, re.I):
                    return "I'm here. What do you need?"
            from desktop.mail_actions import voice_command
            spoken_command = strip_polite(strip_prefix(question)).strip()
            if re.match(r"^(?:send|draft|write|compose) (?:an? )?(?:email|mail) to ", spoken_command, re.I):
                mail = voice_command(spoken_command, ())
                if mail:
                    result = self.mail_command(mail)
                    return "Draft ready. Type /gmail preview to review it." if voice else result
            news_reply = request_news_update(question)
            if news_reply is not None:
                self.pending_file = None
                return news_reply
            command_text = strip_polite(strip_prefix(question)).strip()
            send = SEND_REQUEST.fullmatch(command_text)
            self_send = SELF_SEND.fullmatch(command_text)
            answer = command_text.lower().rstrip(".!")
            if self_send:
                self.pending_file = None
                self.pending_file = prepare_self_file(Workspace(self.roots), self_send[1] or self_send[2])
                return self.pending_file.preview()
            if send:
                self.pending_file = None
                self.pending_file = prepare_file(Workspace(self.roots), send)
                return self.pending_file.preview()
            if answer in {"yes", "no"} and self.pending_file:
                pending = self.pending_file
                if answer == "yes" and voice:
                    return "Please type yes to confirm sending the file, or no to cancel."
                self.pending_file = None
                if answer == "no":
                    return "File send canceled."
                if monotonic() >= pending.expires:
                    return "That file approval expired. Send the original request again."
                if pending.channel == "gmail":
                    return send_gmail_file(pending)
                recipient = "self" if pending.recipient == "self" else pending.recipient[1:]
                return {"recipient": recipient, "filename": pending.filename,
                        "data": base64.b64encode(pending.data).decode("ascii")}
            self.pending_file = None
            github = re.fullmatch(
                r"(?:show(?: me)?|list|check|get)\s+(?:the\s+)?(?:latest\s+|open\s+)?"
                r"(commits|issues|pull requests)\s+(?:for|in|on|of)\s+(?:the\s+)?(?:github\s+)?"
                r"([A-Za-z0-9-]+/[A-Za-z0-9_.-]+?)(?:[.!?])?",
                strip_polite(strip_prefix(question)), re.I,
            )
            if github:
                action = {"pull requests": "pulls"}.get(github[1].lower(), github[1].lower())
                return handle_github(f"{action} {github[2]}")
            prefix, _, command = question.strip().partition(" ")
            if prefix.lower() in {"/approve", "/preview", "/cancel"}:
                if voice:
                    return "Type /preview to review this action and approve or cancel it from WhatsApp."
                pending = self.desktop_confirmation
                if pending is None or monotonic() >= pending[3]:
                    self.desktop_confirmation = None
                    return "No pending desktop action. Send your request again."
                code, perform, preview, _ = pending
                if prefix.lower() == "/preview":
                    return preview
                self.desktop_confirmation = None
                if prefix.lower() == "/cancel":
                    return "Desktop action canceled."
                if not secrets.compare_digest(command.strip().encode(), code.encode()):
                    return "Approval code did not match. Send the desktop request again."
                return perform()
            if prefix.lower() in {"/gmail", "/github"}:
                if voice:
                    return f"Type {prefix.lower()} in WhatsApp to review account details in text."
                if prefix.lower() == "/github":
                    return handle_github(command)
                return self.mail_command(command)
            app_reply = app_command(command_text)
            if isinstance(app_reply, AppAction):
                return self.preview_action(app_reply.preview(), app_reply.perform, voice=voice)
            if app_reply is not None:
                return app_reply
            cancel = Event()
            registry = self.automation.actions(self.roots, cancel, remote=True, phone_control=True)
            plan = self.automation.plan(question, registry)
            if isinstance(plan, list) and len(plan) == 1:
                request = plan[0]
                if request.name == "help":
                    return DESKTOP_HELP
                tool = self.desktop.get(request.name)
                if request.name in self.desktop and (
                    request.name not in DESKTOP_ACTIONS or tool.confirmation
                ):
                    return "Use LEO on the laptop for that action. Send /desktop for WhatsApp commands."
                if tool:
                    return execute(request, self.desktop, lambda _: False)
            if isinstance(plan, list) and all(request.name in registry for request in plan):
                tools = [validate(request, registry) for request in plan]
                if any(tool.confirmation for tool in tools):
                    self.desktop_confirmation = None
                    extensions = {"office.replace": {".docx", ".pptx"}, "office.cell": {".xlsx"}}
                    for request in plan:
                        if request.name in extensions:
                            OfficeFiles(Workspace(self.roots)).selected(request.argument, extensions[request.name])
                        elif request.name == "office.save_copy":
                            OfficeFiles(Workspace(self.roots)).copy_paths(request.argument)
                    preview = "\n".join(
                        f"{tool.description}\n{json.dumps(request.argument, ensure_ascii=False)}"
                        for request, tool in zip(plan, tools)
                    )
                    if len(preview) > 12_000:
                        return "This plan is too long to preview in WhatsApp. Shorten the request."
                    return self.preview_action(preview, lambda: self.run_approved_plan(plan), voice=voice)
            if plan is not None:
                return self.automation.run(plan, registry, lambda _: False, cancel)
        except (ToolError, IntegrationError) as exc:
            return str(exc)
        except OSError:
            return "LEO could not read the requested file or open the application."

        guidance = (
            "Answer conversationally. This chat model cannot take actions on the laptop. "
            "Never ask users to share passwords, passkeys, one-time codes, or credentials. "
            "For sign-in help, tell users to enter their credentials only in the app's own sign-in screen. "
            "Never claim you performed an action. If asked to control the laptop, "
            "tell the user to send /desktop for supported commands."
        )
        if voice:
            guidance += " Reply briefly in English for a voice note."
        return self.assistant.ask(question, instructions=guidance)

    def preview_action(self, preview: str, perform: Callable[[], str], *, voice: bool) -> str:
        code = f"{secrets.randbelow(1_000_000):06d}"
        preview += f"\n\nType /approve {code} within five minutes, or /cancel."
        self.desktop_confirmation = (code, perform, preview, monotonic() + 300)
        return "This task needs approval. Type /preview to see the exact plan and code." if voice else preview

    def run_approved_plan(self, plan) -> str:
        cancel = Event()
        registry = self.automation.actions(self.roots, cancel, remote=True, phone_control=True)
        return self.automation.run(plan, registry, lambda _: True, cancel)

    def mail_command(self, command: str) -> str:
        """Require a fresh, single-use code for the exact email preview."""
        action, _, argument = command.strip().partition(" ")
        action = action.lower()
        if action == "send":
            if argument:
                pending, self.mail_confirmation = self.mail_confirmation, None
                if pending is None or not hmac.compare_digest(
                    argument.strip().encode("utf-8"), pending[0].encode("ascii")
                ) or monotonic() >= pending[2]:
                    return "The send code is invalid or expired. Type /gmail send for a fresh preview."
                return self.gmail.run("send", lambda preview: preview == pending[1])

            preview_text = ""

            def capture_preview(preview: str) -> bool:
                nonlocal preview_text
                preview_text = preview
                return False

            self.gmail.run("send", capture_preview)
            code = secrets.token_hex(4)
            self.mail_confirmation = (code, preview_text, monotonic() + 300)
            return f"{preview_text}\n\nTo approve, type /gmail send {code} within five minutes."

        if action in {"compose", "draft", "edit", "discard"}:
            self.mail_confirmation = None
        return self.gmail.run(command, lambda _: False)

    def voice(self, audio: bytes) -> bytes:
        text = self.transcriber.transcribe_pcm(decode_note(audio), "en", endpointed=True)
        if not text:
            raise VoiceError("LEO could not hear an English question in that note.")
        answer = self.reply(text, voice=True)
        if not isinstance(answer, str):
            raise VoiceError("Type yes to approve a file send.")
        return synthesize_note(answer)


def make_server(token: str, assistant: WhatsAppAssistant) -> HTTPServer:
    """Bind a per-launch authenticated JSON/audio endpoint on loopback only."""
    authorization = f"Bearer {token}".encode("ascii")

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, *_):
            pass

        def do_POST(self):
            provided = self.headers.get("Authorization", "").encode("latin-1")
            if not hmac.compare_digest(provided, authorization):
                self.error(401, "Authorization is required.")
                return
            if self.path not in ("/v1/prompt", "/v1/voice"):
                self.error(404, "Unknown webhook route.")
                return
            voice = self.path == "/v1/voice"
            media = "audio/ogg" if voice else "application/json"
            if self.headers.get_content_type() != media:
                self.error(415, "Unexpected webhook content type.")
                return
            if self.headers.get("Transfer-Encoding") is not None:
                self.error(400, "Use a fixed content length.")
                return
            length = self.headers.get("Content-Length", "")
            if len(length) > 8 or not length.isascii() or not length.isdecimal():
                self.error(400, "A content length is required.")
                return
            length = int(length)
            if length > (MAX_VOICE_BYTES if voice else 24_000):
                self.error(413, "This request exceeds the local size limit.")
                return
            try:
                payload = self.rfile.read(length)
                if len(payload) != length:
                    raise ValueError("incomplete body")
                if voice:
                    self.respond(200, "audio/ogg; codecs=opus", assistant.voice(payload))
                else:
                    data = json.loads(payload)
                    prompt = data.get("prompt") if isinstance(data, dict) else None
                    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_LENGTH:
                        self.error(400, "Send a text question of 1–4000 characters.")
                        return
                    reply = assistant.text(prompt.strip())
                    response = {"reply": reply} if isinstance(reply, str) else {"fileDelivery": reply}
                    self.respond(200, "application/json", json.dumps(response, ensure_ascii=True).encode("utf-8"))
            except OllamaError:
                self.error(503, "Local Qwen is unavailable. Check that Ollama is running.")
            except VoiceError as exc:
                self.error(422, str(exc))
            except ValueError:
                self.error(400, "The webhook request could not be decoded.")
            except OSError:
                # The caller may have timed out or closed the local connection.
                return

        def error(self, status: int, message: str):
            self.respond(status, "application/json", json.dumps({"error": message}).encode("utf-8"))

        def respond(self, status: int, media: str, payload: bytes):
            self.send_response(status)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return HTTPServer(("127.0.0.1", 0), Handler)


def main() -> int:
    token = os.environ.get("LEO_WHATSAPP_TOKEN", "")
    if len(token) != 64 or any(char not in "0123456789abcdef" for char in token):
        print("Start the webhook through the LEO WhatsApp bridge.", file=sys.stderr)
        return 1
    try:
        client = OllamaClient(DEFAULT_MODEL, keep_alive="15m")
        client.check_model()
    except OllamaError:
        print("Start Ollama and check that qwen2.5:1.5b is installed.", file=sys.stderr)
        return 1
    assistant = WhatsAppAssistant(client)
    try:
        with make_server(token, assistant) as server:
            Thread(target=watch_parent, args=(server,), daemon=True).start()
            print(json.dumps({"port": server.server_port}), flush=True)
            Thread(target=assistant.warm, daemon=True, name="LEO model warmup").start()
            server.serve_forever()
    finally:
        assistant.automation.close()
    return 0


def watch_parent(server: HTTPServer) -> None:
    """Quit when Node closes the pipe without holding Windows' stdin CRT lock."""
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
        peek.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        peek.restype = wintypes.BOOL
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
        # A blocking CRT read can deadlock native extension initialization.
        while peek(handle, None, 0, None, None, None):
            sleep(0.25)
    else:
        while sys.stdin.buffer.read(1):
            pass
    server.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
