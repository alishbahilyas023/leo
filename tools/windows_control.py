"""Operate on a uniquely identified Windows desktop window or Settings page."""

import ctypes
import os
import re
import sys
from contextlib import contextmanager
from ctypes import wintypes
from time import monotonic, sleep

from security.permissions import ToolError
from tools.window_accessibility import windows

SETTINGS = {
    "display": "ms-settings:display",
    "sound": "ms-settings:sound",
    "wifi": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth",
}


def show_app_window(process_name: str) -> bool:
    """Find a visible window owned by the requested process and try to raise it."""
    if sys.platform != "win32":
        return False
    import psutil

    user = ctypes.windll.user32
    user.IsIconic.argtypes = user.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user.ShowWindowAsync.argtypes = wintypes.HWND, ctypes.c_int
    for handle, pid, _ in windows():
        try:
            matches = psutil.Process(pid).name().casefold() == process_name.casefold()
        except psutil.Error:
            continue
        if matches:
            if user.IsIconic(handle):
                user.ShowWindowAsync(handle, 9)  # SW_RESTORE
            user.SetForegroundWindow(handle)
            return True
    return False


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


def show_word_window(filename=None, *, timeout=0.0) -> bool:
    """Restore and raise the Word window displaying the requested document."""
    if sys.platform != "win32":
        return False
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    for name in ("GetWindowTextLengthW", "IsWindowVisible", "IsIconic", "SetForegroundWindow"):
        getattr(user, name).argtypes = (wintypes.HWND,)
    user.GetClassNameW.argtypes = user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user.ShowWindowAsync.argtypes = (wintypes.HWND, ctypes.c_int)
    user.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT)
    user.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    user.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user.WindowFromPoint.argtypes = (wintypes.POINT,)
    user.WindowFromPoint.restype = wintypes.HWND
    user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user.GetAncestor.restype = wintypes.HWND
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = (callback, wintypes.LPARAM)
    expected = {filename.name.casefold(), filename.stem.casefold()} if filename else None
    deadline = monotonic() + timeout
    while True:
        matches = []

        @callback
        def find(hwnd, _):
            class_name = ctypes.create_unicode_buffer(64)
            user.GetClassNameW(hwnd, class_name, len(class_name))
            if class_name.value != "OpusApp" or not user.IsWindowVisible(hwnd):
                return True
            caption = ctypes.create_unicode_buffer(user.GetWindowTextLengthW(hwnd) + 1)
            user.GetWindowTextW(hwnd, caption, len(caption))
            label = re.split(r"\s+(?:[-–—•]|\[)\s*", caption.value, maxsplit=1)[0].casefold()
            if caption.value and (expected is None or label in expected):
                matches.append(hwnd)
            return True

        user.EnumWindows(find, 0)
        if matches:
            hwnd = matches[0]
            if user.IsIconic(hwnd):
                user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
                sleep(0.1)
            user.SetForegroundWindow(hwnd)
            if window_covers_center(user, hwnd):
                return True
            # Promote and demote once to leave Word above ordinary windows without pinning it.
            flags = 0x0001 | 0x0002 | 0x0010 | 0x0040  # NOSIZE | NOMOVE | NOACTIVATE | SHOWWINDOW
            was_topmost = user.GetWindowLongW(hwnd, -20) & 0x00000008  # GWL_EXSTYLE, WS_EX_TOPMOST
            if not user.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags):  # HWND_TOPMOST
                return False
            if not was_topmost:
                user.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)  # HWND_NOTOPMOST
            return window_covers_center(user, hwnd)
        if monotonic() >= deadline:
            return False
        sleep(0.15)


def window_covers_center(user, hwnd) -> bool:
    """Check the visible window at Word's center, rather than trusting a launch result."""
    bounds = wintypes.RECT()
    if user.IsIconic(hwnd) or not user.GetWindowRect(hwnd, ctypes.byref(bounds)):
        return False
    center = wintypes.POINT((bounds.left + bounds.right) // 2, (bounds.top + bounds.bottom) // 2)
    hit = user.WindowFromPoint(center)
    return bool(hit and user.GetAncestor(hit, 2) == hwnd)  # GA_ROOT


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
