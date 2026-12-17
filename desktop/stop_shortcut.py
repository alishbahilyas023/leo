"""Register a system-wide Windows shortcut for stopping local chat."""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer

HOTKEY_ID = 0x4C45
WM_HOTKEY = 0x0312
MODIFIERS = 0x4003  # Alt, Ctrl and no auto-repeat
VK_F10 = 0x79


class StopShortcut(QAbstractNativeEventFilter):
    def __init__(self, app, cancel):
        super().__init__()
        self.app, self.cancel = app, cancel
        self.enabled = False
        if sys.platform == "win32" and app.platformName() == "windows":
            self.user = ctypes.WinDLL("user32")
            self.user.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
            self.user.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
            self.enabled = bool(self.user.RegisterHotKey(None, HOTKEY_ID, MODIFIERS, VK_F10))
            if self.enabled:
                app.installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in {b"windows_dispatcher_MSG", b"windows_generic_MSG"} and int(message):
            event = wintypes.MSG.from_address(int(message))
            if event.message == WM_HOTKEY and event.wParam == HOTKEY_ID:
                QTimer.singleShot(0, self.cancel)
                return True, 0
        return False, 0

    def close(self):
        if self.enabled:
            self.app.removeNativeEventFilter(self)
            self.user.UnregisterHotKey(None, HOTKEY_ID)
            self.enabled = False
