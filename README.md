# LEO

## WhatsApp

The optional Baileys bridge answers text and voice notes in your **Message yourself** chat using local Qwen and Whisper. [Pairing and setup](docs/WHATSAPP.md)

## Desktop app

With Ollama open, run these PowerShell commands from the project folder:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt
.\.venv\Scripts\python.exe -m desktop.app
```

Use **Hold to talk** for a voice request or arm **Hey LEO** for hands-free listening. The desktop and terminal share the local Qwen model and saved memory. [Desktop guide](docs/USER_GUIDE.md#desktop-app)

LEO answers typed questions in a Windows terminal using a locally installed Ollama model. It can use recent replies to answer follow-up questions. Conversations live in memory for the current session.

## Quick start

Install Python 3.11 and [Ollama for Windows](https://ollama.com/download/windows). Open Ollama, then run these commands in a fresh PowerShell window from this folder.

```powershell
py -3.11 -m venv .venv
ollama pull qwen2.5:1.5b
.\.venv\Scripts\python.exe main.py --check
.\.venv\Scripts\python.exe main.py
```

LEO uses the Python standard library. On this laptop the default model is Qwen2.5 1.5B Q4_K_M, a roughly 986 MB download. You can select another installed local GGUF model with `--model NAME:TAG`.

Enter a question at `You>`. Use `/reset` to clear the conversation and `/exit` or Ctrl+C to quit.

After [voice setup](docs/INSTALLATION.md#voice-setup), enter `/voice` for push-to-talk or `/wake` to arm one “Hey LEO” listening session. The voice window supports English and Urdu transcription and optional spoken replies.

Enter `/desktop` to list approved app and website launches, filename search, system status, and screenshots. Start LEO with `--search-root PATH` to enable search in a folder you choose. Review the desktop setup and example commands before use. [Installation](docs/INSTALLATION.md#desktop-setup) · [User guide](docs/USER_GUIDE.md#desktop-actions)

Enter `/memory` to manage saved preferences, selected chat exchanges, desktop task history, and local backups. [Memory commands](docs/USER_GUIDE.md#memory)

Enter `/github` or `/gmail` for repository activity and email commands. Connect each account from an interactive PowerShell terminal. [Integration setup](docs/INSTALLATION.md#integration-setup)

```powershell
.\.venv\Scripts\python.exe -B -m unittest -v
```

- [Installation and troubleshooting](docs/INSTALLATION.md)
- [Hardware report](docs/HARDWARE_REPORT.md)
- [User guide](docs/USER_GUIDE.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Local API usage](docs/API_DOCUMENTATION.md)
- [Security and privacy](docs/SECURITY.md)
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)
