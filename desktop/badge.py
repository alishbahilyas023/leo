"""An always-on-top Windows desktop button for LEO."""

import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QPoint, QRectF, QSettings, QStandardPaths, Qt, QProcess
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QAbstractButton, QApplication, QMenu, QMessageBox

PROJECT = Path(__file__).resolve().parents[1]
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
            disc = QRectF(2, 2, 58, 58)
            fill = QLinearGradient(6, 8, 56, 60)
            fill.setColorAt(0, QColor("#293a64") if self.underMouse() else QColor("#1c2c4d"))
            fill.setColorAt(1, QColor("#101527"))
            rim = QLinearGradient(10, 10, 57, 59)
            rim.setColorAt(0, QColor("#72e6f6"))
            rim.setColorAt(1, QColor("#9e8dfa"))
            painter.setBrush(fill)
            painter.setPen(QPen(QBrush(rim), 2.5 if self.hasFocus() else 1.6))
            painter.drawEllipse(disc)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#78e6f6"))
            painter.drawEllipse(QRectF(28, 13, 6, 6))
            lettering = QPainterPath()
            lettering.moveTo(16, 25)
            lettering.lineTo(16, 38)
            lettering.lineTo(23, 38)
            lettering.moveTo(34, 25)
            lettering.lineTo(27, 25)
            lettering.lineTo(27, 38)
            lettering.lineTo(34, 38)
            lettering.moveTo(27, 31.5)
            lettering.lineTo(33, 31.5)
            lettering.addRoundedRect(QRectF(38, 25, 9, 13), 4.5, 4.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#f4f7ff"), 2.2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(lettering)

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
