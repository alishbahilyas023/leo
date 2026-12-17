# LEO local workspace

From the project folder in PowerShell, run the one-time setup if the packages or models are missing.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt -r requirements-voice.txt
ollama pull qwen2.5:1.5b
.\.venv\Scripts\python.exe -m voice.setup_model
```

Open Ollama from the Windows Start menu if it is stopped. Then launch LEO from the project folder.

```powershell
.\.venv\Scripts\python.exe -m desktop.app
```

LEO opens **Dashboard**. Select **Open local chat** to start a conversation. Local chat requests use `127.0.0.1:11434` and require an installed local Qwen model. LEO never switches to an API or remote inference service. For an Ollama-wide cloud restriction, see [Ollama's local-only setting](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features). **Assistant** retains the original desktop commands and wake mode. Open **Integrations** deliberately for internet services such as GitHub and Gmail. WhatsApp continues to use its existing separate bridge.

## Daily use

- **Dashboard** shows CPU load, memory use, and current LEO activity. **Open local chat** starts a typed conversation. **Hold to talk** uses the existing Assistant voice workflow. Use **Quick access** to reach Computer control, Memory, or Integrations.

- Use **New chat** and **Search chats** to work with saved conversations. Send a follow-up during generation to queue one message. **Stop** or **Esc** cancels generation and clears the queued follow-up. On Windows, **Ctrl+Alt+F10** does this from another app when the shortcut is available. Hover over **Stop** to see the active keys. An interrupted reply is discarded.
- Choose the exchange in the **Turn** selector. **Edit** lets you change a prompt and regenerate or edit the reply yourself. **Regenerate** reruns the selected prompt with the current model, instructions, and attachments. Revising an earlier exchange creates a separate chat and preserves the original. Export saves a JSON file with both sides of the conversation, model names, sources, and attachment names.
- **Instructions** saves a reusable reply style or task preference. **Use memory** is off by default. Turn it on to include matching preferences you explicitly saved. View and delete preferences and saved exchanges on the **Memory** page. **Delete chat** removes that workspace chat and its attachments.
- **Attach** accepts UTF-8 TXT, Markdown, CSV and log files, text-based PDF files, DOCX files, and PNG, JPEG or WebP images. Files are limited to 8 MiB each. PDFs are limited to 100 pages. Document Q&A retrieves short passages using local search. Replies include numbered excerpts with a filename and a page, paragraph, or line location. If the small model fails to cite a supplied passage, LEO shows the matching excerpts. Scanned PDF pages need OCR before uploading. Clear **Use documents** to ask an unrelated question.
- **Hold to talk** records until you release it and places the local transcription in the message field for review. The language comes from **Settings**. **Read aloud** speaks the selected reply using Windows' installed voice. Microphone PCM stays in memory.

### Images and screen guidance

Optionally download the smaller Qwen vision model. Refresh the model list, select `qwen3.5:0.8b`, attach an image, and leave the image selected when you send the question.

```powershell
ollama pull qwen3.5:0.8b
```

**Capture screen** requests permission before taking a single image of the primary display after five seconds. Switch to the app you want help with during that interval. Ask about a visible control, or select **Discard screen**. LEO sends the capture to the local vision model in memory and does not save it with the conversation. The text you send and the model's response are saved. Small text may be hard for the model to read on a full screen capture.

## Computer control on Windows

Open **Computer control**, choose **Find windows**, select a target, and use **Allow & inspect**. LEO displays Windows accessibility labels for the selected window. Enter `focus`, `point 3`, `click 3`, `type 3: text`, or `scroll down 3`, replacing `3` with the displayed control number. **Hold to dictate** uses local speech recognition and lets you review the command before running it. Inspect again after acting to see the result and obtain fresh control numbers. LEO asks for approval before invoking a button or replacing field text. **Stop** and the Windows stop shortcut cancel pending work. Windows actions already accepted by the target app may finish.

This mode works with controls that expose the relevant Windows accessibility pattern. Password fields are excluded. Highlights work on the primary display. The app reads on demand, with no live audiovisual feed, automatic mouse takeover, freehand drawing, or autonomous multi-app planning. This mode is local to the LEO window.

## Feature checklist

| Capability | Existing LEO | Local workspace |
| --- | --- | --- |
| Local chat and model runtime | Ollama and Qwen with typed chat and streamed voice replies | Streaming text, Stop, local model selection, and a queued follow-up |
| Conversation tools | In-session context and optional saving of individual exchanges | Persistent history, text search, edit, regenerate, delete, and JSON export |
| Preferences and instructions | Explicitly approved SQLite memory | Reusable instructions, optional preference lookup, and memory view and deletion |
| Document Q&A | Office commands for existing local files | Local file import, relevant excerpts, and source locations |
| Voice | Faster-Whisper and Windows speech, plus the existing wake mode | Push-to-talk transcription and read aloud with the same components |
| Image reading and screen guidance | Screenshot command | Local image Q&A and one-shot permissioned screen guidance |
| Desktop actions | App-specific commands and approval for consequential operations | Windows accessibility inspection, pointing, window focus, approved button and text actions, and supported scrolling |
| Live audiovisual computer use | No continuous screen-following mode | LEO has one-shot screen guidance, control highlights, voice turns, and a global Windows stop shortcut. Continuous perception, freehand annotations, autonomous cross-app workflows, and automatic takeover on mouse movement remain outside this workspace. |
| Image generation | No local generation runtime | No local Qwen image generation on the tested laptop. The Qwen diffusion model and supporting weights exceed its available memory. |

References for the comparison are [ChatGPT Learn Skydive](https://learn.chatgpt.com/docs/features/skydive) and [OpenAI's Skydive announcement](https://openai.com/index/meet-skydive/). The references describe a macOS interface and a specialized model. They do not provide a reusable Windows or offline runtime. LEO's default is the existing `qwen2.5:1.5b` because the tested laptop has Windows 10 Education 22H2, an i7-6600U, 8 GB of installed RAM, and Intel HD 520 graphics. Local chat inference ran on the CPU. The optional [small Qwen vision model](https://ollama.com/library/qwen3.5:0.8b) adds about 1.3 GB of model files. See the [Qwen-Image model card](https://huggingface.co/Qwen/Qwen-Image) for generation hardware and runtime details.

## Storage and verification

New local workspace data lives at `%LOCALAPPDATA%\LEO\workspace.sqlite3`. The existing `memory.sqlite3`, voice models, and integration credentials keep their separate paths. Document uploads store extracted text, and image uploads store resized copies. Removing an attachment leaves excerpts already included in saved answers. Export does not embed the attachments themselves.

On December 17, 2026, the native Windows smoke test passed with the Wi-Fi radio off and external TCP unreachable before and after the test. It checked streaming chat, canceling a queued follow-up, PDF Q&A with a page citation, chat search, history, export, microphone capture, Faster-Whisper on synthetic speech, and the start of SAPI playback. A separate native pass checked image recognition with `qwen3.5:0.8b`.

```powershell
.\.venv\Scripts\python.exe -m compileall -q desktop llm
.\.venv\Scripts\python.exe -m unittest discover -q
```

For a native Windows smoke test, close any other LEO test processes, start Ollama, and disconnect internet access after downloading the models. The test drives the real Qt window with a temporary chat database and synthetic files. Set `LEO_TEST_VISION=1` to include the optional vision model or `LEO_TEST_VOICE=1` to check microphone capture, transcription with a synthetic spoken phrase, and speech playback.

```powershell
$env:LEO_TEST_LIVE = '1'
.\.venv\Scripts\python.exe -m unittest -v test_workspace.LiveWorkspaceTests
```
