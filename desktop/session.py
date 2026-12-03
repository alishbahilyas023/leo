"""Adapt the existing LEO services to a serial desktop session."""

from collections.abc import Callable
from pathlib import Path

from core.assistant import Assistant
from core.intent_router import route
from core.task_executor import execute
from core.tool_registry import build_registry
from integrations.github.client import handle_github
from integrations.gmail.commands import GmailCommands
from integrations.http import IntegrationError
from llm.ollama_client import OllamaClient
from memory.commands import handle_memory
from memory.database import MemoryStoreError
from memory.memory_manager import Memory
from security.permissions import ToolError
from voice.audio_manager import VoiceSettings
from voice.dual_stt import DualSTT
from voice.speech_to_text import Transcriber


class DesktopSession:
    """Own conversation, memory, and integration state for one window."""

    def __init__(self, client: OllamaClient) -> None:
        self.client = client
        self.assistant = Assistant(client)
        self.memory = Memory()
        self.gmail = GmailCommands(client)
        self.transcriber = Transcriber()
        self.dual_stt = DualSTT()
        self.roots: tuple[Path, ...] = ()

    def add_root(self, folder: str) -> str:
        """Approve one explicitly selected folder for this session's filename search."""
        try:
            path = Path(folder).resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ToolError("Could not open the selected search folder.") from exc
        if not path.is_dir() or path == Path(path.anchor):
            raise ToolError("Choose a folder below the drive root.")
        self.roots = tuple(dict.fromkeys((*self.roots, path)))
        return "\n".join(str(root) for root in self.roots)

    def transcribe(self, pcm: bytes, language: str, *, endpointed=False) -> str:
        """Transcribe using the same language mapping as the terminal."""
        return self.transcriber.transcribe_pcm(
            pcm, VoiceSettings(language=language).language_code, endpointed=endpointed
        )

    def respond(
        self, text: str, confirm: Callable[[str], bool], *, voice: bool = False, request=None,
    ) -> str:
        """Route only user input, keeping model results out of the tool path."""
        prefix, *arguments = text.split(maxsplit=1)
        command = prefix.casefold()
        if not voice:
            if command == "/memory":
                return handle_memory(text, self.memory, self.assistant, confirm)
            if command in {"/github", "/gmail"}:
                argument = arguments[0] if arguments else ""
                try:
                    if command == "/github":
                        return handle_github(argument)
                    return self.gmail.run(argument, confirm)
                except (KeyError, TypeError, ValueError) as exc:
                    raise IntegrationError("The integration returned an unexpected response.") from exc
            if command == "/reset" and not arguments:
                self.assistant.reset()
                return "Conversation context cleared."
        request = request or route(text)
        if request is None:
            return self.assistant.ask(text)
        warnings = []

        def record(action: str, outcome: str) -> None:
            if action != "help":
                try:
                    self.memory.record_task(action, outcome)
                except MemoryStoreError as exc:
                    warnings.append(f"Desktop task history was not saved. {exc}")

        result = execute(request, build_registry(self.roots), confirm, record=record)
        return "\n".join((result, *warnings))
