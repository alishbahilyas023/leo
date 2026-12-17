"""Register system-wide Windows shortcuts through Qt's event dispatcher."""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer

HOTKEY_ID = 0x4C45
WM_HOTKEY = 0x0312
MODIFIERS = 0x4003  # Alt, Ctrl and no auto-repeat
VK_F10 = 0x79
APP_HOTKEY_ID = 0x4C46
VK_F9 = 0x78


class StopShortcut(QAbstractNativeEventFilter):
    def __init__(self, app, callback, *, hotkey_id=HOTKEY_ID, key=VK_F10):
        super().__init__()
        self.app, self.callback, self.hotkey_id = app, callback, hotkey_id
        self.enabled = False
        if sys.platform == "win32" and app.platformName() == "windows":
            self.user = ctypes.WinDLL("user32")
            self.user.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
            self.user.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
            self.enabled = bool(self.user.RegisterHotKey(None, hotkey_id, MODIFIERS, key))
            if self.enabled:
                app.installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in {b"windows_dispatcher_MSG", b"windows_generic_MSG"} and int(message):
            event = wintypes.MSG.from_address(int(message))
            if event.message == WM_HOTKEY and event.wParam == self.hotkey_id:
                QTimer.singleShot(0, self.callback)
                return True, 0
        return False, 0

    def close(self):
        if self.enabled:
            self.app.removeNativeEventFilter(self)
            self.user.UnregisterHotKey(None, self.hotkey_id)
            self.enabled = False
