"""Offline, multilingual speech recognition with faster-whisper."""

from pathlib import Path
from typing import TYPE_CHECKING

from voice.microphone import SAMPLE_RATE, VoiceError

if TYPE_CHECKING:
    from numpy import ndarray

MODEL_DIR = Path(__file__).resolve().parents[1] / ".voice-models" / "whisper-base"
MODEL_FILES = ("model.bin", "tokenizer.json", "config.json", "vocabulary.txt")


def has_local_model() -> bool:
    """Report whether all required local model files are present."""
    return all((MODEL_DIR / name).is_file() for name in MODEL_FILES)


class Transcriber:
    """Load the local multilingual base model on the CPU when first needed."""

    def __init__(self) -> None:
        self._model = None

    def transcribe(self, audio: "str | ndarray", language: str | None) -> str:
        """Transcribe a decoded waveform or an audio file path."""
        if not has_local_model():
            raise VoiceError("Speech model missing. Run python -m voice.setup_model first.")
        try:
            from faster_whisper import WhisperModel

            if self._model is None:
                self._model = WhisperModel(
                    str(MODEL_DIR), device="cpu", compute_type="int8", cpu_threads=2
                )
            segments, _ = self._model.transcribe(
                audio, language=language, beam_size=3, vad_filter=True,
                condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as exc:
            raise VoiceError(f"Could not transcribe the recording. {exc}") from exc

    def transcribe_pcm(self, pcm: bytes, language: str | None) -> str:
        """Convert microphone samples to the normalized waveform Whisper expects."""
        if len(pcm) < SAMPLE_RATE // 2:
            raise VoiceError("Hold the talk button while speaking.")
        try:
            import numpy as np
        except ImportError as exc:
            raise VoiceError("Install the packages in requirements-voice.txt first.") from exc

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        return self.transcribe(audio, language)
