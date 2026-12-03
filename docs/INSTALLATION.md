# Installation

## Graphical desktop app

After setting up Ollama and the virtual environment, install PySide6 Essentials 6.8.3 in that environment. This installs Qt Widgets, Qt Network, and the matching Shiboken runtime.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt
.\.venv\Scripts\python.exe -m desktop.app
```

Install the voice and integration requirements below for those features. Use `--model qwen2.5:1.5b` to specify an installed local Qwen tag. The local runtime is Ollama. Both interfaces restrict model selection to Qwen.

## Terminal app

Use Python 3.11 and Ollama for Windows. Open Ollama from the Start menu and launch a fresh PowerShell session so it picks up the installed command. Run the following from the project directory. [Ollama for Windows](https://ollama.com/download/windows)

```powershell
py -3.11 --version
py -3.11 -m venv .venv
ollama --version
ollama pull qwen2.5:1.5b
.\.venv\Scripts\python.exe main.py --check
.\.venv\Scripts\python.exe main.py
```

Text chat and unit tests use the standard library. The explicit virtual-environment executable works without running an activation script.

## Voice setup

English desktop voice can use local NVIDIA Parakeet when a compatible CUDA runtime and checkpoint are configured. LEO uses Whisper on computers without CUDA. [Optional GPU setup](DUAL_STT.md#optional-nvidia-setup)

Use the same virtual environment to install the microphone, transcription, and speech packages. Download the English-only model once while online.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe -m voice.setup_model
.\.venv\Scripts\python.exe main.py --check-mic
```

The model stays in `.voice-models` in this project. English uses Faster-Whisper `tiny.en` on CPU INT8. For Auto or Urdu, install the optional multilingual model with `.\.venv\Scripts\python.exe -m voice.setup_model --multilingual`. The terminal voice window uses Python's Tk installation. The optimized desktop reply uses pyttsx3 with the default Windows SAPI voice and a dedicated COM thread. Its Windows dependencies are installed by pip. Silero comes with the existing Faster-Whisper dependency.

- If the microphone check fails, select a default recording device and allow desktop apps to use the microphone in Windows privacy settings.
- If `/wake` reports a missing recognizer, check that Windows has an English (United States) desktop speech recognition engine. Push-to-talk transcription uses Whisper independently.
- The two desktop voices detected on this PC are English. Urdu transcription is available independently of whether an Urdu playback voice is installed.

## Desktop setup

Install psutil for system status and Pillow for screenshots.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe main.py --search-root .\docs
```

Repeat `--search-root` to approve additional search folders for the session. Choose specific folders below the drive root. Enter `/desktop` for supported commands. Run `.\.venv\Scripts\python.exe -B -m unittest -v` after setup to exercise the full suite.

## Memory storage

Phase 4 uses SQLite from Python's standard library. The database opens on demand at `%LOCALAPPDATA%\LEO\memory.sqlite3` and backups are stored in the `backups` subfolder. A storage error is reported in the terminal. Chat and desktop actions remain available if the SQLite store is unavailable.

## Integration setup

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-integrations.txt
```

For GitHub account access, create a fine-grained personal access token limited to the repositories you want LEO to read. Grant read-only **Contents**, **Issues**, and **Pull requests** for repository activity. The setup command reads the token through a hidden prompt.

```powershell
.\.venv\Scripts\python.exe -m integrations.setup github
```

GitHub notifications require a separate classic token with the `notifications` scope. Set it up only if you plan to use `/github notifications`. [GitHub notification permissions](https://docs.github.com/en/rest/activity/notifications?apiVersion=2022-11-28)

```powershell
.\.venv\Scripts\python.exe -m integrations.setup github-notifications
```

For Gmail, enable the Gmail API in your Google Cloud project, configure the OAuth consent screen, and create a **Desktop app** OAuth client. When the app is in testing, add your Google account as a test user. Save the downloaded client JSON outside the project. Google can expire testing-mode credentials or restrict consent based on your account or Workspace policy. [Google desktop OAuth setup](https://developers.google.com/identity/protocols/oauth2/native-app) · [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)

```powershell
.\.venv\Scripts\python.exe -m integrations.setup gmail-read "C:\path\to\client_secret.json"
```

Review the inbox and test a local reply draft first. To enable sending, complete the separate consent flow with the same Google account. This flow requests Gmail send permission and the account's verified email identity.

```powershell
.\.venv\Scripts\python.exe -m integrations.setup gmail-send "C:\path\to\client_secret.json"
```

Tokens go to Windows Credential Manager. If a Gmail credential expires or is revoked, rerun its setup command. Revoke access with the account provider when disconnecting and remove the matching LEO entries from Windows Credential Manager.

- If Ollama is closed, open it from Start or run `ollama serve` in a separate terminal.
- If the model is missing, run the pull command again and check `ollama list`.
- If loading fails because of memory, close memory-intensive applications and retry. Check whether another Ollama model is occupying RAM with `ollama ps`.
- If a request times out, try a short prompt. The first request also loads the model.

Run tests with `.\.venv\Scripts\python.exe -B -m unittest -v`. For a live check, start LEO, ask it to remember a color, then ask it to recall the color in the next turn. Run `ollama ps` immediately after inference to see the processor and model.
