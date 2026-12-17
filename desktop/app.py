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
    args = parser.parse_args(argv)
    try:
        client = OllamaClient(args.model)
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        from desktop.session import DesktopSession
        from desktop.stop_shortcut import StopShortcut
        from desktop.window import LeoWindow
    except ImportError:
        print("Install requirements-gui.txt in LEO's virtual environment.", file=sys.stderr)
        return 1
    except OllamaError as exc:
        parser.error(str(exc))
    application = QApplication([sys.argv[0]])
    application.setApplicationName("LEO")
    application.setWindowIcon(QIcon(str(Path(__file__).with_name("leo-hud.png"))))
    application.setStyle("Fusion")
    application.setStyleSheet(Path(__file__).with_name("theme.qss").read_text(encoding="utf-8"))
    window = LeoWindow(DesktopSession(client))
    def stop():
        window.workspace.cancel()
        window.computer_control.cancel()
        window.browser_automation.cancel()

    shortcut = StopShortcut(application, stop)
    window.workspace.stop.setToolTip("Esc or Ctrl+Alt+F10 to stop" if shortcut.enabled else "Esc to stop in Local chat")
    window.open_dashboard()
    window.show()
    try:
        return application.exec()
    finally:
        shortcut.close()


if __name__ == "__main__":
    raise SystemExit(main())
