"""Qt worker for one serial operation and its GUI confirmation requests."""

import logging
from dataclasses import dataclass, field
from threading import Event

from PySide6.QtCore import QThread, Signal

from integrations.http import IntegrationError
from llm.ollama_client import OllamaError
from memory.database import MemoryStoreError
from security.permissions import ToolError
from voice.microphone import VoiceError


@dataclass
class Decision:
    """Hand off a confirmation decision from the UI to the worker."""

    message: str
    ready: Event = field(default_factory=Event)
    approved: bool = False


class Worker(QThread):
    """Emit UI events and execute blocking work outside the event loop."""

    update = Signal(str, str)
    confirmation = Signal(object)
    failed = Signal(str, bool)

    def __init__(self, job, parent=None) -> None:
        super().__init__(parent)
        self.job = job
        self.stop = Event()
        self.release = Event()

    def run(self) -> None:
        try:
            self.job(self)
        except (IntegrationError, OllamaError, MemoryStoreError, ToolError, VoiceError) as exc:
            if not self.stop.is_set():
                self.failed.emit(str(exc), isinstance(exc, OllamaError))
        except Exception:
            logging.getLogger(__name__).error("Unexpected failure in a desktop operation.")
            if not self.stop.is_set():
                self.failed.emit("An unexpected error interrupted this operation.", False)

    def confirm(self, message: str) -> bool:
        """Wait for a typed UI decision while allowing the operation to be canceled."""
        if self.stop.is_set():
            return False
        decision = Decision(message)
        self.confirmation.emit(decision)
        while not decision.ready.wait(0.1):
            if self.stop.is_set():
                return False
        return decision.approved and not self.stop.is_set()
