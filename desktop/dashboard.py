"""LEO's home screen and local system readings."""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from desktop.activity import activity_directory, is_leo_active


def _label(text, style):
    result = QLabel(text, objectName=style)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    return result


class Dashboard(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.activity_path = activity_directory()
        self.samples = QTimer(self, interval=1500)
        self.samples.timeout.connect(self._refresh)
        self.sampler = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 3, 6)
        layout.setSpacing(16)

        title = _label("Dashboard", "dashboardTitle")
        layout.addWidget(title)
        self.main_grid = QGridLayout()
        self.main_grid.setSpacing(14)
        self.hero = self._hero()
        self.health = self._health()
        layout.addLayout(self.main_grid)

        layout.addWidget(_label("Quick access", "section"))
        self.shortcuts = QGridLayout()
        self.shortcuts.setSpacing(12)
        self.cards = (
            self._card("Computer control", "Inspect a window, point to controls, or run a command.",
                       "Open controls", lambda: owner.open_page(owner.computer_control)),
            self._card("Memory", "Review saved preferences and conversations.",
                       "View memory", lambda: owner._page(1)),
            self._card("Integrations", "Open tools for GitHub and Gmail.",
                       "View integrations", lambda: owner._page(2)),
        )
        layout.addLayout(self.shortcuts)
        layout.addStretch()
        self.stacked = None
        self._arrange(False)

    def _hero(self):
        panel = QFrame(objectName="dashboardHero")
        panel.setMinimumHeight(218)
        row = QHBoxLayout(panel)
        row.setContentsMargins(21, 21, 16, 21)
        row.setSpacing(8)
        copy = QVBoxLayout()
        copy.setSpacing(9)
        copy.addWidget(_label("LOCAL ASSISTANT", "dashboardKicker"))
        copy.addWidget(_label("What can I help\nwith today?", "heroTitle"))
        copy.addWidget(_label("Start a local chat or speak a request.", "dashboardCopy"))
        copy.addStretch()

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.chat = QPushButton("Open local chat", objectName="primary")
        self.chat.clicked.connect(self.owner.open_workspace)
        self.voice = QPushButton("Hold to talk")
        self.voice.setAccessibleName("Microphone, hold to talk from Dashboard")
        self.voice.pressed.connect(self.owner._start_record)
        self.voice.released.connect(self._finish_recording)
        actions.addWidget(self.chat)
        actions.addWidget(self.voice)
        actions.addStretch()
        copy.addLayout(actions)
        row.addLayout(copy, 1)

        self.emblem = QLabel(objectName="dashboardEmblem")
        self.emblem.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.emblem.setFixedSize(154, 154)
        art = QPixmap(str(Path(__file__).with_name("leo-hud.png")))
        if not art.isNull():
            ratio = self.devicePixelRatioF()
            size = round(150 * ratio)
            art = art.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
            art.setDevicePixelRatio(ratio)
            self.emblem.setPixmap(art)
        else:
            self.emblem.setText("LEO")
        row.addWidget(self.emblem)
        return panel

    def _finish_recording(self):
        self.owner._release_record()
        if self.owner.kind == "record":
            self.owner._page(0)

    def _health(self):
        panel = QFrame(objectName="dashboardPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 17, 18, 16)
        layout.setSpacing(10)
        layout.addWidget(_label("SYSTEM HEALTH", "dashboardKicker"))
        self.meters = []
        for name in ("CPU load", "Memory use"):
            row = QHBoxLayout()
            row.addWidget(_label(name, "dashboardCopy"))
            row.addStretch()
            value = _label("—", "dashboardReading")
            row.addWidget(value)
            layout.addLayout(row)
            bar = QProgressBar(objectName="dashboardMeter")
            bar.setAccessibleName(name)
            bar.setTextVisible(False)
            layout.addWidget(bar)
            self.meters.append((bar, value))
        layout.addStretch()
        self.activity = _label("No active requests", "dashboardCopy")
        layout.addWidget(self.activity)
        return panel

    def _card(self, title, description, action, callback):
        panel = QFrame(objectName="dashboardPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 15, 16, 15)
        layout.setSpacing(7)
        layout.addWidget(_label(title, "dashboardCardTitle"))
        layout.addWidget(_label(description, "dashboardCopy"))
        layout.addStretch()
        button = QPushButton(action, objectName="dashboardLink")
        button.clicked.connect(callback)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        return panel

    def _arrange(self, stacked):
        if self.stacked == stacked:
            return
        self.stacked = stacked
        self.main_grid.addWidget(self.hero, 0, 0)
        self.main_grid.addWidget(self.health, 1 if stacked else 0, 0 if stacked else 1)
        self.main_grid.setColumnStretch(0, 2)
        self.main_grid.setColumnStretch(1, 0 if stacked else 1)
        for index, card in enumerate(self.cards):
            self.shortcuts.addWidget(card, index if stacked else 0, 0 if stacked else index)
            self.shortcuts.setColumnStretch(index, 0 if stacked else 1)

    def resizeEvent(self, event):
        width = event.size().width()
        self._arrange(width < 660)
        self.emblem.setVisible(width >= 480)
        super().resizeEvent(event)

    def showEvent(self, event):
        if self.sampler is None:
            try:
                import psutil
            except ImportError:
                pass
            else:
                self.sampler = psutil
                psutil.cpu_percent(interval=None)
        self._sync_activity()
        self.samples.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.samples.stop()
        super().hideEvent(event)

    def _refresh(self):
        if self.sampler is not None:
            try:
                readings = self.sampler.cpu_percent(interval=None), self.sampler.virtual_memory().percent
            except (OSError, self.sampler.Error):
                readings = ()
            for (bar, value), percent in zip(self.meters, readings):
                bar.setValue(round(percent))
                value.setText(f"{percent:.0f}%")

        self._sync_activity()

    def _sync_activity(self):
        owner = self.owner
        self.voice.setEnabled(owner.mic.isEnabled() and not owner.workspace.using_microphone)
        if owner.kind == "record" and owner.worker is not None:
            status = owner.status.text()
        elif owner.workspace.worker is not None:
            status = owner.workspace.status.text()
        elif owner.computer_control.worker is not None:
            status = owner.computer_control.status.text()
        elif owner.worker is not None:
            status = owner.status.text()
        elif is_leo_active(self.activity_path):
            status = "LEO is handling a request"
        else:
            status = "No active requests"
        self.activity.setText(status)
