"""Capture short PCM recordings through the Windows default input device."""

from contextlib import suppress
from threading import Event

SAMPLE_RATE = 16_000
MAX_SECONDS = 15


class VoiceError(Exception):
    """An audio or speech error that can be shown in the terminal."""


class Microphone:
    """Open the microphone only while the recording control is held."""

    def __init__(self) -> None:
        self._stream = None
        self._pcm = bytearray()
        self._overflow = False

    def status(self) -> str:
        """Return the default input device name after checking its audio format."""
        try:
            import sounddevice as sd

            sd.check_input_settings(channels=1, dtype="int16", samplerate=SAMPLE_RATE)
            return sd.query_devices(kind="input")["name"]
        except Exception as exc:
            raise VoiceError(
                f"Microphone unavailable. Check voice setup and Windows microphone access. {exc}"
            ) from exc

    def start(self) -> None:
        """Begin recording mono 16-bit PCM."""
        if self._stream is not None:
            raise VoiceError("The microphone is already recording.")
        self._pcm.clear()
        self._overflow = False
        try:
            import sounddevice as sd

            self._stream = sd.RawInputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="int16", callback=self._capture
            )
            self._stream.start()
        except Exception as exc:
            with suppress(VoiceError):
                self.stop()
            raise VoiceError(f"Could not start the microphone. {exc}") from exc

    def _capture(self, data, frames, time_info, status) -> None:
        if status and status.input_overflow:
            self._overflow = True
        remaining = SAMPLE_RATE * MAX_SECONDS * 2 - len(self._pcm)
        if remaining > 0:
            self._pcm.extend(bytes(data)[:remaining])

    def stop(self) -> bytes:
        """Release the device and return the buffered PCM."""
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.close()
            except Exception as exc:
                raise VoiceError(f"Could not close the microphone. {exc}") from exc
        pcm = bytes(self._pcm)
        self._pcm.clear()
        if self._overflow:
            self._overflow = False
            raise VoiceError("Audio was dropped during recording. Close busy applications and try again.")
        return pcm

    def record_until(
        self, release: Event, *, timeout: float = MAX_SECONDS
    ) -> bytes:
        """Capture on a worker until released or the recording limit is reached."""
        if release.is_set():
            return b""
        self.start()
        try:
            release.wait(timeout)
        finally:
            pcm = self.stop()
        return pcm
