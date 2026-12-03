"""Interactive push-to-talk and wake-phrase settings."""

from dataclasses import dataclass

from voice.microphone import MAX_SECONDS, Microphone, VoiceError
from voice.wake_word import listen_for_wake_word


@dataclass
class VoiceSettings:
    """Settings retained for the current terminal session."""

    language: str = "English"
    speak_replies: bool = True

    @property
    def language_code(self) -> str | None:
        """Return the faster-whisper language code."""
        return {"Auto": None, "English": "en", "Urdu": "ur"}[self.language]


def capture(settings: VoiceSettings) -> bytes:
    """Open the voice window and return audio recorded with the talk button."""
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError as exc:
        raise VoiceError("Python's Tk support is required for the voice window.") from exc

    mic = Microphone()
    device_name = mic.status()
    try:
        window = tk.Tk()
    except tk.TclError as exc:
        raise VoiceError(f"Could not open the voice window. {exc}") from exc
    window.title("LEO Voice")
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=16)
    frame.grid(sticky="nsew")
    ttk.Label(frame, text=device_name, wraplength=340).pack(anchor="w")
    language = tk.StringVar(value=settings.language)
    output = tk.BooleanVar(value=settings.speak_replies)
    ttk.Label(frame, text="Transcription language").pack(anchor="w", pady=(12, 0))
    ttk.Combobox(
        frame, textvariable=language, values=("Auto", "English", "Urdu"), state="readonly"
    ).pack(fill="x")
    ttk.Checkbutton(frame, text="Speak replies", variable=output).pack(anchor="w", pady=8)
    status = tk.StringVar(value="Microphone ready")
    ttk.Label(frame, textvariable=status, wraplength=340).pack(anchor="w")
    talk = ttk.Button(frame, text="Hold to talk")
    talk.pack(fill="x", pady=6)
    recording = False
    timer = None
    pcm = b""
    failure = None

    def finish(discard: bool = False) -> None:
        nonlocal pcm, recording, failure
        if timer is not None:
            window.after_cancel(timer)
        try:
            if recording:
                samples = mic.stop()
                if not discard:
                    pcm = samples
        except VoiceError as exc:
            failure = exc
        finally:
            recording = False
            settings.language = language.get()
            settings.speak_replies = output.get()
            window.destroy()

    def start(_event) -> str:
        nonlocal recording, timer
        if not recording:
            try:
                mic.start()
            except VoiceError as exc:
                status.set(str(exc))
            else:
                recording = True
                status.set("Recording… release to send")
                timer = window.after(MAX_SECONDS * 1000, finish)
        return "break"

    def release(_event) -> str:
        if recording:
            finish()
        return "break"

    talk.bind("<ButtonPress-1>", start)
    talk.bind("<ButtonRelease-1>", release)
    talk.bind("<KeyPress-space>", start)
    talk.bind("<KeyRelease-space>", release)
    talk.focus_set()
    ttk.Button(frame, text="Cancel", command=lambda: finish(discard=True)).pack(fill="x")
    window.protocol("WM_DELETE_WINDOW", lambda: finish(discard=True))
    window.bind("<Escape>", lambda _event: finish(discard=True))
    try:
        window.mainloop()
    finally:
        if recording:
            mic.stop()
    if failure is not None:
        raise failure
    return pcm


def wake_and_capture(settings: VoiceSettings) -> bytes:
    """Arm the wake phrase explicitly before opening the talk window."""
    print('Listening for "Hey LEO". Press Ctrl+C to cancel.', flush=True)
    if not listen_for_wake_word():
        print("LEO> Wake phrase not detected.")
        return b""
    print("LEO> Wake phrase detected.")
    return capture(settings)
