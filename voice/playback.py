"""Persistent pyttsx3/SAPI speech queue, owned by one COM thread."""

from dataclasses import dataclass, field
from queue import Queue
from threading import Event, Thread
from time import monotonic
from collections.abc import Callable

from voice.microphone import VoiceError


@dataclass
class Utterance:
    text: str
    cancel: Event
    interrupted: Event
    started: Callable[[], None]
    done: Event = field(default_factory=Event)
    error: str = ""


class Playback:
    """Reuse the Windows default SAPI voice and serialize sentence playback."""

    def __init__(self):
        self.queue = Queue()
        self.thread = None

    def submit(self, text, cancel, interrupted, started):
        if self.thread is None:
            self.thread = Thread(target=self._run, daemon=True, name="LEO speech")
            self.thread.start()
        item = Utterance(text, cancel, interrupted, started)
        self.queue.put(item)
        return item

    def close(self):
        if self.thread is not None:
            self.queue.put(None)

    def warm(self):
        """Initialize the engine asynchronously without speaking."""
        if self.thread is None:
            self.submit("", Event(), Event(), lambda: None)

    def _run(self):
        engine = None
        com = None
        try:
            while (job := self.queue.get()) is not None:
                try:
                    if job.cancel.is_set() or job.interrupted.is_set():
                        continue
                    if engine is None:
                        import pythoncom
                        import pyttsx3

                        if com is None:
                            pythoncom.CoInitialize()
                            com = pythoncom
                        engine = pyttsx3.init("sapi5")
                    if job.text:
                        self._speak(engine, job)
                except Exception:
                    job.error = "Windows speech playback failed. Check pyttsx3 and the default audio device."
                finally:
                    job.done.set()
        finally:
            engine = None
            if com is not None:
                com.CoUninitialize()

    @staticmethod
    def _speak(engine, job):
        reported = False

        def first_word(**_):
            nonlocal reported
            if not reported:
                reported = True
                job.started()

        started = engine.connect("started-word", first_word)
        failed = []
        error = engine.connect("error", lambda **_: failed.append(True))
        engine.startLoop(False)
        try:
            engine.iterate()
            # SAPI can interpret leading XML markup. Treat generated text only as speech.
            engine.say(job.text.replace("<", " ").replace(">", " "))
            deadline = monotonic() + 120
            while engine.isBusy():
                if job.cancel.wait(0.015) or job.interrupted.is_set():
                    engine.stop()
                    break
                if monotonic() >= deadline:
                    engine.stop()
                    raise VoiceError("Windows speech playback timed out.")
                engine.iterate()
            if failed:
                raise VoiceError("Windows speech playback failed.")
        finally:
            engine.endLoop()
            engine.disconnect(started)
            engine.disconnect(error)
