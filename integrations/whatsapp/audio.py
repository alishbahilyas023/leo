"""Decode WhatsApp Opus notes and synthesize offline Windows Opus replies."""

import base64
from io import BytesIO

from voice.microphone import SAMPLE_RATE, VoiceError
from voice.windows_speech import run_speech

MAX_VOICE_SECONDS = 30
MAX_VOICE_BYTES = 2 * 1024 * 1024


def decode_note(audio: bytes) -> bytes:
    """Decode a bounded Ogg/Opus note into Whisper's mono 16 kHz PCM."""
    if not audio.startswith(b"OggS"):
        raise VoiceError("The voice note must contain Ogg/Opus audio.")
    try:
        import av

        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        pcm = bytearray()
        with av.open(BytesIO(audio), format="ogg") as container:
            if len(container.streams.audio) != 1 or container.streams.audio[0].codec_context.name != "opus":
                raise VoiceError("The voice note must contain one Opus audio track.")
            for decoded in container.decode(audio=0):
                for frame in resampler.resample(decoded):
                    if len(pcm) + frame.samples * 2 > SAMPLE_RATE * 2 * MAX_VOICE_SECONDS:
                        raise VoiceError("Send a voice note of up to 30 seconds.")
                    pcm.extend(frame.to_ndarray().tobytes())
            for frame in resampler.resample(None):
                if len(pcm) + frame.samples * 2 > SAMPLE_RATE * 2 * MAX_VOICE_SECONDS:
                    raise VoiceError("Send a voice note of up to 30 seconds.")
                pcm.extend(frame.to_ndarray().tobytes())
        if len(pcm) < SAMPLE_RATE // 2:
            raise VoiceError("The voice note was too short to transcribe.")
        return bytes(pcm)
    except VoiceError:
        raise
    except (ImportError, OSError, ValueError) as exc:
        raise VoiceError("Could not decode the voice note. Check LEO’s voice dependencies.") from exc


def encode_opus(wav: bytes) -> bytes:
    """Encode a Windows WAV in memory as one mono WhatsApp voice note."""
    import av

    result = BytesIO()
    with av.open(BytesIO(wav), format="wav") as source, av.open(result, "w", format="ogg") as target:
        stream = target.add_stream("libopus", rate=48_000)
        stream.layout = "mono"
        stream.bit_rate = 32_000
        resampler = av.AudioResampler(format="s16", layout="mono", rate=48_000)
        for decoded in source.decode(audio=0):
            for frame in resampler.resample(decoded):
                target.mux(stream.encode(frame))
        for frame in resampler.resample(None):
            target.mux(stream.encode(frame))
        target.mux(stream.encode(None))
    return result.getvalue()


def synthesize_note(text: str) -> bytes:
    """Use the default Windows voice and return Opus without keeping audio files."""
    spoken = " ".join(text.split())
    if len(spoken) > 700:
        spoken = spoken[:700].rsplit(" ", 1)[0] + "."
    try:
        wave_base64 = run_speech(
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$m = New-Object System.IO.MemoryStream; "
            "try { $s.SetOutputToWaveStream($m); $s.Speak([Console]::In.ReadToEnd()); "
            "[Convert]::ToBase64String($m.ToArray()) } "
            "finally { $s.Dispose(); $m.Dispose() }",
            text=spoken,
            timeout=45,
        )
        return encode_opus(base64.b64decode(wave_base64, validate=True))
    except (ImportError, OSError, ValueError) as exc:
        raise VoiceError("Could not create the reply voice note. Check Windows speech and PyAV.") from exc
