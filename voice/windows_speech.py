"""Invoke Windows desktop speech with static scripts and text on stdin."""

import os
import subprocess
import time
from pathlib import Path
from threading import Event

from voice.microphone import VoiceError

_POWERSHELL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
    "System32/WindowsPowerShell/v1.0/powershell.exe"
)


def run_speech(
    script: str, *, text: str = "", timeout: float | None = 30, cancel: Event | None = None
) -> str:
    """Run an offline speech operation and terminate it on Ctrl+C."""
    command = [
        str(_POWERSHELL), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
        "[Console]::InputEncoding = [Text.Encoding]::UTF8; "
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.Speech; "
        + script,
    ]
    try:
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
        ) as process:
            try:
                if cancel is None:
                    output, errors = process.communicate(text, timeout=timeout)
                else:
                    deadline = None if timeout is None else time.monotonic() + timeout
                    first_input = text
                    while not cancel.is_set():
                        remaining = 0.25 if deadline is None else deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(command, timeout)
                        try:
                            output, errors = process.communicate(first_input, timeout=min(0.25, remaining))
                            break
                        except subprocess.TimeoutExpired:
                            first_input = None
                    else:
                        process.kill()
                        process.communicate()
                        return ""
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                process.kill()
                process.communicate()
                raise
            if process.returncode:
                raise VoiceError(errors.strip() or "Windows speech operation failed.")
            return output.removeprefix("\ufeff").strip()
    except subprocess.TimeoutExpired as exc:
        raise VoiceError("Windows speech operation timed out.") from exc
    except OSError as exc:
        raise VoiceError(f"Windows speech unavailable. {exc}") from exc
