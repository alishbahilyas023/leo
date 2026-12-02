"""Offline speech output using installed Windows desktop voices."""

import re
from threading import Event

from voice.microphone import VoiceError
from voice.windows_speech import run_speech


def speak(text: str, *, cancel: Event | None = None) -> None:
    """Read an assistant reply aloud using the default Windows voice."""
    needs_urdu_voice = bool(re.search(r"[\u0620-\u06ff]", text))
    choose_voice = (
        "$v = $s.GetInstalledVoices() | Where-Object { "
        "$_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'ur' } | Select-Object -First 1; "
        "if (-not $v) { 'no-urdu-voice'; return }; $s.SelectVoice($v.VoiceInfo.Name); "
        if needs_urdu_voice else ""
    )
    result = run_speech(
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try { $body = [Console]::In.ReadToEnd(); "
        + choose_voice
        + "$s.SetOutputToDefaultAudioDevice(); $s.Speak($body) } finally { $s.Dispose() }",
        text=text,
        timeout=120,
        cancel=cancel,
    )
    if result == "no-urdu-voice":
        raise VoiceError("The reply is available as text. Windows has no installed Urdu desktop voice.")
