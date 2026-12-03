"""Measure voice stages without storing audio, transcripts, or replies."""

import json
import logging
from datetime import datetime, timezone
from enum import Enum, auto
from threading import Lock
from time import perf_counter

from security.permissions import ToolError, is_link_or_reparse, output_directory


class State(Enum):
    IDLE = auto()
    WAKE_DETECTED = auto()
    LISTENING = auto()
    TRANSCRIBING = auto()
    THINKING = auto()
    SPEAKING = auto()


_NEXT = {
    State.IDLE: {State.WAKE_DETECTED, State.LISTENING},
    State.WAKE_DETECTED: {State.LISTENING},
    State.LISTENING: {State.TRANSCRIBING},
    State.TRANSCRIBING: {State.THINKING},
    State.THINKING: {State.SPEAKING},
    State.SPEAKING: set(),
}


class VoiceTiming:
    """Record the first occurrence and elapsed time for each voice event."""

    def __init__(self):
        self.start = perf_counter()
        self.events = {}
        self.transcript_engine = None
        self.stt_attempts = []
        self.lock = Lock()
        self.state = State.IDLE

    def advance(self, state):
        """Advance the active turn, allowing any stage to exit back to idle."""
        with self.lock:
            if state is not self.state and state is not State.IDLE and state not in _NEXT[self.state]:
                raise RuntimeError(f"Invalid voice transition: {self.state.name} -> {state.name}")
            self.state = state

    def mark(self, name):
        with self.lock:
            self.events.setdefault(name, (datetime.now(timezone.utc).isoformat(), perf_counter()))

    def report(self, outcome):
        with self.lock:
            ordered = sorted(self.events.items(), key=lambda event: event[1][1])
        previous = self.start
        events = {}
        for name, (utc, clock) in ordered:
            events[name] = {"utc": utc, "elapsed_ms": round((clock - self.start) * 1000, 1),
                            "since_previous_ms": round((clock - previous) * 1000, 1)}
            previous = clock
        return {"outcome": outcome, "events": events, "transcript_engine": self.transcript_engine,
                "stt_attempts": list(self.stt_attempts)}

    def log(self, outcome):
        try:
            path = output_directory("data", "logs") / "voice-latency.jsonl"
            try:
                if is_link_or_reparse(path.lstat()):
                    raise ToolError("Voice timing log is redirected.")
            except FileNotFoundError:
                pass
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(self.report(outcome)) + "\n")
        except (OSError, ToolError):
            logging.getLogger(__name__).warning("Could not write the voice timing log.")
