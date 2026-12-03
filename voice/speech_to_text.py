"""Offline, multilingual speech recognition with faster-whisper."""

from pathlib import Path
from typing import TYPE_CHECKING

from voice.microphone import SAMPLE_RATE, VoiceError

if TYPE_CHECKING:
    from numpy import ndarray

MODEL_DIR = Path(__file__).resolve().parents[1] / ".voice-models" / "whisper-tiny.en"
BASE_DIR = MODEL_DIR.with_name("whisper-base")
MODEL_FILES = ("model.bin", "tokenizer.json", "config.json", "vocabulary.txt")


def has_local_model(directory=MODEL_DIR) -> bool:
    """Report whether all required local model files are present."""
    return all((directory / name).is_file() for name in MODEL_FILES)


class Transcriber:
    """Load the local multilingual base model on the CPU when first needed."""

    def __init__(self) -> None:
        self._models = {}

    def transcribe(self, audio: "str | ndarray", language: str | None, *, endpointed=False) -> str:
        """Transcribe a decoded waveform or an audio file path."""
        directory = MODEL_DIR if language == "en" else BASE_DIR
        if not has_local_model(directory):
            extra = "" if language == "en" else " --multilingual"
            raise VoiceError(f"Speech model missing. Run python -m voice.setup_model{extra} first.")
        try:
            from faster_whisper import WhisperModel

            if directory not in self._models:
                self._models[directory] = WhisperModel(
                    str(directory), device="cpu", compute_type="int8", cpu_threads=2
                )
            segments, _ = self._models[directory].transcribe(
                audio, language=language, beam_size=1, vad_filter=not endpointed,
                temperature=0.0,
                condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as exc:
            raise VoiceError(f"Could not transcribe the recording. {exc}") from exc

    def transcribe_pcm(self, pcm: bytes, language: str | None, *, endpointed=False) -> str:
        """Convert microphone samples to the normalized waveform Whisper expects."""
        if len(pcm) < SAMPLE_RATE // 2:
            raise VoiceError("Hold the talk button while speaking.")
        try:
            import numpy as np
        except ImportError as exc:
            raise VoiceError("Install the packages in requirements-voice.txt first.") from exc

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        return self.transcribe(audio, language, endpointed=endpointed)
