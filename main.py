"""Run the LEO terminal application."""

import argparse
import sys
from pathlib import Path
from threading import Event

from config import DEFAULT_MODEL
from core.application_control import ApplicationControl
from core.assistant import Assistant
from integrations.github.client import handle_github
from integrations.gmail.commands import GmailCommands
from integrations.http import IntegrationError
from llm.ollama_client import OllamaClient, OllamaError
from memory.commands import handle_memory
from memory.database import MemoryStoreError
from memory.memory_manager import Memory
from security.permissions import ToolError
from voice.audio_manager import VoiceSettings, capture, wake_and_capture
from voice.microphone import Microphone, VoiceError
from voice.speech_to_text import Transcriber
from voice.text_to_speech import speak


def main(argv: list[str] | None = None) -> int:
    """Check local Ollama and handle typed conversation until the user exits."""
    parser = argparse.ArgumentParser(description="Talk to LEO using local Ollama.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="installed local model tag")
    parser.add_argument("--check", action="store_true", help="check Ollama and model availability")
    parser.add_argument("--check-mic", action="store_true", help="check the default microphone")
    parser.add_argument(
        "--search-root", type=Path, action="append", default=[],
        help="approve a directory for filename search (repeatable)",
    )
    args = parser.parse_args(argv)
    if args.check_mic:
        try:
            print(f"LEO> Microphone ready: {Microphone().status()}")
        except VoiceError as exc:
            print(f"LEO> {exc}", file=sys.stderr)
            return 1
        return 0
    try:
        client = OllamaClient(args.model)
        client.check_model()
    except OllamaError as exc:
        print(f"LEO> {exc}", file=sys.stderr)
        return 1

    if args.check:
        print(f"LEO> Ollama is reachable and {client.model} is installed.")
        return 0

    try:
        roots = tuple(dict.fromkeys(path.resolve(strict=True) for path in args.search_root))
    except (OSError, RuntimeError) as exc:
        print(f"LEO> Could not resolve a search folder. {exc}", file=sys.stderr)
        return 1
    if any(not path.is_dir() or path == Path(path.anchor) for path in roots):
        print("LEO> Select a specific search folder below the drive root.", file=sys.stderr)
        return 1
    automation = ApplicationControl(client)
    assistant = Assistant(client)
    memory = Memory()
    mail = GmailCommands(client)

    def record_task(action: str, outcome: str) -> None:
        if action == "help":
            return
        try:
            memory.record_task(action, outcome)
        except MemoryStoreError as exc:
            print(f"LEO> Desktop task history was not saved. {exc}", file=sys.stderr)

    voice_settings = VoiceSettings()
    transcriber = Transcriber()
    print(f"LEO | {client.model} | /github, /gmail, /memory, /desktop, /voice, /wake, /reset, /exit")
    try:
        while True:
            question = input("You> ").strip()
            command = question.casefold()
            if command == "/exit":
                break
            if command == "/reset":
                assistant.reset()
                print("LEO> Conversation cleared.")
            elif question:
                cancel = Event()
                try:
                    voice_turn = command in ("/voice", "/wake")
                    prefix, *command_arguments = question.split(maxsplit=1)
                    prefix = prefix.casefold()
                    if prefix == "/memory":
                        print(f"LEO> {handle_memory(question, memory, assistant, confirm_action)}")
                        continue
                    if prefix in ("/github", "/gmail"):
                        argument = command_arguments[0] if command_arguments else ""
                        try:
                            result = handle_github(argument) if prefix == "/github" else mail.run(argument, confirm_action)
                        except (KeyError, TypeError, ValueError) as exc:
                            raise IntegrationError("The integration returned an unexpected response.") from exc
                        print(f"LEO> {result}")
                        continue
                    if voice_turn:
                        pcm = (capture if command == "/voice" else wake_and_capture)(voice_settings)
                        if not pcm:
                            continue
                        try:
                            question = transcriber.transcribe_pcm(pcm, voice_settings.language_code)
                        finally:
                            del pcm
                        if not question:
                            print("LEO> No speech detected.")
                            continue
                        print(f"You (voice)> {question}")
                    registry = automation.actions(roots, cancel)
                    plan = automation.plan(question, registry)
                    answer = (
                        automation.run(plan, registry, confirm_action, cancel, record=record_task)
                        if plan is not None else assistant.ask(question)
                    )
                    print(f"LEO> {answer}", flush=True)
                    if voice_turn and voice_settings.speak_replies:
                        speak(answer)
                except (OllamaError, VoiceError, ToolError, MemoryStoreError, IntegrationError) as exc:
                    print(f"LEO> {exc}", file=sys.stderr)
                except KeyboardInterrupt:
                    cancel.set()
                    print("\nLEO> Interrupted.")
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        automation.chrome.close()
    return 0


def confirm_action(message: str) -> bool:
    """Require a typed yes for an action that needs confirmation."""
    try:
        return input(f"{message} [yes/no] ").strip().casefold() == "yes"
    except (EOFError, KeyboardInterrupt):
        return False


if __name__ == "__main__":
    raise SystemExit(main())
