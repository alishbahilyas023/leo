"""Operate on a uniquely identified Windows desktop window or Settings page."""

import ctypes
import os
import sys
from contextlib import contextmanager
from ctypes import wintypes
from time import monotonic, sleep

from security.permissions import ToolError

SETTINGS = {
    "display": "ms-settings:display",
    "sound": "ms-settings:sound",
    "wifi": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth",
}


@contextmanager
def speaker_volume():
    if sys.platform != "win32":
        raise ToolError("Windows speaker volume is available on Windows.")
    try:
        from comtypes import COMError, CoInitialize, CoUninitialize
        from pycaw.pycaw import AudioUtilities
    except ImportError as exc:
        raise ToolError("Install requirements-automation.txt for Windows speaker volume.") from exc
    try:
        CoInitialize()
        try:
            device = AudioUtilities.GetSpeakers()
            if device is None:
                raise ToolError("Windows has no default speaker device.")
            yield device.EndpointVolume
        finally:
            CoUninitialize()
    except COMError as exc:
        raise ToolError("Windows could not access the default speaker volume.") from exc


def system_volume(percent: int | None = None) -> str:
    with speaker_volume() as volume:
        if percent is not None:
            volume.SetMasterVolumeLevelScalar(percent / 100, None)
        measured = round(volume.GetMasterVolumeLevelScalar() * 100)
        if percent is not None and abs(measured - percent) > 1:
            raise ToolError(f"Windows reported {measured}% after the volume change request.")
        muted = bool(volume.GetMute())
    return f"Windows speaker volume is {measured}%." + (" The speaker is muted." if muted else "")


def open_settings(args):
    page = args["page"].strip().casefold()
    if sys.platform != "win32" or page not in SETTINGS:
        raise ToolError("Choose Windows display, sound, WiFi, or Bluetooth settings.")
    os.startfile(SETTINGS[page])
    return f"Requested Windows {page} Settings."


def control_window(operation: str, args):
    if sys.platform != "win32":
        raise ToolError("Window controls require Windows.")
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    for name in ("GetWindowTextLengthW", "IsWindowVisible", "IsIconic", "IsZoomed", "SetForegroundWindow"):
        getattr(user, name).argtypes = (wintypes.HWND,)
    user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user.ShowWindowAsync.argtypes = (wintypes.HWND, ctypes.c_int)
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = (callback, wintypes.LPARAM)
    wanted = args["title"].strip().casefold()
    exact, partial = [], []

    @callback
    def find(hwnd, _):
        length = user.GetWindowTextLengthW(hwnd)
        if length and user.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(length + 1)
            user.GetWindowTextW(hwnd, title, len(title))
            normalized = title.value.casefold()
            if normalized == wanted:
                exact.append(hwnd)
            elif wanted in normalized:
                partial.append(hwnd)
        return True

    if not user.EnumWindows(find, 0):
        raise ToolError("Windows could not enumerate the desktop windows.")
    matches = exact or partial
    if len(matches) != 1:
        raise ToolError("Give a window title that matches exactly one open window.")
    hwnd = matches[0]
    if operation == "focus":
        if user.IsIconic(hwnd):
            user.ShowWindowAsync(hwnd, 9)
        user.SetForegroundWindow(hwnd)
        verified = lambda: user.GetForegroundWindow() == hwnd
    else:
        user.ShowWindowAsync(hwnd, 6 if operation == "minimize" else 3)
        check = user.IsIconic if operation == "minimize" else user.IsZoomed
        verified = lambda: check(hwnd)
    deadline = monotonic() + 0.7
    while monotonic() < deadline:
        if verified():
            return f"Window { {'focus': 'focused', 'minimize': 'minimized', 'maximize': 'maximized'}[operation]}."
        sleep(0.05)
    raise ToolError(f"Windows did not verify the {operation} request.")
