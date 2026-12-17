# LEO browser automation

LEO uses the open-source Skyvern Python SDK in embedded mode to launch Chromium on this PC. A separate Python process runs each browser workflow. LEO's existing Ollama client interprets natural-language instructions using the installed `qwen2.5:1.5b` model. The embedded Skyvern client is also configured for the local Ollama provider with vision disabled. LEO submits validated browser steps through the SDK session, with its own approval controls.

## Windows setup

Use Python 3.11–3.14. These commands use your existing LEO Python 3.11 to create a separate environment for Skyvern and its browser dependencies. Docker and PostgreSQL are unnecessary for this embedded setup. The first installation needs internet access to download the packages and Chromium.

```powershell
Set-Location 'G:\OneDrive\Desktop\Leo'
.\.venv\Scripts\python.exe -m venv .venv-skyvern
.\.venv-skyvern\Scripts\python.exe -m pip install -r requirements-skyvern.txt
.\.venv-skyvern\Scripts\python.exe -m playwright install chromium
ollama list
.\.venv\Scripts\python.exe -m desktop.app
```

Start Ollama if needed. `qwen2.5:1.5b` should appear in `ollama list`. When the model is missing, install it once with `ollama pull qwen2.5:1.5b`. The app supplies Skyvern's local settings for each run, so no API token or project `.env` changes are needed. The upstream package installs dependencies for other providers as part of the local SDK. LEO enables only Ollama, uses loopback for inference and disables Skyvern telemetry.

## Run and save workflows

Open **Browser automation** in LEO, or enter **/browser** in the desktop Assistant or Local chat to open the page. Use **/browser open https://example.com** to start a task from chat. This separate mode works on public pages without using your signed-in browser profile.

Examples you can paste into the Browser automation page:

```text
Open https://example.com
Inspect
Check the page contains "Example Domain"
Extract links
```

```text
Search for machine learning jobs
Extract jobs
```

Job search checks the latest page of Arbeitnow's public feed and displays title, company and source links. Results depend on current listings. Other extraction targets are `headings`, `links` and `tables`. You can also enter `Scroll down`, `Click "Exact label"`, `Fill "Field label" with "Example text"` or `Download "Download link label"`. Use an exact visible accessibility label for interactions. Add `Inspect` to a workflow to see the current tab's URL, page title and headings before the session closes.

**Save workflow** stores explicitly entered steps by name. Select **Workflows** to refresh and pick a saved plan. Replace each `{{value}}` placeholder with the text for this run. **History** shows timestamps, action types and outcomes from `%LOCALAPPDATA%\LEO\browser\workflows.sqlite3`. The run history excludes screenshots, form values, results and prompts. Approved downloads are stored in `%LOCALAPPDATA%\LEO\browser\downloads`.

## Approval and stop

LEO previews each click, form fill and download. Approve only the action shown. A fill and a submit are separate steps. Avoid pasting passwords, payment details, session links or authentication codes into instructions. The model receives instructions only. Browser text, page captures, cookies and form contents stay outside model context. Some pages react to text entry and clicks, so review the destination and value. Normal website requests use the internet. This mode uses fresh browser sessions with no saved sign-in, and complex sites may require unsupported browser behavior.

Use **Stop** or the app's global **Ctrl+Alt+F10** shortcut to end a run and clear pending approval. A request already sent to a website may complete there.

## Checks

```powershell
.\.venv\Scripts\python.exe -m unittest test_skyvern_browser -v
$env:LEO_TEST_SKYVERN = '1'
.\.venv-skyvern\Scripts\python.exe -m unittest test_skyvern_browser.LiveSkyvern -v
Remove-Item Env:LEO_TEST_SKYVERN
```

Upstream references include the [Skyvern SDK](https://github.com/Skyvern-AI/skyvern/blob/main/docs/sdk-reference/complete-reference.mdx), [Ollama provider settings](https://www.skyvern.com/docs/reference/configuration#ollama-local-models) and [Arbeitnow's public API](https://www.arbeitnow.com/blog/job-board-api).
