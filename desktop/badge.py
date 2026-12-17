"""An always-on-top Windows desktop button for LEO."""

import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QLockFile, QPoint, QProcess, QRectF, QSettings, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QAbstractButton, QApplication, QMenu, QMessageBox

from desktop.activity import activity_directory, is_leo_active
from desktop.stop_shortcut import APP_HOTKEY_ID, VK_F9, StopShortcut
from tools.window_accessibility import foreground_window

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
        if not self.artwork.isNull():
            self.artwork = self.artwork.scaled(
                BADGE_SIZE * 2, BADGE_SIZE * 2, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self.angle = 0.0
        self.artwork_center = QPainterPath()
        self.artwork_center.addEllipse(QRectF(16.5, 16.5, 29, 29))
        self.artwork_rings = QPainterPath()
        self.artwork_rings.addRect(QRectF(self.rect()))
        self.artwork_rings = self.artwork_rings.subtracted(self.artwork_center)
        self.activity_path = activity_directory()
        self.spin_clock = QElapsedTimer()
        self.spin_timer = QTimer(self, interval=40)
        self.spin_timer.timeout.connect(self.spin_frame)
        self.activity_timer = QTimer(self, interval=180)
        self.activity_timer.timeout.connect(self.check_activity)
        self.activity_timer.start()
        self.settings = QSettings("LEO", "DesktopBadge")
        self.press_position = None
        self.dragged = False
        self.clicked.connect(self.open_leo)

        screen = QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        default = QPoint(bounds.right() - BADGE_SIZE - MARGIN, bounds.bottom() - BADGE_SIZE - MARGIN)
        self.move(self.on_screen(self.settings.value("position", default, QPoint)))

    def check_activity(self) -> None:
        active = is_leo_active(self.activity_path)
        if active and not self.spin_timer.isActive():
            self.spin_clock.start()
            self.spin_timer.start()
        elif not active and self.spin_timer.isActive():
            self.spin_timer.stop()
            self.angle = 0.0
            self.update()

    def spin_frame(self) -> None:
        self.angle = self.spin_clock.elapsed() % 3600 / 10
        self.update()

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
            elif not self.angle:
                painter.drawPixmap(self.rect(), self.artwork)
            else:
                painter.save()
                painter.setClipPath(self.artwork_center)
                painter.drawPixmap(self.rect(), self.artwork)
                painter.restore()
                painter.save()
                painter.setClipPath(self.artwork_rings)
                center = BADGE_SIZE / 2
                painter.translate(center, center)
                painter.rotate(self.angle)
                painter.translate(-center, -center)
                painter.drawPixmap(self.rect(), self.artwork)
                painter.restore()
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

    def open_active_app(self):
        window = foreground_window()
        if window:
            self.open_leo("--active-window", str(window[0]), str(window[1]))

    def open_leo(self, *args):
        options = [arg for arg in args if isinstance(arg, str)]
        started, _ = QProcess.startDetached(sys.executable, ["-m", "desktop.app", *options], str(PROJECT))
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
    shortcut = StopShortcut(app, badge.open_active_app, hotkey_id=APP_HOTKEY_ID, key=VK_F9)
    if shortcut.enabled:
        badge.setToolTip("LEO • Ctrl+Alt+F9 to ask about the active app • Drag to move")
    badge.show()
    try:
        return app.exec()
    finally:
        shortcut.close()


if __name__ == "__main__":
    raise SystemExit(main())
