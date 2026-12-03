"""Select one English transcript from Parakeet or the complete Whisper buffer."""

import base64
import ctypes
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import uuid4

from voice.endpoint import AudioFrame, Utterance
from voice.microphone import VoiceError
from voice.stt_process import EngineError, EngineProcess


@dataclass(slots=True)
class Transcript:
    """One final answer and timing metadata safe to write to diagnostics."""

    text: str
    engine: str | None
    attempts: list[dict] = field(default_factory=list)


def nvidia_command() -> list[str] | None:
    """Construct an optional local GPU worker command from explicit settings."""
    model = os.environ.get("LEO_NEMO_MODEL")
    if not model:
        return None
    interpreter = os.environ.get("LEO_NEMO_PYTHON")
    distro = os.environ.get("LEO_NEMO_WSL_DISTRO")
    if distro:
        folder = os.environ.get("LEO_NEMO_WSL_PROJECT")
        if not folder or not interpreter:
            raise EngineError("wsl_configuration_incomplete")
        launch = ["wsl.exe", "--distribution", distro, "--cd", folder, "--exec", interpreter]
    else:
        launch = [interpreter or sys.executable]
    minimum = os.environ.get("LEO_NEMO_MIN_FREE_MIB", "2048")
    if not minimum.isascii() or not minimum.isdigit() or len(minimum) > 6:
        raise EngineError("invalid_vram_setting")
    return [*launch, "-u", "-m", "voice.stt_worker", "parakeet",
            "--checkpoint", model, "--minimum-mib", minimum]


def cuda_driver_available() -> bool | None:
    """Probe the Windows CUDA driver without importing a GPU ML stack."""
    if sys.platform != "win32":
        return None
    try:
        library = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvcuda.dll"
        cuda = ctypes.WinDLL(str(library))
        count = ctypes.c_int()
        return cuda.cuInit(0) == 0 and cuda.cuDeviceGetCount(ctypes.byref(count)) == 0 and count.value > 0
    except (OSError, AttributeError):
        return False


class DualSTT:
    """Own persistent engines; a failed GPU worker is retired for this session."""

    def __init__(self, engine_factory=EngineProcess) -> None:
        self.factory = engine_factory
        self.whisper = None
        self.nvidia = None
        self.gpu_checked = False
        self.gpu_reason = "parakeet_not_configured"

    def prepare(self) -> None:
        """Launch both model loaders while the GUI is waiting for speech."""
        if self.whisper is None or self.whisper.closed:
            self.whisper = None
            try:
                self.whisper = self.factory([sys.executable, "-u", "-m", "voice.stt_worker", "whisper"])
            except EngineError:
                pass  # Retry on fallback and surface an actionable failure then.
        if not self.gpu_checked:
            self.gpu_checked = True
            if cuda_driver_available() is False:
                self.gpu_reason = "cuda_unavailable"
                return
            try:
                command = nvidia_command()
                if command is not None:
                    self.gpu_reason = "parakeet_loading"
                    self.nvidia = self.factory(command)
            except EngineError as exc:
                self.gpu_reason = str(exc)

    def turn(self, stop, partial=lambda _: None):
        """Create a fresh turn without touching the microphone."""
        return Turn(self, stop, partial)

    def close(self) -> None:
        """Release the local models at app shutdown."""
        for engine in (self.nvidia, self.whisper):
            if engine is not None:
                engine.close()


