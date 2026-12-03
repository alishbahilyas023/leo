# User guide

## Desktop app

In English, LEO uses NVIDIA Parakeet when configured and ready, with automatic Whisper fallback. **NVIDIA finalization** controls the wait after capture ends. **Whisper timeout** controls how long fallback can take. NVIDIA's provisional text appears while speaking. The final transcript enters chat after both capture and selection finish. [Engine setup and timings](DUAL_STT.md)

Run `.\.venv\Scripts\python.exe -m desktop.app` and enter a message in **Chat**. **Hold to talk** records until you release the button, up to 15 seconds. The transcript appears in chat, then the answer is spoken if voice replies are enabled.

Click **Hey LEO** to arm continuous listening. Say the phrase, then wait for “say your request now.” Recording stops after roughly half a second of silence once speech has started. It retains 320 ms of audio before the detected speech onset. The app waits up to five seconds for speech and caps recording at 15 seconds. Listening rearms after the reply and pauses during processing and playback. Click **Hey LEO** again or **Stop voice** to release the microphone or interrupt the reply. Typed chat can temporarily pause an armed listener. Voice capture is off at startup.

In **Settings**, English is the default. Adjust **Silence after speech** if it cuts your pauses short. Choose Auto or Urdu after installing the optional multilingual model. Check the microphone, run a speaker test, or approve a folder for filename search. Spoken Urdu requires a Windows Urdu desktop voice. The reply stays visible when speech output is unavailable. The Internet badge reflects Windows network reachability.

Use **Memory** to view or manage saved information and **Integrations** for GitHub and Gmail. The chat input also accepts the terminal's `/desktop`, `/memory`, `/github`, and `/gmail` commands. Sensitive actions open a review dialog that requires typing `yes`. Account setup remains in PowerShell. [Account setup](INSTALLATION.md#integration-setup)

## Terminal app

Start LEO with `.\.venv\Scripts\python.exe main.py` and enter one question per line. LEO sends up to three previous completed turns with the current question. Ollama's 2,048-token context can further limit how much of a long exchange is available.

- `/reset` clears the current session's context.
- `/exit` or Ctrl+C ends the session.
- `--check` checks model availability and exits.
- `--model NAME:TAG` selects a different installed local GGUF model for the session.

## Voice

- Enter `/voice` to open the voice window. Choose Auto, English, or Urdu. Hold **Hold to talk** while speaking, then release to send. With the button focused, hold and release Space. A recording ends after 15 seconds.
- Enter `/wake` to arm a single listening session and say **Hey LEO**. After detection, the voice window opens for push-to-talk. Enter the command again to rearm it.
- Clear **Speak replies** to show replies as text only. Press Ctrl+C in the terminal during playback to interrupt speech.
- Use `--check-mic` to validate the default input device before opening the voice window.

## Desktop actions

Type these commands at the terminal or speak them through `/voice`.

| Command | What LEO does |
| --- | --- |
| `Open Notepad` or `Open File Explorer` | Launches the approved Windows application. |
| `Open VS Code` | Checks the standard per-user and system installation locations. |
| `Open LinkedIn`, `Open GitHub`, or `Open YouTube` | Sends the approved URL to the default browser. |
| `Open my project folder` | Requests that Explorer open the LEO workspace. |
| `Search for resume` | Lists filenames in folders approved with `--search-root`. Searches are capped at 5,000 entries and 20 matches. |
| `Tell me my battery percentage` | Shows charge and power status. |
| `Check my available storage` | Shows free space on the Windows and project drives. |
| `Show me system health` or `Show me running apps` | Shows CPU and RAM or a list of running process names. |
| `Take a screenshot` | Prompts for typed `yes` before saving a primary-display PNG under `data/screenshots`. |

LEO recognizes these commands and common aliases. Type `/desktop` for examples. Browser and folder launch messages report the handoff to Windows.

## Memory

Use typed memory commands. Confirm saves, edits, deletions, and backups by typing `yes`.

| Command | What it does |
| --- | --- |
| `/memory set favorite color = blue` | Saves or updates one preference. |
| `/memory list` | Lists saved preferences. |
| `/memory ask What is my favorite color?` | Sends matching preference labels and values to local Ollama for this question. |
| `/memory forget favorite color` | Deletes the selected preference. |
| `/memory save-chat` | Saves the latest successful question and answer. |
| `/memory chats` | Shows the ten newest saved exchanges. Add the oldest displayed ID to page backward. |
| `/memory forget-chat 1` | Deletes the saved exchange with ID 1. |
| `/memory tasks` | Shows up to 20 outcomes for desktop actions performed since Phase 4. |
| `/memory backup` | Creates a timestamped copy of the current SQLite database. |

Normal chat has temporary session context. `/reset` clears that context. Preference matching uses the words in the saved label, so use names you can repeat in a question. Keep credentials and other secrets out of saved preferences and chat.

## GitHub and Gmail

Use typed commands. `/github repos` lists authorized repositories. Use `/github report OWNER/REPO` for recent commit headlines, open issues, and open pull requests. Individual commands are `commits`, `issues`, `pulls`, and `open`. `/github notifications` lists the latest unread notifications after its separate token setup. Reports cover a bounded recent set of results.

`/gmail unread` lists unread inbox items. Use `/gmail jobs` for common job-related terms, or `/gmail search from:person@example.com after:2026/12/01 subject:interview` for a targeted inbox search. Copy an item ID into `/gmail read ID` or `/gmail summary ID`. Lists show up to five matches. HTML-only mail uses Gmail's snippet as the fallback view.

`/gmail draft ID` prepares and previews one reply in session memory. Add optional instructions after the ID, replace the reply body with `/gmail edit TEXT`, or use `/gmail discard`. Enter `/gmail send` to review the exact outgoing reply and type `yes` to submit it with the separately authorized sender account. After an uncertain delivery, check Gmail Sent before creating another reply. [Integration setup](INSTALLATION.md#integration-setup)
