"""Launch the PySide6 LEO desktop application."""

import argparse
import sys
from pathlib import Path

from config import DEFAULT_MODEL
from llm.ollama_client import OllamaClient, OllamaError


def main(argv: list[str] | None = None) -> int:
    """Start the Qt window with the existing local Qwen client."""
    parser = argparse.ArgumentParser(description="Open the LEO desktop assistant.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="installed local Qwen tag")
    parser.add_argument("--active-window", type=int, nargs=2, metavar=("HANDLE", "PID"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        client = OllamaClient(args.model, keep_alive="5m")
        from PySide6.QtNetwork import QLocalServer
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        from desktop.logo import radar_logo
        from desktop.session import DesktopSession
        from desktop.stop_shortcut import APP_HOTKEY_ID, VK_F9, StopShortcut
        from desktop.window import LeoWindow
        from tools.window_accessibility import foreground_window, windows
    except ImportError:
        print("Install requirements-gui.txt in LEO's virtual environment.", file=sys.stderr)
        return 1
    except OllamaError as exc:
        parser.error(str(exc))
    application = QApplication([sys.argv[0]])
    application.setApplicationName("LEO")
    application.setWindowIcon(QIcon(radar_logo(256)))
    application.setStyle("Fusion")
    application.setStyleSheet(Path(__file__).with_name("theme.qss").read_text(encoding="utf-8"))
    window = LeoWindow(DesktopSession(client))

    # The badge can only request foregrounding, never send commands.
    activation = QLocalServer(window)
    activation.setSocketOptions(QLocalServer.UserAccessOption)

    def activate():
        while activation.hasPendingConnections():
            socket = activation.nextPendingConnection()
            socket.close()
            socket.deleteLater()
        window.reveal_dashboard()

    activation.newConnection.connect(activate)
    activation.listen("LeoDashboard-" + Path.home().name)

    def open_active_app(target):
        if window.closing or not window.computer_control.select_active_window(target):
            return
        window.open_page(window.computer_control)
        if window.isMinimized():
            window.showNormal()
        else:
            window.show()
        window.raise_()
        window.activateWindow()
        window.computer_control.prompt.setFocus()

    def stop():
        window.workspace.cancel()
        window.computer_control.cancel()
        window.browser_automation.cancel()

    shortcut = StopShortcut(application, stop)
    active_shortcut = StopShortcut(application, lambda: open_active_app(foreground_window()),
                                   hotkey_id=APP_HOTKEY_ID, key=VK_F9)
    window.workspace.stop.setToolTip("Esc or Ctrl+Alt+F10 to stop" if shortcut.enabled else "Esc to stop in Local chat")
    window.open_dashboard()
    window.show()
    from desktop.activity import activity_directory, pulse_active
    if pulse_active(activity_directory(), "dashboard.pulse"):
        window.reveal_dashboard()
    if args.active_window and sys.platform == "win32":
        identity = tuple(args.active_window)
        target = next((app for app in windows() if app[:2] == identity), None)
        if target:
            open_active_app(target)
        else:
            window.open_page(window.computer_control)
            window.computer_control.status.setText("The active window closed. Switch to an app and press Ctrl+Alt+F9 again.")
    try:
        return application.exec()
    finally:
        active_shortcut.close()
        shortcut.close()


if __name__ == "__main__":
    raise SystemExit(main())
