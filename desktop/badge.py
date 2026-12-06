"""An always-on-top Windows desktop button for LEO."""

import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QPoint, QSettings, QStandardPaths, Qt, QProcess
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QAbstractButton, QApplication, QMenu, QMessageBox

PROJECT = Path(__file__).resolve().parents[1]
ARTWORK = Path(__file__).with_name("leo-hud.png")
BADGE_SIZE = 62
MARGIN = 18


class LeoBadge(QAbstractButton):
    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("LEO Desktop Badge")
        self.setAccessibleName("Open LEO")
        self.setToolTip("LEO • Click to open • Drag to move")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(BADGE_SIZE, BADGE_SIZE)
        self.setMask(QRegion(0, 0, BADGE_SIZE, BADGE_SIZE, QRegion.RegionType.Ellipse))
        self.artwork = QPixmap(str(ARTWORK))
        self.setWindowIcon(QIcon(self.artwork))
        self.settings = QSettings("LEO", "DesktopBadge")
        self.press_position = None
        self.dragged = False
        self.clicked.connect(self.open_leo)

        screen = QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        default = QPoint(bounds.right() - BADGE_SIZE - MARGIN, bounds.bottom() - BADGE_SIZE - MARGIN)
        self.move(self.on_screen(self.settings.value("position", default, QPoint)))

    def on_screen(self, position: QPoint) -> QPoint:
        screen = QApplication.screenAt(position + QPoint(BADGE_SIZE // 2, BADGE_SIZE // 2))
        bounds = (screen or QApplication.primaryScreen()).availableGeometry()
        return QPoint(
            min(max(position.x(), bounds.left()), bounds.right() - BADGE_SIZE + 1),
            min(max(position.y(), bounds.top()), bounds.bottom() - BADGE_SIZE + 1),
        )

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if self.artwork.isNull():
                painter.setBrush(QColor("#101527"))
                painter.setPen(QPen(QColor("#72e6f6"), 1.6))
                painter.drawEllipse(self.rect().adjusted(2, 2, -2, -2))
                painter.setPen(QColor("#f4f7ff"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "LEO")
            else:
                painter.drawPixmap(self.rect(), self.artwork)
            if self.hasFocus():
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#f4f7ff"), 1, Qt.PenStyle.DotLine))
                painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_position = event.globalPosition().toPoint()
            self.drag_offset = self.press_position - self.pos()
            self.dragged = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.press_position is not None and event.buttons() & Qt.MouseButton.LeftButton:
            current = event.globalPosition().toPoint()
            if self.dragged or (current - self.press_position).manhattanLength() >= QApplication.startDragDistance():
                self.dragged = True
                self.move(self.on_screen(current - self.drag_offset))
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_position = None
            if self.dragged:
                self.setDown(False)
                self.settings.setValue("position", self.pos())
                self.dragged = False
                return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("Open LEO", self.open_leo)
        menu.addAction("Hide until next sign-in", self.close)
        menu.exec(event.globalPos())

    def open_leo(self):
        started, _ = QProcess.startDetached(sys.executable, ["-m", "desktop.app"], str(PROJECT))
        if not started:
            QMessageBox.warning(self, "LEO", "Could not open the LEO desktop app.")


def main():
    app = QApplication([sys.argv[0]])
    app.setApplicationName("LEO Desktop Badge")
    directory = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    directory.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(directory / "badge.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return 0
    badge = LeoBadge()
    badge.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
