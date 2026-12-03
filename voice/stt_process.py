"""Run a persistent, local STT worker over private subprocess pipes."""

import json
import os
import subprocess
from contextlib import suppress
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Thread
from time import monotonic

PROJECT = Path(__file__).resolve().parents[1]


class EngineError(Exception):
    """An STT engine failed or exceeded its deadline."""


class EngineProcess:
    """Keep inference out of the capture thread and stop hung inference on timeout."""

    def __init__(self, command: list[str]) -> None:
        self.outbox = Queue(maxsize=128)
        self.inbox = Queue(maxsize=256)
        self.online = Event()
        self.ready = False
        self.load_ms = None
        self.failure = None
        self.closed = False
        environment = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
        try:
            self.process = subprocess.Popen(
                command, cwd=PROJECT, env=environment, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            raise EngineError("worker_start_failed") from exc
        Thread(target=self._read, daemon=True, name="LEO STT reader").start()
        Thread(target=self._write, daemon=True, name="LEO STT writer").start()
        Thread(target=self._watch_startup, daemon=True, name="LEO STT startup deadline").start()

    def send(self, **message) -> None:
        """Queue one input without blocking audio capture."""
        if self.closed or self.failure:
            raise EngineError(self.failure or "worker_closed")
        try:
            self.outbox.put_nowait(message)
        except Full as exc:
            raise EngineError("worker_backlog") from exc

    def pending(self):
        """Yield any response already available."""
        while not self.closed:
            try:
                yield self.inbox.get_nowait()
            except Empty:
                return

    def wait_ready(self, deadline: float, stop: Event) -> None:
        """Wait for the model to be loaded, allowing initial cold startup to fail."""
        while not self.online.is_set():
            self._remaining(deadline, stop)
            self.online.wait(0.05)
        if not self.ready or self.failure:
            raise EngineError(self.failure or "worker_not_ready")

    def receive(self, deadline: float, stop: Event) -> dict:
        """Poll for one response under a monotonic deadline."""
        while True:
            remaining = self._remaining(deadline, stop)
            if self.failure and self.inbox.empty():
                raise EngineError(self.failure)
            try:
                message = self.inbox.get(timeout=min(0.05, remaining))
            except Empty:
                continue
            self._remaining(deadline, stop)
            return message

    @staticmethod
    def _remaining(deadline: float, stop: Event) -> float:
        if stop.is_set():
            raise EngineError("canceled")
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise EngineError("timeout")
        return remaining

    def close(self) -> None:
        """Retire a stalled or idle worker without blocking the UI."""
        if self.closed:
            return
        self.closed = True
        self.online.set()
        with suppress(OSError):
            self.process.kill()

    def _watch_startup(self) -> None:
        if not self.online.wait(90):
            self.failure = "worker_startup_timeout"
            self.close()

    def _read(self) -> None:
        try:
            with self.process.stdout as stream:
                for line in stream:
                    message = json.loads(line)
                    if message["kind"] == "ready":
                        self.load_ms = message.get("load_ms")
                        self.ready = True
                        self.online.set()
                    elif message["kind"] == "startup_error":
                        self.failure = message["reason"]
                        return
                    else:
                        if message["kind"] == "final":
                            message.setdefault("resources", {})["model_load_ms"] = self.load_ms
                        self.inbox.put_nowait(message)
        except (OSError, ValueError, KeyError, TypeError, Full):
            self.failure = "worker_protocol_error"
        finally:
            self.failure = self.failure or "worker_exited"
            self.online.set()
            self.close()
            with suppress(OSError, subprocess.TimeoutExpired):
                self.process.wait(timeout=2)

    def _write(self) -> None:
        try:
            with self.process.stdin as stream:
                while not self.closed:
                    try:
                        message = self.outbox.get(timeout=0.1)
                    except Empty:
                        continue
                    stream.write(json.dumps(message) + "\n")
                    stream.flush()
        except OSError:
            self.failure = self.failure or "worker_pipe_error"
            self.online.set()
