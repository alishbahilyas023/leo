# LEO

## WhatsApp

The optional Baileys bridge answers text and voice notes in your **Message yourself** chat using local Qwen and Whisper. [Pairing and setup](docs/WHATSAPP.md)

## Desktop app

Use [Browser automation](docs/SKYVERN_BROWSER.md) for local Skyvern workflows, public job search, confirmed page interactions and downloads. It has an optional, separate Python environment.

The desktop app opens the LEO dashboard with voice input, live CPU and memory readings, and shortcuts to local chat and computer control. See the [local workspace guide](docs/LOCAL_WORKSPACE.md) for offline setup, optional vision, and the feature checklist.

The dashboard checks connected accounts when opened and every two minutes while visible. It shows up to five unread Gmail inbox senders and subjects and twenty unread GitHub notification titles. Refresh checks both immediately. These previews stay in memory and do not mark anything as read. WhatsApp shows recent bridge activity only. See Integrations for setup commands. Replace CLIENT_JSON with the path to your Google desktop OAuth client file.

The floating **LEO** badge stays above other windows. The ocean-blue emblem turns orange and its rings rotate while LEO handles a desktop request or a WhatsApp text or voice note. Click it to open LEO, drag it to move it, or use its right-click menu to hide it until your next sign-in. Install it once from the LEO folder to have it start with Windows.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\desktop\install-badge.ps1
```

With Ollama open, run these PowerShell commands from the project folder:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt
.\.venv\Scripts\python.exe -m desktop.app
```

Use **Hold to talk** for a voice request or arm **Hey LEO** for hands-free listening. The desktop and terminal share the local Qwen model and saved memory. [Desktop guide](docs/USER_GUIDE.md#desktop-app)

### Ask LEO from any app

Press **Ctrl+Alt+F9** while using a Windows app. The LEO desktop app or its floating badge must be running. LEO selects the active window automatically, including newly installed apps, with no per-app setup.

Ask “What can I do here?” or “Where is the search box?” LEO answers locally using the labels Windows exposes for that window. Use **Hold to dictate** to enter a question by voice. To act on a control, try `click "Settings"` or `type "Search": notes` with the label you see in the app. LEO asks for approval before clicking or replacing text. Support depends on which labels and actions the app exposes through Windows accessibility.

Say or type “Open Task Manager” or “Open Paint” to launch either app directly. LEO checks for the Windows app window before reporting success.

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

## Application automation

Install the optional automation dependencies in LEO's virtual environment. Playwright controls the installed Chrome browser with a fresh profile. Pycaw controls Windows speaker volume. Open Ollama first.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-automation.txt
.\.venv\Scripts\python.exe -m desktop.app
```

- **Chrome:** “Open Chrome, search for Python jobs in Pakistan, and open the first three results.” LEO opens up to three visible Google results in separate tabs. You can open, switch or close tabs, find page text or follow a named link.
- **YouTube:** “Open YouTube and play TITLE by ARTIST” searches and starts a matching result. To browse first, say “Search YouTube for machine learning tutorials,” then “Play the first video.” You can also pause, resume, and set the video volume.
- **Explorer, VS Code, and Notepad:** Choose a folder in LEO's Settings, or start `main.py --search-root PATH` with the full folder path. Try “Create a folder named AI Projects,” “Create a Python file named main.py,” or “Open Driving Care in VS Code.” Use full paths when multiple folders are selected. Copy, move, replace and save requests that require approval show the proposed arguments first.
- **Windows:** “Open sound settings,” “Maximize the Notepad window,” “Set Windows volume to 30,” or “Check my battery percentage.” Window titles must identify a single window. The speaker-volume change requires approval.

Exact commands use the existing router. For other action requests, local Qwen proposes up to five steps from the application registry. LEO validates the plan and reports the outcome of each attempted step. The GUI **Stop** button and terminal **Ctrl+C** cancel before the next step. An active navigation can take a few seconds to finish. WhatsApp supports the selected browser actions and preserves its separate Gmail approval flow. File operations and window management stay on the laptop.

Browser form submissions, file deletion, installation, and arbitrary terminal commands are outside the current action registry. The VS Code diagnostic can check the local Python version after approval. Browser pages may require you to resolve a prompt in LEO's Chrome window manually. After Google displays results, “Open the first three results” resumes that part of the task.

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

## Dashboard briefing

Use **Briefing** on the dashboard. Keep the desktop app open with **Hey LEO** enabled for laptop wake detection. A paired WhatsApp self-chat text or English voice note beginning with “Hey LEO” uses the running badge to bring the dashboard forward or start the app. Incoming messages from other chats are for display only.

- **Mail** shows up to five unread inbox messages. With **Speak mail** enabled, LEO reads newly seen sender names and subjects aloud, including the initial unread list. Use headphones if others are nearby. Refresh runs every two minutes while the dashboard is visible. LEO does not mark messages read.
- Say “Reply to email one saying I can meet on Friday” or “Write an email to Ada at example dot org saying I will send the report tomorrow”. A name alone searches recent inbox senders. Use the exact address when ambiguous. The local model prepares the draft. Inspect the full recipient, subject, and body in Integrations. Use /gmail edit followed by a replacement body if needed. **Approve & send** opens the final confirmation. Type yes and choose Approve. WhatsApp has a separate draft and single-use approval code.
- **WhatsApp** shows up to 20 incoming chat previews received while the paired bridge runs. Text is truncated to 240 characters. Media is labeled. The local preview file is %LOCALAPPDATA%\LEO\activity\inbox.json. The dashboard hides entries older than 24 hours. The bridge prunes them hourly while running. It does not retrieve full chat history.
- **Projects** groups the 100 most recently updated unarchived Codex threads by working directory. Running means an active thread was reported by the local app server. A separate desktop session may not report live activity to that server. Set a project's status manually to indicate completion. **Codex** shows the configured model, account limit windows and reset times when available. A chat can override the configured model.
- **LinkedIn** opens profile viewers, notifications and job searches in your browser. Review and submit applications there. Private viewers and notifications are not imported.
- **GitHub** lists owned repositories visible to the configured account (up to 1,000), profile counts and separate alerts.

Run these commands in the project folder to connect accounts. Replace CLIENT_JSON with your Google desktop OAuth client file. Complete each provider prompt locally. Do not paste secrets into chat.

```powershell
.venv\Scripts\python.exe -m integrations.setup gmail-read CLIENT_JSON
.venv\Scripts\python.exe -m integrations.setup gmail-send CLIENT_JSON
.venv\Scripts\python.exe -m integrations.setup github
.venv\Scripts\python.exe -m integrations.setup github-notifications
```
