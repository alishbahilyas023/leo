"""LEO's home screen and local system readings."""

from collections import deque
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from desktop.activity import activity_directory, is_leo_active, pulse_active
from desktop.brain import BrainDisplay
from desktop.updates import Feed


def _label(text, style):
    result = QLabel(text, objectName=style)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    return result


class History(QWidget):
    """Plot the last minute of real system readings."""

    def __init__(self):
        super().__init__()
        self.values = deque(maxlen=40)
        self.setFixedHeight(26)

    def append(self, percent):
        self.values.append(percent)
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor("#143948"))
            for y in (1, 13, 25):
                p.drawLine(0, y, self.width(), y)
            path = QPainterPath()
            for i, value in enumerate(reversed(self.values)):
                x = (self.width()-2)*(1-i/39)
                y = 25-.24*value
                if i == 0:
                    path.moveTo(x, y)
                    p.setPen(QPen(QColor("#a4ffff"), 4))
                    p.drawPoint(round(x), round(y))
                else:
                    path.lineTo(x, y)
            p.setPen(QPen(QColor("#45ebff"), 1.6))
            p.drawPath(path)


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
        layout.setSpacing(7)

        header = QHBoxLayout()
        header.addWidget(QLabel("COMMAND CENTER", objectName="dashboardTitle"))
        header.addStretch()
        self.clock = _label("", "hudClock")
        self.clock.setWordWrap(False)
        header.addWidget(self.clock)
        layout.addLayout(header)
        self.main_grid = QGridLayout()
        self.main_grid.setSpacing(14)
        self.hero = self._hero()
        self.health = self._health()
        layout.addLayout(self.main_grid)

        toolbar = QHBoxLayout()
        toolbar.addWidget(_label("Updates", "section"))
        toolbar.addStretch()
        toolbar.addWidget(_label("Auto-refresh  /  2 min", "dashboardCopy"))
        refresh = QPushButton("Refresh", objectName="dashboardLink")
        refresh.clicked.connect(self.refresh_feeds)
        toolbar.addWidget(refresh)
        layout.addLayout(toolbar)
        self.feeds = (
            Feed("gmail-read", "GMAIL  /  UNREAD", lambda: owner._page(2)),
            Feed("github-notifications", "GITHUB  /  ALERTS", lambda: owner._page(2)),
        )
        self.feed_grid = QGridLayout()
        self.feed_grid.setSpacing(12)
        layout.addLayout(self.feed_grid)
        self.poll = QTimer(self, interval=120000)
        self.poll.timeout.connect(self.refresh_feeds)
        self.shortcuts = QGridLayout()
        self.shortcuts.setSpacing(12)
        self.cards = (
            self._card("Computer control", "Inspect a window, point to controls, or run a command.",
                       lambda: owner.open_page(owner.computer_control)),
            self._card("Memory", "Review saved preferences and conversations.",
                       lambda: owner._page(1)),
            self._card("Integrations", "Open tools for GitHub and Gmail.",
                       lambda: owner._page(2)),
        )
        layout.addLayout(self.shortcuts)
        layout.addStretch()
        self.stacked = None
        self._arrange(False)

    def _hero(self):
        panel = QFrame(objectName="dashboardHero")
        copy = QVBoxLayout(panel)
        copy.setContentsMargins(16, 10, 16, 10)
        copy.setSpacing(6)
        self.signal = _label("LEO  /  STANDBY", "dashboardKicker")
        copy.addWidget(self.signal, alignment=Qt.AlignmentFlag.AlignCenter)
        self.emblem = BrainDisplay()
        copy.addWidget(self.emblem)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.setSpacing(8)
        self.chat = QPushButton("Open local chat", objectName="primary")
        self.chat.clicked.connect(self.owner.open_workspace)
        self.voice = QPushButton("Hold to talk")
        self.voice.setAccessibleName("Microphone, hold to talk from Dashboard")
        self.voice.pressed.connect(self.owner._start_record)
        self.voice.pressed.connect(self._sync_activity)
        self.voice.released.connect(self._finish_recording)
        actions.addWidget(self.chat)
        actions.addWidget(self.voice)
        actions.addStretch()
        copy.addLayout(actions)
        return panel

    def _finish_recording(self):
        self.owner._release_record()
        if self.owner.kind == "record":
            self.owner._page(0)

    def _health(self):
        panel = QFrame(objectName="dashboardPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 17, 18, 16)
        layout.setSpacing(7)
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
            history = History()
            layout.addWidget(history)
            self.meters.append((bar, value, history))
        layout.addStretch()
        layout.addWidget(_label("WHATSAPP", "dashboardKicker"))
        self.whatsapp = _label("", "dashboardCopy")
        layout.addWidget(self.whatsapp)
        layout.addWidget(_label("ASSISTANT", "dashboardKicker"))
        self.activity = _label("No active requests", "dashboardCopy")
        layout.addWidget(self.activity)
        return panel

    def _card(self, title, description, callback):
        panel = QFrame()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        button = QPushButton(title, objectName="dashboardLink")
        button.setToolTip(description)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return panel

    def _arrange(self, stacked):
        if self.stacked == stacked:
            return
        self.stacked = stacked
        self.main_grid.addWidget(self.hero, 0, 0)
        self.main_grid.addWidget(self.health, 1 if stacked else 0, 0 if stacked else 1)
        self.main_grid.setColumnStretch(0, 3)
        self.main_grid.setColumnStretch(1, 0 if stacked else 1)
        for index, feed in enumerate(self.feeds):
            self.feed_grid.addWidget(feed, index if stacked else 0, 0 if stacked else index)
            self.feed_grid.setColumnStretch(index, 0 if stacked else 1)
        for index, card in enumerate(self.cards):
            self.shortcuts.addWidget(card, index if stacked else 0, 0 if stacked else index)
            self.shortcuts.setColumnStretch(index, 0 if stacked else 1)

    def resizeEvent(self, event):
        width = event.size().width()
        self._arrange(width < 775)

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
        self._refresh()
        self.refresh_feeds()
        self.poll.start()
        self.samples.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.poll.stop()
        self.samples.stop()
        self.emblem.set_active(False)
        super().hideEvent(event)

    def refresh_feeds(self):
        for feed in self.feeds:
            feed.refresh()

    def _refresh(self):
        self.clock.setText(datetime.now().strftime("%a  %d %b   /   %H:%M:%S").upper())
        active = pulse_active(self.activity_path, "whatsapp.pulse")
        self.whatsapp.setText("Handling a request" if active else "No recent activity")
        if self.sampler is not None:
            try:
                readings = self.sampler.cpu_percent(interval=None), self.sampler.virtual_memory().percent
            except (OSError, self.sampler.Error):
                readings = ()
            if readings:
                self.emblem.readings = tuple(round(v) for v in readings)
            for (bar, value, history), percent in zip(self.meters, readings):
                history.append(percent)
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
        elif owner.browser_automation.worker is not None:
            status = "Browser automation running"
        elif owner.worker is not None:
            status = owner.status.text()
        elif is_leo_active(self.activity_path):
            status = "LEO is handling a request"
        else:
            status = "No active requests"
        self.activity.setText(status)
        busy = status != "No active requests"
        self.emblem.set_active(busy and self.isVisible())
        mode = "LISTENING" if owner.kind == "record" and owner.worker else "ACTIVE" if busy else "STANDBY"
        self.signal.setText(f"LEO  /  {mode}")
