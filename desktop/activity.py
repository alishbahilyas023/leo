"""Local activity pulses for the floating LEO badge."""

import os
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread
from time import time

PULSE_INTERVAL = 0.5
PULSE_LIFETIME = 1.5


def activity_directory() -> Path | None:
    root = os.environ.get("LOCALAPPDATA")
    return Path(root) / "LEO" / "activity" if root else None


def is_leo_active(directory: Path | None) -> bool:
    return any(pulse_active(directory, name) for name in ("desktop.pulse", "whatsapp.pulse"))


def pulse_active(directory: Path | None, name: str) -> bool:
    if directory is None:
        return False
    try:
        return 0 <= time() - (directory / name).stat().st_mtime < PULSE_LIFETIME
    except OSError:
        return False


@contextmanager
def desktop_activity():
    """Keep the pulse fresh during work, with a short visible tail on completion."""
    directory = activity_directory()
    if directory is None:
        yield
        return
    marker = directory / "desktop.pulse"

    def pulse():
        try:
            marker.touch()
        except OSError:
            pass

    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        yield
        return
    finished = Event()

    def refresh():
        while not finished.wait(PULSE_INTERVAL):
            pulse()

    pulse()
    worker = Thread(target=refresh, name="LEO activity", daemon=True)
    worker.start()
    try:
        yield
    finally:
        finished.set()
        pulse()
