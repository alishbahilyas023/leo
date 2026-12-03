"""Live Silero endpointing for the post-wake microphone stream."""

from collections import deque
from math import ceil
from queue import Empty, Full, Queue
from time import monotonic

from voice.microphone import SAMPLE_RATE, VoiceError

FRAME = 512
FRAME_MS = FRAME * 1000 // SAMPLE_RATE


class Endpoint:
    """Retain audio pre-roll, detect speech, and stop after sustained silence."""

    def __init__(self, silence_ms: int = 500, on_speech=lambda: None) -> None:
        if not 200 <= silence_ms <= 2000:
            raise VoiceError("End-of-speech silence must be 200–2000 ms.")
        self.pre_roll = deque(maxlen=ceil(320 / FRAME_MS))
        self.silence_limit = ceil(silence_ms / FRAME_MS)
        self.on_speech = on_speech
        self.audio = bytearray()
        self.speech_frames = self.silence = 0

    def feed(self, frame: bytes, probability: float) -> bool:
        """Return true when the speech utterance has ended."""
        if not self.audio:
            self.pre_roll.append(frame)
            self.speech_frames = self.speech_frames + 1 if probability >= 0.5 else 0
            if self.speech_frames >= 2:
                self.audio.extend(b"".join(self.pre_roll))
                self.on_speech()
            return False
        self.audio.extend(frame)
        if probability >= 0.35:
            self.silence = 0
        else:
            self.silence += 1
        return self.silence >= self.silence_limit


class SileroStream:
    """Reuse faster-whisper's local ONNX session with per-capture recurrent state."""

    def __init__(self) -> None:
        try:
            import numpy as np
            from faster_whisper.vad import get_vad_model

            self.np = np
            self.session = get_vad_model().session
            self.h = np.zeros((1, 1, 128), dtype=np.float32)
            self.c = np.zeros_like(self.h)
            self.context = np.zeros(64, dtype=np.float32)
        except (ImportError, OSError, RuntimeError) as exc:
            raise VoiceError("Could not load local Silero VAD. Check the voice dependencies.") from exc

    def score(self, pcm: bytes) -> float:
        """Score one 32 ms frame and retain its recurrent state."""
        audio = self.np.frombuffer(pcm, dtype="<i2").astype(self.np.float32) / 32768
        block = self.np.concatenate((self.context, audio))[None, :]
        result, self.h, self.c = self.session.run(None, {"input": block, "h": self.h, "c": self.c})
        self.context = audio[-64:]
        return float(result.reshape(-1)[0])


def record_speech(cancel, silence_ms, mark, *, detector=None, on_listening=lambda: None) -> bytes:
    """Capture immediately after wake, stopping on silence or a safety deadline."""
    import sounddevice as sd

    detector = detector or SileroStream()
    endpoint = Endpoint(silence_ms, lambda: mark("first_speech_detected"))
    frames = Queue(maxsize=64)
    overflow = False

    def capture(indata, count, time_info, status):
        nonlocal overflow
        try:
            frames.put_nowait(bytes(indata))
        except Full:
            overflow = True
        if status and status.input_overflow:
            overflow = True

    try:
        with sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                               blocksize=FRAME, callback=capture):
            mark("listening_started")
            on_listening()
            start = monotonic()
            while not cancel.is_set() and monotonic() - start < (15 if endpoint.audio else 5):
                if overflow:
                    raise VoiceError("Audio was dropped. Close busy applications and try again.")
                try:
                    frame = frames.get(timeout=0.05)
                except Empty:
                    continue
                if endpoint.feed(frame, detector.score(frame)):
                    break
    except sd.PortAudioError as exc:
        raise VoiceError(f"Could not record from the Windows microphone. {exc}") from exc
    finally:
        mark("recording_stopped")
    return b"" if cancel.is_set() else bytes(endpoint.audio)
