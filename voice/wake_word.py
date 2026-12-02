"""Explicit, bounded wake-phrase recognition using Windows desktop speech."""

from pathlib import Path
from threading import Event

from voice.microphone import VoiceError
from voice.windows_speech import run_speech


def listen_for_wake_word(audio_file: Path | None = None, *, cancel: Event | None = None) -> bool:
    """Detect 'Hey LEO' from the default microphone or a test WAV file."""
    continuous = cancel is not None and audio_file is None
    recognize = (
        "$r = $e.Recognize([TimeSpan]::FromSeconds(10)); "
        "if ($r -and $r.Confidence -ge 0.75) { 'detected'; break } "
    )
    loop = ("while ($true) { " if continuous else "do { ") + recognize
    loop += "Start-Sleep -Milliseconds 75; } " if continuous else "} while ($false); "
    detected = run_speech(
        "$culture = [Globalization.CultureInfo]::GetCultureInfo('en-US'); "
        "$e = New-Object System.Speech.Recognition.SpeechRecognitionEngine($culture); "
        "try { "
        "$b = New-Object System.Speech.Recognition.GrammarBuilder; "
        "$b.Culture = $culture; $b.Append('Hey Leo'); "
        "$e.LoadGrammar((New-Object System.Speech.Recognition.Grammar($b))); "
        "$file = [Console]::In.ReadToEnd(); "
        "if ($file) { $e.SetInputToWaveFile($file) } "
        "else { $e.SetInputToDefaultAudioDevice() } "
        "$e.BabbleTimeout = [TimeSpan]::FromSeconds(10); "
        + loop +
        "} finally { $e.Dispose() }",
        text=str(audio_file) if audio_file is not None else "",
        timeout=None if continuous else 25,
        cancel=cancel,
    ) == "detected"
    if continuous and not detected and not cancel.is_set():
        raise VoiceError("Windows wake listening ended unexpectedly. Restart Hey LEO to try again.")
    return detected
