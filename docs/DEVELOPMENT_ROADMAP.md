# Development roadmap

## Phase 0 complete

Inspected Windows, Python, Git, Ollama, CPU, RAM, GPU, disk, network, and audio endpoints. Selected Qwen2.5 1.5B Q4_K_M for CPU inference. See the [hardware report](HARDWARE_REPORT.md).

## Phase 1 complete

1. Create a Python 3.11 virtual environment and separate CLI, session, and Ollama client modules.
2. Confirm the loopback service responds, install the selected local model, and validate the selected tag before sending prompts.
3. Use the chat endpoint for typed questions and recent follow-ups. Make model selection configurable and provide a health check.
4. Run static checks and automated tests for configuration, model checks, chat history, and errors.
5. Run a live question and a follow-up through the terminal on this laptop. Record the result and launch instructions.

Verification on 2 December 2026 passed the syntax check and all 14 unit tests. The live terminal test supplied a color in the first turn and recalled it in the second. Both the default 1.5B model and the already installed 3B model ran on the CPU. Phase 1 uses the standard library for the runtime and tests, so the virtual environment needs no third-party project packages. See [installation instructions](INSTALLATION.md).

## Phase 2 voice

Implemented hold-to-talk with a small Tk settings window, offline English and Urdu transcription with faster-whisper base on CPU INT8, and optional Windows speech output. `/wake` arms one bounded **Hey LEO** listening session and opens the voice window after detection.

The syntax check, all 21 tests, and the dependency check passed. The Realtek microphone stream opened and closed successfully. With the model hub disabled, the English test clip transcribed correctly and Ollama answered its arithmetic question. The Urdu clip produced Urdu text with several transcription errors. Windows speech completed an output call. Its wake recognizer accepted a generated wake clip and rejected the unrelated English clip. The user's live speech, physical playback audibility, and wake reliability in their room still need a hands-on check. [FLEURS Urdu test data](https://huggingface.co/datasets/google/fleurs)

## Phase 3 desktop automation

Implemented allowlisted app and website launches, project-folder opening, scoped filename search, system-status snapshots, and confirmed PNG screenshots. The user-input router, fixed tool registry, and permission checks keep tool execution separate from Ollama. The executor records action and outcome metadata locally.

Verified live terminal status checks, scoped search, screenshot cancellation, refusal of an unapproved executable, and a local chat answer. All 33 tests, the syntax check, and the dependency check passed. App and browser dispatch were tested with mocks, and PNG output was verified using synthetic pixels. VS Code was absent from both standard install paths checked on this laptop.

## Phase 4 local memory

Implemented confirmed preference saves and edits, explicit keyword-based recall, opt-in conversation history, desktop task metadata, deletion controls, and local SQLite snapshots. The database lives in Windows Local AppData. Preference recall uses local Ollama.

Syntax and dependency checks passed, along with all 40 unit tests. A live check with temporary storage saved and backed up a preference, recalled it after restarting LEO, saved and inspected the exchange, recorded a desktop result, and deleted the preference. The backup test verified database integrity and snapshot independence.

## Phase 5 GitHub and Gmail

Implemented read-only GitHub repository activity and notifications, Gmail inbox search and local summaries, in-session reply drafts, and separately authorized Gmail sending. Sending requires a typed review confirmation and matching account identity. Credentials are stored in Windows Credential Manager.

A live public GitHub report retrieved commits, issues, and pull requests. Gmail was verified with simulated API responses, including review, refusal, sender mismatch, threading, and uncertain delivery. Authenticated account verification requires the user's GitHub token and Google consent. The phase test run sent zero external emails.

## Desktop GUI and voice milestone

Added the PySide6 desktop app with Chat, Memory, Integrations, and Settings. Qt workers run inference, audio, and integration requests. Existing desktop commands and safety checks also apply in the GUI. The terminal remains available.

The Windows microphone captured a controlled speaker phrase that reached local Qwen and returned the expected answer. Windows completed reply playback. The wake recognizer detected a WAV fixture and a live speaker phrase on retry. Recognition with the user's voice, room conditions, and preferred volume still benefits from a hands-on check. A Windows Urdu desktop voice is required for spoken Urdu.

Validated native Windows rendering and real Qwen chat through the GUI. An end-to-end GUI test exercised the microphone control, captured a controlled English question, and displayed the correct Qwen reply. Offline transcription of an Urdu fixture returned Urdu-script text. All 57 automated tests and the dependency check passed.

## Later phases

| Phase | Deliverable |
| --- | --- |
| 6 | Permitted LinkedIn access and sourced internet research |
| 7 | Verified multi-step execution and scheduled checks |
| 9 | End-to-end validation and Windows packaging |
