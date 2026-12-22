"""Read-only Codex app-server snapshot. No session files or tokens are read."""
import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from threading import Timer


def snapshot():
    exe = shutil.which("codex.exe") if os.name == "nt" else shutil.which("codex")
    if not exe:
        bins = Path.home() / "AppData/Local/OpenAI/Codex/bin"
        candidates = list(bins.glob("*/codex.exe"))
        if candidates:
            exe = str(max(candidates, key=lambda path: path.stat().st_mtime))
    if not exe:
        raise RuntimeError("Codex CLI unavailable")
    with subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, encoding="utf8",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        timeout = Timer(18, proc.kill)
        timeout.start()
        try:
            def call(method, params, number):
                request = {"method": method, "params": params}
                if number is not None:
                    request["id"] = number
                proc.stdin.write(json.dumps(request) + "\n")
                proc.stdin.flush()
                if number is None:
                    return
                for line in proc.stdout:
                    reply = json.loads(line)
                    if reply.get("id") == number:
                        return reply.get("result") or {}
                raise RuntimeError("Codex disconnected")

            call("initialize", {"clientInfo": {"name": "leo_dashboard", "version": "1.0"}}, 1)
            call("initialized", {}, None)
            limits = call("account/rateLimits/read", {}, 2)
            model = call("config/read", {}, 3).get("config", {}).get("model")
            threads = call("thread/list", {"limit": 100, "archived": False}, 4).get("data", [])
            return summarize(threads, limits.get("rateLimits") or {}, model)
        finally:
            timeout.cancel()
            if proc.poll() is None:
                proc.terminate()


def summarize(threads, limits, model):
    usage = ["Configured model  /  " + (model or "Default or per chat")]
    for key in ("primary", "secondary"):
        info = limits.get(key) or {}
        if info.get("usedPercent") is not None:
            reset = datetime.fromtimestamp(info["resetsAt"]).strftime("%d %b %H:%M") if info.get("resetsAt") else "unknown"
            minutes = info.get("windowDurationMins")
            window = {300: "5 hours", 10080: "Weekly"}.get(minutes, f"{minutes or '?'} min")
            remaining = max(0, min(100, 100-info["usedPercent"]))
            usage.append(f"{window}  /  {remaining}% left  /  resets {reset}")
    if len(usage) == 1:
        usage.append("No account limits reported")
    projects = {}
    for thread in sorted(threads, key=lambda row: row.get("updatedAt", 0), reverse=True):
        folder = (thread.get("cwd") or "").removeprefix("\\\\?\\")
        if not folder:
            continue
        status = (thread.get("status") or {}).get("type", "")
        folder = next((k for k in projects if k.casefold() == folder.casefold()), folder)
        if folder in projects:
            if status == "active":
                projects[folder]["running"] = True
            continue
        updated = datetime.fromtimestamp(thread["updatedAt"]).strftime("%d %b %H:%M")
        title = thread.get("name") or "Untitled task"
        projects[folder] = dict(running=status == "active", detail=f"{updated}  /  {title}")
    for name in ("Leo", "Stock Reporting Agent"):
        path = Path(__file__).resolve().parents[2] / name
        if path.is_dir() and not any(Path(k) == path for k in projects):
            projects[str(path)] = dict(running=False, detail="Local folder · no recent task reported")
    return projects, "\n".join(usage)
