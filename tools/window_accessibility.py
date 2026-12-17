"""Bounded Windows UI Automation for an explicitly selected app window."""

import ctypes
import os
import sys
from ctypes import wintypes
from dataclasses import dataclass, field
from time import monotonic

from security.permissions import ToolError


@dataclass(frozen=True)
class Control:
    identity: tuple
    name: str
    kind: str
    box: tuple
    actions: tuple[str, ...] = field(default=(), compare=False)


def supported_actions(element, api) -> tuple[str, ...]:
    actions = []
    if any(element.GetCurrentPropertyValue(prop) for prop in (
        api.UIA_IsInvokePatternAvailablePropertyId, api.UIA_IsSelectionItemPatternAvailablePropertyId,
        api.UIA_IsTogglePatternAvailablePropertyId,
    )):
        actions.append("click")
    if (element.CurrentControlType == api.UIA_EditControlTypeId
            and element.GetCurrentPropertyValue(api.UIA_IsValuePatternAvailablePropertyId)):
        value = element.GetCurrentPattern(api.UIA_ValuePatternId).QueryInterface(api.IUIAutomationValuePattern)
        if not value.CurrentIsReadOnly:
            actions.append("type")
    if element.GetCurrentPropertyValue(api.UIA_IsScrollPatternAvailablePropertyId):
        scroll = element.GetCurrentPattern(api.UIA_ScrollPatternId).QueryInterface(api.IUIAutomationScrollPattern)
        if scroll.CurrentVerticallyScrollable:
            actions.extend(("up", "down"))
    return tuple(actions)


def foreground_window():
    """Capture the current external window before LEO takes focus."""
    if sys.platform != "win32":
        return None
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    handle = user.GetForegroundWindow()
    if handle:
        return next((window for window in windows() if window[0] == handle), None)
    return None


def windows():
    user = ctypes.windll.user32
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = callback, wintypes.LPARAM
    user.GetWindowThreadProcessId.argtypes = wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
    user.IsWindowVisible.argtypes = (wintypes.HWND,)
    user.GetWindowTextW.argtypes = wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
    result = []

    @callback
    def collect(hwnd, _):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        title = ctypes.create_unicode_buffer(512)
        if pid.value != os.getpid() and user.IsWindowVisible(hwnd):
            user.GetWindowTextW(hwnd, title, len(title))
            if title.value:
                result.append((hwnd, pid.value, title.value))
        return True

    user.EnumWindows(collect, 0)
    return result


def run(window, operation, expected, value, stop):
    if stop.is_set():
        return None
    try:
        import comtypes
        from comtypes.client import CreateObject, GetModule
    except ImportError as exc:
        raise ToolError("Install requirements-desktop.txt to use Windows app controls.") from exc

    comtypes.CoInitialize()
    try:
        api = GetModule("UIAutomationCore.dll")
        automation = CreateObject(api.CUIAutomation, interface=api.IUIAutomation)
        if window not in windows():
            raise ToolError("The selected window changed. Select it again.")
        if operation == "focus":
            user = ctypes.windll.user32
            user.GetForegroundWindow.restype = wintypes.HWND
            user.SetForegroundWindow.argtypes = (wintypes.HWND,)
            user.ShowWindowAsync.argtypes = (wintypes.HWND, ctypes.c_int)
            user.IsIconic.argtypes = (wintypes.HWND,)
            if not stop.is_set():
                if user.IsIconic(window[0]):
                    user.ShowWindowAsync(window[0], 9)
                user.SetForegroundWindow(window[0])
            if user.GetForegroundWindow() != window[0]:
                raise ToolError("Windows did not bring the selected window forward.")
            return "Window focused."
        root = automation.ElementFromHandle(window[0])
        walker = automation.ControlViewWalker
        pending = [root]
        controls = []
        deadline = monotonic() + 3
        for _ in range(250):
            if not pending or stop.is_set() or monotonic() > deadline:
                break
            element = pending.pop()
            if element != root:
                sibling = walker.GetNextSiblingElement(element)
                if sibling:
                    pending.append(sibling)
            child = walker.GetFirstChildElement(element)
            if child:
                pending.append(child)
            if element.CurrentIsPassword or element.CurrentIsOffscreen or not element.CurrentIsEnabled:
                continue
            name = element.CurrentName or element.CurrentAutomationId or ""
            if not name or element.CurrentProcessId == os.getpid():
                continue
            bounds = element.CurrentBoundingRectangle
            actions = supported_actions(element, api) if operation == "discover" else ()
            if operation == "discover" and not actions:
                continue
            control = Control(tuple(element.GetRuntimeId()), name[:160], element.CurrentLocalizedControlType,
                              (bounds.left, bounds.top, bounds.right, bounds.bottom), actions)
            controls.append(control)
            if operation in {"inspect", "discover"} or control != expected:
                continue
            if stop.is_set():
                return None
            if window not in windows():
                raise ToolError("The selected window changed during inspection.")
            if operation == "point":
                return control.box
            if operation == "click":
                for property_id, pattern_id, interface, method in (
                    (api.UIA_IsInvokePatternAvailablePropertyId, api.UIA_InvokePatternId, api.IUIAutomationInvokePattern, "Invoke"),
                    (api.UIA_IsSelectionItemPatternAvailablePropertyId, api.UIA_SelectionItemPatternId, api.IUIAutomationSelectionItemPattern, "Select"),
                    (api.UIA_IsTogglePatternAvailablePropertyId, api.UIA_TogglePatternId, api.IUIAutomationTogglePattern, "Toggle"),
                ):
                    if element.GetCurrentPropertyValue(property_id):
                        pattern = element.GetCurrentPattern(pattern_id).QueryInterface(interface)
                        if not stop.is_set():
                            getattr(pattern, method)()
                        return f"Windows accepted {method.lower()} on {control.name}."
                raise ToolError("The control no longer supports clicks or selection.")
            if operation == "type":
                if element.CurrentControlType != 50004 or element.CurrentIsPassword:
                    raise ToolError("Choose an editable text field. Password fields are excluded.")
                pattern = element.GetCurrentPattern(10002).QueryInterface(api.IUIAutomationValuePattern)
                if pattern.CurrentIsReadOnly:
                    raise ToolError("The selected field is read-only.")
                if not stop.is_set():
                    pattern.SetValue(value)
                if pattern.CurrentValue != value:
                    raise ToolError("The app did not report the requested text.")
                return "The app reported the requested text."
            if operation in {"up", "down"}:
                pattern = element.GetCurrentPattern(10004).QueryInterface(api.IUIAutomationScrollPattern)
                before = pattern.CurrentVerticalScrollPercent
                if not stop.is_set():
                    pattern.Scroll(2, 1 if operation == "up" else 4)
                if pattern.CurrentVerticalScrollPercent == before:
                    raise ToolError("The scroll position did not change.")
                return "The app reported a changed scroll position."
        if operation in {"inspect", "discover"}:
            return controls
        raise ToolError("The control changed or was unavailable. Inspect the window again.")
    except (comtypes.COMError, OSError, ValueError, AttributeError) as exc:
        raise ToolError("Windows accessibility could not complete this operation. The app or control may not support it.") from exc
    finally:
        comtypes.CoUninitialize()
