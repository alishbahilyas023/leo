# WhatsApp self-chat

LEO can reply to messages you send in WhatsApp's **Message yourself** chat. Text receives text. A short English voice note receives a playable voice note. The bridge handles new self-chat messages while it is running, and its conversation context lasts until restart.

## Setup and pairing

Use Node.js 24 or later and the project's Python virtual environment with its voice dependencies and English Whisper model. Open Ollama first. From the LEO project folder in PowerShell:

```powershell
npm.cmd ci --prefix integrations/whatsapp
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe -m voice.setup_model
npm.cmd start --prefix integrations/whatsapp
```

The first launch shows a QR code in the terminal. On your phone, go to **WhatsApp → Linked devices → Link a device** and scan it. Wait for the connected message, then try typing a question in **Message yourself**. For audio, hold WhatsApp's microphone button and send an English voice note up to 30 seconds. Leave the bridge terminal open. Press Ctrl+C to stop it.

Pairing credentials and hashed message identifiers live in `%LOCALAPPDATA%\LEO\whatsapp`. Later launches reuse the linked-device session. To disconnect, remove the linked device on your phone. If WhatsApp ends the link and the bridge keeps reporting it, stop the bridge and move the old `auth` folder out of `%LOCALAPPDATA%\LEO\whatsapp` before pairing again. Keep that folder and the pairing QR private. Baileys is a third-party WhatsApp Web client. [Baileys source and security guidance](https://github.com/WhiskeySockets/Baileys/security)

## Pair without scanning

Stop the running bridge and start it with `npm.cmd run pair --prefix integrations/whatsapp`. Enter your own WhatsApp number with its country code in the terminal. On your phone, choose **Linked devices → Link a device → Link with phone number instead** and enter the eight-character code shown by LEO. Keep the phone number and code out of chat.

## Scan a full-size QR

If the terminal QR is hard to scan, keep the bridge running and open its full-size pairing image from a second PowerShell window:

```powershell
Start-Process "$env:LOCALAPPDATA\LEO\whatsapp\pairing.png"
```

Reopen the image if the QR refreshes in the terminal. LEO removes the image once the connection opens or the bridge closes.

## Control your laptop

Keep the bridge running in your signed-in Windows session. Text or say “Open YouTube” in **Message yourself**. LEO requests a new Chrome window if Chrome is installed, then uses Edge or the default browser if needed. Send `/desktop` for the supported apps, sites, project folder and system information. Screenshots and file searches require LEO's local interface. Shell commands are unavailable.

To launch an installed Windows app, text or say `Open` followed by its Start menu name, such as `Open Calculator`, `Open Paint`, or `Open Task Manager`. LEO looks up the current Start menu on each request, so newly installed apps work as soon as Windows lists them there.

### Use controls inside an app

- Send `List apps` for the first page of Start menu names, then `List apps page 2` for more.
- Open the app, then send `Show controls in Calculator` or `What can I do in Clock?` to see what Windows exposes on the current screen. Add `page 2` for more controls. If the app has several windows, send `List open windows` and use the full title.
- Copy labels into a command like `Click "One" in Calculator`, `Type "meeting notes" into "Text editor" in Notepad`, or `Scroll down "History" in Calculator` when the listed control supports that action.
- Review the control and window in LEO's preview, then type the `/approve` command it gives you. For voice requests, send `/preview` first. After changing views, send `Show controls in APP` again to see the new screen's controls.

## YouTube, LinkedIn, GitHub and Gmail

- Say or type “Open YouTube and play TITLE by ARTIST” or “Play TITLE on YouTube.” LEO searches and starts a matching video in its Chrome window. If it cannot find a clear match, include the artist or channel. Use “Search YouTube for TITLE” to browse results without starting playback, or paste a video link after `Play` to play that video directly.
- When a video starts, LEO waits for pre-roll and uses YouTube's Skip button when it becomes available. It confirms playback after the requested video starts moving. Ads with no Skip button play normally.
- Say or type “Search LinkedIn jobs for Python developer” or “Open LinkedIn job ID” with the numeric ID. The listing opens for you to review and apply in the browser.
- Say or type “Search LinkedIn people for AI startup CEOs in Pakistan”. LEO opens the People results on your laptop and replies with an editable connection note. Choose the profiles and send each note from LinkedIn.
- Type `/github` for repository activity commands, such as `/github commits OWNER/REPO`. These commands read activity or open a repository.
- Type `/gmail unread` to list up to five unread inbox messages. Use `/gmail read ID` or `/gmail summary ID`, then `/gmail draft ID INSTRUCTIONS` to prepare a threaded reply. Type `/gmail send` to preview the exact recipient and message. Use the single-use code in the preview within five minutes to approve it. This workflow sends email details in your WhatsApp self-chat when requested.

Account commands require the existing GitHub and Gmail setup in [Installation](INSTALLATION.md). Gmail reading and sending require their separate OAuth permissions.

## Start automatically on Windows sign-in

The background bridge preloads Qwen and the optional English Whisper model. WhatsApp keeps Qwen loaded for up to 15 minutes after a model request. The first reply after a long idle period can take longer. Voice notes also need to download, transcribe, synthesize, and upload.

After pairing, run this once from the LEO folder:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\integrations\whatsapp\startup.ps1
```

LEO runs in your signed-in Windows session, reuses the WhatsApp link, and tries again if the bridge exits. Keep the laptop awake and online for phone requests. To allow file tools from WhatsApp, rerun the installer with `-WorkspaceFolder "C:\full\path\to\your\folder"`. Choose only the folder you want to expose to phone commands. For actions requiring confirmation, type `/preview` after a voice request, then type the displayed `/approve` command. `/cancel` discards the pending plan. The startup log is in `%LOCALAPPDATA%\LEO\whatsapp\startup.log`. Disable automatic launch in Task Scheduler under **LEO WhatsApp**.

## ChatGPT, Claude, Office, and attachments

- Say or type **Open ChatGPT** to launch the installed Windows app. **Search for Python tutorials on ChatGPT** fills the message box and clicks Send in LEO's Chrome window. Use **Open ChatGPT in Chrome** to sign in to that browser profile if prompted. If a search stops before submission, finish signing in and say **Resume ChatGPT search** within ten minutes.
- Say or type **Open Claude** to launch Claude Desktop. **Search for Python tutorials on Claude** opens the app and copies the search prompt to the Windows clipboard so you can paste and send it. Use **Open Claude in Chrome** for the web version.
- Say or type **Open Microsoft Word**, **Open Excel**, **Open PowerPoint**, or **Open Paint**. Try **Open the sales report in Word** to find a unique match in your approved folders, or **Open that file** to reopen the last document in the current LEO session. If more than one file matches, LEO asks which one to open. Word is brought forward after opening.
- For a Word document or PowerPoint deck, type `Replace "Draft title" with "Final title" in report.docx`. For Excel, use `Set Sheet1!B2 to 42 in budget.xlsx`. LEO previews edits and saves only after you enter the displayed approval code. Close a file in Office if Windows is holding it open.
- Ask LEO to open an Office document, then say **Save this file as New Name**. After approval, LEO copies the last saved version beside the original in an approved folder. A name that already exists is rejected.
- To share a file, type `Send "report.pdf" to +923001234567 via WhatsApp` or `Send "report.pdf" to recipient@example.com via Gmail`. Review the exact file and recipient, then type **yes** or **no**. A pending file send expires after five minutes and is discarded if you make another request. Attachments are limited to 8 MiB.
- To attach an Office file to your own **Message yourself** chat, say **Send me the file New Care on WhatsApp**, review the filename, and type **yes**. This uses the same Office lookup as opening a document.

When no folders are selected, Office lookup commands search Downloads, Documents, Desktop, and standard OneDrive Documents and Desktop locations. Editing, Gmail attachments, and sends to other WhatsApp contacts require folders selected with the startup installer's `-WorkspaceFolder` option. Office editing requires `pip install -r requirements-office.txt` in the project virtual environment. Gmail attachments require the existing `gmail-send` account setup under [Integration setup](INSTALLATION.md#integration-setup).

## Where the data goes

Baileys connects to WhatsApp as the linked device. It sends each accepted message to LEO over a private, authenticated HTTP webhook on `127.0.0.1` with a different token and ephemeral port on each launch. Qwen, Whisper, and Windows voice synthesis run locally. Your messages and replies travel through WhatsApp. The bridge keeps recent conversation context in memory, and audio conversion uses memory. Voice-note replies use mono Ogg Opus with WhatsApp's push-to-talk flag.

The bridge filters by both the linked account and the exact self-chat address. Its local replay journal and reply IDs prevent echoes and duplicate deliveries from generating new replies. App launches use the Windows Start menu and other desktop actions use the registered tools. For a failed request, check the bridge terminal and resend the request after addressing the reported issue.

## PSX news outbox

The paired bridge also accepts the PSX Reporting Agent's private local news packets in %LOCALAPPDATA%\LEO\whatsapp\psx-news. The producer writes an opaque 32-character delivery ID and text only; a packet cannot specify a recipient. The bridge selects the linked account's own chat, writes a status heartbeat and receipt, and marks outbound IDs in its local replay journal. Ambiguous sends are not retried automatically. Pairing credentials remain in the existing auth directory. Restart the bridge after updating its code.

### Request the latest PSX news from the self-chat

Type or say **Harry, keep me updated** (also **harry keepme update**) in Message yourself. LEO's shared text/transcribed-voice handler recognizes the explicit phrase and places an opaque request in the local PSX news command queue. It acknowledges the request, and the continuously running PSX monitor sends the latest source-linked news digest back to the same chat. No raw voice transcript, phone number or credentials are included in the command packet.
