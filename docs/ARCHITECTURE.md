# Architecture

Phase 1 runs as a single terminal process. `main.py` reads text and validates CLI options from `config.py`. `core/assistant.py` keeps recent successful turns in memory. `llm/ollama_client.py` checks the installed model inventory and posts the current conversation to the Ollama loopback API. Ollama loads the model from local storage and returns a single answer. The terminal prints the answer or an actionable error.

`leo.py` remains a compatibility entry point. Text mode uses Python 3.11's standard library. Tests simulate Ollama responses and the terminal loop. A separate live check verifies the full CLI-to-model path.

Phase 2 adds a Tk push-to-talk window. Sounddevice records 16 kHz mono audio in memory and faster-whisper transcribes it with the local multilingual base model. The transcript flows through the existing chat session. Windows desktop speech supplies playback and single-session wake recognition through a constrained English grammar.

Phase 3 routes the user's typed input or voice transcript through a deterministic intent router before chat. Desktop requests pass through a fixed tool registry, input validation, permission checks, and the executor. Handlers dispatch approved launches, search filenames, read system status, or save a confirmed screenshot. The executor writes action metadata to the audit log. Ordinary chat goes to Ollama. Replies return to the terminal or voice output.

Phase 4 adds typed memory commands backed by local SQLite. Preferences and saved exchanges require confirmation. Desktop task outcomes are recorded as metadata. Preference recall matches explicit label words and attaches selected values only to the requested local inference call. SQLite's backup API snapshots the database into separate local files.

Phase 5 adds explicit terminal commands for GitHub REST activity and Gmail OAuth access. Provider data is handled outside general chat and saved memory. Gmail summaries and drafts use a dedicated local inference call. The Gmail command handler owns the in-session draft and sends only after user confirmation.

The PySide6 desktop app uses the same Qwen client, assistant, router, memory database, and integration handlers. A serial worker owns each voice turn. The English chat path streams tokens from Ollama and hands completed sentences to a persistent pyttsx3 worker. Qt signals carry status, plain-text results, and confirmations. Continuous listening is opt-in and pauses while the assistant records, processes, or speaks. The terminal and optional multilingual playback retain their existing interaction paths.

For desktop English, one microphone stream supplies timestamped PCM frames to Silero and an in-memory utterance buffer. When local CUDA and Parakeet are ready, the same frames drive NVIDIA's cache-aware decoder in a separate process. The selector waits for its final result until the configured deadline, then falls back to the full immutable buffer through a resident Whisper worker. Only the accepted transcript reaches the router or Qwen. A stalled worker can be retired without touching the capture stream. [Dual STT setup and measurements](DUAL_STT.md)

Only directories with working code or documentation are created as their phases begin.