class Turn:
    """Stream capture frames to NVIDIA and settle at most one final transcript."""

    def __init__(self, engines: DualSTT, stop: Event, partial) -> None:
        self.engines, self.stop, self.partial = engines, stop, partial
        self.turn_id = uuid4().hex
        self.primary = None
        self.reason = engines.gpu_reason
        self.pending: list[AudioFrame] = []
        self.started_at = None
        self.settled = False

    def feed(self, frames: tuple[AudioFrame, ...]) -> None:
        """Enqueue pre-roll and live frames; a failed engine never stops capture."""
        if not frames or self.stop.is_set() or self.settled:
            return
        if self.started_at is None:
            self.started_at = monotonic()
            candidate = self.engines.nvidia
            if candidate is not None and candidate.ready and not candidate.failure:
                self.primary = candidate
                try:
                    self.primary.send(action="begin", turn=self.turn_id)
                except EngineError as exc:
                    self._retire_primary(str(exc))
            elif candidate is not None:
                self.reason = candidate.failure or "parakeet_loading"
        if self.primary is None:
            return
        self.pending.extend(frames)
        try:
            if len(self.pending) >= 4:
                self._flush()
            for reply in self.primary.pending():
                if reply.get("turn") == self.turn_id:
                    self._observe(reply)
        except EngineError as exc:
            self._retire_primary(str(exc))

    def _flush(self):
        if self.pending:
            pcm = b"".join(frame.pcm for frame in self.pending)
            self.primary.send(
                action="audio", turn=self.turn_id, timestamp=self.pending[0].timestamp,
                pcm=base64.b64encode(pcm).decode("ascii"),
            )
            self.pending.clear()

    def _observe(self, reply):
        if reply["kind"] == "partial" and not self.stop.is_set():
            self.partial(reply["text"])
        elif reply["kind"] == "error":
            raise EngineError(reply["reason"])

    def _retire_primary(self, reason):
        self.reason = reason
        self.engines.gpu_reason = reason
        self.primary.close()
        self.engines.nvidia = None
        self.primary = None
        self.pending.clear()

    def abort(self):
        """Discard an unfinished GPU turn when capture fails or is interrupted."""
        if not self.settled:
            self._cancel_primary()
        self.settled = True

    def _cancel_primary(self):
        if self.primary is not None:
            try:
                self.primary.send(action="abort", turn=self.turn_id)
            except EngineError as exc:
                self._retire_primary(str(exc))

    def select(
        self, utterance: Utterance, *, nvidia_timeout: float = 2.5,
        whisper_timeout: float = 12.0, on_attempt=lambda _: None,
    ) -> Transcript:
        """Finalize NVIDIA by deadline or submit the exact full PCM to Whisper."""
        if self.settled:
            raise RuntimeError("This voice turn has already selected a transcript.")
        if nvidia_timeout <= 0 or whisper_timeout <= 0:
            raise ValueError("STT deadlines must be positive.")
        self.settled = True
        attempts = []

        def note(engine, reason, started, resources=None):
            result = {"engine": engine, "outcome": reason}
            for key in ("rss_mib", "process_peak_rss_mib", "gpu_peak_reserved_mib", "device_vram_mib",
                        "free_vram_before_load_mib", "inference_ms", "model_load_ms"):
                value = (resources or {}).get(key)
                if type(value) in (int, float):
                    result[key] = value
            if started is not None:
                ended = monotonic()
                result["elapsed_ms"] = round((ended - started) * 1000, 1)
                result["post_endpoint_ms"] = round(max(0, ended - utterance.ended_at) * 1000, 1)
            attempts.append(result)
            on_attempt(result)

        if self.stop.is_set():
            self._cancel_primary()
            return Transcript("", None, attempts)
        if self.primary is not None:
            try:
                self._flush()
                self.primary.send(action="finish", turn=self.turn_id)
                deadline = utterance.ended_at + nvidia_timeout
                while True:
                    reply = self.primary.receive(deadline, self.stop)
                    if reply.get("turn") != self.turn_id:
                        continue
                    self._observe(reply)
                    if reply["kind"] == "final":
                        text = reply["text"].strip()
                        note("parakeet", "accepted" if text else "empty", self.started_at, reply.get("resources"))
                        if self.stop.is_set():
                            return Transcript("", None, attempts)
                        if text:
                            return Transcript(text, "parakeet", attempts)
                        break
            except EngineError as exc:
                note("parakeet", str(exc), self.started_at)
                if self.stop.is_set():
                    self._cancel_primary()
                else:
                    self._retire_primary(str(exc))
        else:
            note("parakeet", self.reason, None)

        if self.stop.is_set():
            return Transcript("", None, attempts)
        start = monotonic()
        self.engines.prepare()
        whisper = self.engines.whisper
        if whisper is None:
            note("whisper", "worker_start_failed", start)
            raise VoiceError("Could not start Whisper. Check the installed voice dependencies.")
        try:
            deadline = start + whisper_timeout
            whisper.wait_ready(deadline, self.stop)
            whisper.send(action="transcribe", turn=self.turn_id,
                         pcm=base64.b64encode(utterance.pcm).decode("ascii"))
            while True:
                reply = whisper.receive(deadline, self.stop)
                if reply.get("turn") != self.turn_id:
                    continue
                self._observe(reply)
                if reply["kind"] == "final":
                    text = reply["text"].strip()
                    note("whisper", "accepted" if text else "empty", start, reply.get("resources"))
                    if self.stop.is_set():
                        return Transcript("", None, attempts)
                    return Transcript(text, "whisper" if text else None, attempts)
        except EngineError as exc:
            whisper.close()
            note("whisper", str(exc), start)
            if self.stop.is_set():
                return Transcript("", None, attempts)
            if str(exc) == "timeout":
                raise VoiceError("Whisper timed out. In Settings, increase the Whisper timeout or try a shorter request.") from exc
            raise VoiceError("Whisper failed. Check the tiny.en model and voice dependencies.") from exc
