# Voice latency

The old desktop wake path waited six seconds to stop recording. Faster-Whisper ran offline VAD after capture, and LEO waited for all of Qwen's answer before starting a new Windows speech subprocess.

The optimized path keeps Windows wake recognition and re-arms it after each turn. Silero runs on received 32 ms frames and uses a 500 ms default silence threshold, with 320 ms of pre-roll. English uses cached Faster-Whisper tiny.en on CPU INT8 with beam size 1. Local Qwen streams concise replies to the existing assistant, and a separate pyttsx3 worker speaks complete sentences as they arrive.

## Measurements

One warm-model run per version on the Latitude 7480, using the same generated English question (“Give me three short facts about the moon”). The baseline used the original Whisper and Ollama code with the six-second capture gate simulated. The optimized GUI received the same PCM at real-time speed and used real Silero, Whisper, Ollama, and Windows playback. The matched-input test starts after wake detection so room acoustics and the wake detector do not affect the comparison.

| Measurement | Baseline | Optimized |
| --- | ---: | ---: |
| Recording window | 6.00 s | 2.93 s |
| Transcription after recording | 2.78 s | 1.75 s |
| First Qwen token after transcription | Unavailable in non-streaming mode | 0.65 s |
| First complete sentence after start | Unmeasured | 6.75 s |
| Speech timing after start | 25.72 s to hand off the full reply to speech | 8.01 s to the first SAPI speech event |
| Playback completed after start | 76.93 s | 28.06 s |

The speech timing uses different markers. Baseline playback could only start after the handoff. Completion time also depends on how much Qwen says. These are single-run observations.

A separate speaker-to-microphone test detected the live wake phrase, opened capture about 150 ms after detection, and completed the voice turn. It did not reliably transcribe the intended acoustic test question. Room conditions and accuracy with the user's voice remain to be checked.

The desktop app logs UTC timestamps and elapsed milliseconds in `data/logs/voice-latency.jsonl`. The log is ignored by Git and contains timing data and outcomes. Wake times start when the existing recognizer reports detection to Python. The early audio buffer starts after the microphone handoff.
