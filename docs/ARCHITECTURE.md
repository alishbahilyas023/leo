# Architecture

Phase 1 runs as a single terminal process. `main.py` reads text and validates CLI options from `config.py`. `core/assistant.py` keeps recent successful turns in memory. `llm/ollama_client.py` checks the installed model inventory and posts the current conversation to the Ollama loopback API. Ollama loads the model from local storage and returns a single answer. The terminal prints the answer or an actionable error.

`leo.py` remains a compatibility entry point. Text mode uses Python 3.11's standard library. Tests simulate Ollama responses and the terminal loop. A separate live check verifies the full CLI-to-model path.

Phase 2 adds a Tk push-to-talk window. Sounddevice records 16 kHz mono audio in memory and faster-whisper transcribes it with the local multilingual base model. The transcript flows through the existing chat session. Windows desktop speech supplies playback and single-session wake recognition through a constrained English grammar.

Phase 3 routes the user's typed input or voice transcript through a deterministic intent router before chat. Desktop requests pass through a fixed tool registry, input validation, permission checks, and the executor. Handlers dispatch approved launches, search filenames, read system status, or save a confirmed screenshot. The executor writes action metadata to the audit log. Ordinary chat goes to Ollama. Replies return to the terminal or voice output.

Phase 4 adds typed memory commands backed by local SQLite. Preferences and saved exchanges require confirmation. Desktop task outcomes are recorded as metadata. Preference recall matches explicit label words and attaches selected values only to the requested local inference call. SQLite's backup API snapshots the database into separate local files.

Phase 5 adds explicit terminal commands for GitHub REST activity and Gmail OAuth access. Provider data is handled outside general chat and saved memory. Gmail summaries and drafts use a dedicated local inference call. The Gmail command handler owns the in-session draft and sends only after user confirmation.

The PySide6 desktop app uses the same Qwen client, assistant, router, memory database, and integration handlers. A serial worker owns each voice turn. The English chat path streams tokens from Ollama and hands completed sentences to a persistent pyttsx3 worker. Qt signals carry status, plain-text results, and confirmations. Continuous listening is opt-in and pauses while the assistant records, processes, or speaks. The terminal and optional multilingual playback retain their existing interaction paths.

For desktop English, one microphone stream supplies timestamped PCM frames to Silero and an in-memory utterance buffer. When local CUDA and Parakeet are ready, the same frames drive NVIDIA's cache-aware decoder in a separate process. The selector waits for its final result until the configured deadline, then falls back to the full immutable buffer through a resident Whisper worker. Only the accepted transcript reaches the router or Qwen. A stalled worker can be retired without touching the capture stream. [Dual STT setup and measurements](DUAL_STT.md)

## General-purpose application control

The terminal, PySide6 worker, and WhatsApp webhook use `core/application_control.py`. It first tries deterministic requests, then sends action-like requests to the local Qwen client with a JSON schema. The model sees a catalog of applicable app actions. It proposes up to five steps. Python checks the action names, argument shapes and whether values came from the user, then runs the plan through `core/task_executor.py`. The executor records each attempt and asks for approval when required. Text and voice use the tool outcomes directly. Ordinary English voice chat retains its streaming path.

The application handlers live in `tools/browser_session.py`, `tools/workspace.py`, and `tools/windows_control.py`. Chrome uses a separate Playwright context on a dedicated thread so tabs persist across turns within one LEO session. Browser actions check navigation, page links or media state. Workspace handlers accept paths below a folder chosen on the laptop and verify file writes and moves. Window handlers use Win32 window titles and state checks. OS launch actions report the launch request and any immediate error.

Each action definition declares its parameters, handler, confirmation message and WhatsApp availability. To add a capability, implement the provider action and register its definition in `ApplicationControl.actions()`. Keep confirmations and destination checks in Python. For composite operations, check cancellation between steps and report completed work before reporting a failure.
