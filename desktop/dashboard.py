"""LEO's home screen and local system readings."""

from time import monotonic
from pathlib import Path
from email.utils import parseaddr

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QInputDialog, QCheckBox
from desktop.inbox import previews
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QComboBox
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from desktop.activity import activity_directory, is_leo_active, pulse_active
from desktop.brain import BrainDisplay
from desktop.updates import Feed
from desktop.telemetry import Trend, rates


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
        layout.setSpacing(7)

        header = QHBoxLayout()
        header.addWidget(QLabel("COMMAND CENTER", objectName="dashboardTitle"))
        header.addStretch()
        jump = QPushButton("Briefing", objectName="dashboardLink")
        jump.clicked.connect(lambda: owner.dashboard_page.verticalScrollBar().setValue(self.feeds[0].y()-50))
        header.addWidget(jump)
        self.clock = _label("", "hudClock")
        self.clock.setWordWrap(False)
        header.addWidget(self.clock)
        layout.addLayout(header)
        self.main_grid = QGridLayout()
        self.main_grid.setSpacing(14)
        self.hero = self._hero()
        self.health = self._health()
        layout.addLayout(self.main_grid)

        self.previous_io = None
        self.charts = (Trend(), Trend(network=True))
        trend_header = QHBoxLayout()
        trend_header.addWidget(_label("System & network", "section"))
        trend_header.addStretch()
        self.range_box = QComboBox()
        self.range_box.setAccessibleName("Chart time range")
        self.range_box.addItems(["Last minute", "Last 5 minutes"])
        self.range_box.currentIndexChanged.connect(self.change_range)
        trend_header.addWidget(self.range_box)
        self.chart_grid = QGridLayout()

        toolbar = QHBoxLayout()
        toolbar.addWidget(_label("Updates", "section"))
        toolbar.addStretch()
        toolbar.addWidget(_label("Auto-refresh  /  2 min", "dashboardCopy"))
        refresh = QPushButton("Refresh", objectName="dashboardLink")
        refresh.clicked.connect(self.refresh_feeds)
        toolbar.addWidget(refresh)
        layout.addLayout(toolbar)
        self.feeds = (
            Feed("gmail-read", "GMAIL  /  UNREAD", self.mail_menu),
            Feed("github-notifications", "GITHUB  /  ALERTS", lambda: owner._page(2)),
        )
        self.mail_ids = ()
        self.mail_rows = []
        self.seen_mail = set()
        self.announcements = []
        self.announce = QCheckBox("Speak mail")
        prefs = QSettings("LEO", "Dashboard")
        self.announce.setChecked(prefs.value("announce", True, type=bool))
        self.announce.toggled.connect(lambda on: prefs.setValue("announce", on))
        self.announce.setToolTip("Read newly seen senders and subjects aloud on this computer")
        toolbar.insertWidget(2, self.announce)
        self.feeds[0].received.connect(self.receive_mail)
        self.feeds[0].open_button.setText("Read, reply or compose")
        self.feeds[0].setMinimumHeight(165)
        self.wa = Feed("whatsapp", "WHATSAPP", self.open_whatsapp)
        self.wa.open_button.setText("Open WhatsApp")
        self.projects = Feed("projects", "PROJECTS", self.project_menu)
        self.projects.open_button.setText("Set project status")
        self.project_rows = {}
        self.projects.body.setPlainText("Waiting for local Codex activity…")
        self.linkedin = Feed("linkedin", "LINKEDIN", self.linkedin_menu)
        self.linkedin.open_button.setText("Viewers, notifications & jobs")
        self.linkedin.body.setPlainText("Open your signed-in LinkedIn pages to review profile views, alerts and jobs. Private data is not synced.")
        self.profile = Feed("github", "GITHUB  /  PROFILE", lambda: owner._page(2))
        self.codex = Feed("codex", "CODEX  /  USAGE", self.refresh_codex)
        self.codex.open_button.setText("Refresh Codex & projects")
        self.codex.received.connect(self.receive_projects)
        self.panels = (self.feeds[0], self.wa, self.projects, self.linkedin, self.profile, self.codex, self.feeds[1])
        self.feed_grid = QGridLayout()
        self.feed_grid.setSpacing(12)
        layout.addLayout(self.feed_grid)
        layout.addLayout(trend_header)
        layout.addLayout(self.chart_grid)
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
        for name in ("CPU load", "Memory use", "System disk"):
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
        for index, chart in enumerate(self.charts):
            self.chart_grid.addWidget(chart, index if stacked else 0, 0 if stacked else index)
            self.chart_grid.setColumnStretch(index, 0 if stacked else 1)
        for index, feed in enumerate(self.panels):
            span = 2 if not stacked and index == len(self.panels)-1 else 1
            self.feed_grid.addWidget(feed, index if stacked else index//2, 0 if stacked else index%2, 1, span)
        self.feed_grid.setColumnStretch(0, 1)
        self.feed_grid.setColumnStretch(1, 0 if stacked else 1)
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
        self.previous_io = None
        self.poll.stop()
        self.samples.stop()
        self.emblem.set_active(False)
        super().hideEvent(event)

    def change_range(self, index):
        for chart in self.charts:
            chart.seconds = (60, 300)[index]
            chart.update()

    def refresh_feeds(self):
        for feed in (*self.feeds, self.profile, self.codex):
            feed.refresh()

    def refresh_codex(self):
        self.codex.refresh()

    def receive_projects(self, rows):
        self.project_rows = rows
        self.projects.state.setText(f"{len(rows)} FOLDERS")
        settings = QSettings("LEO", "ProjectStatus")
        lines = []
        for path, row in rows.items():
            state = "Running" if row["running"] else settings.value(path, "No active task reported")
            label = Path(path).name
            if sum(Path(other).name == label for other in rows) > 1:
                label = str(Path(path).parent.name) + "/" + label
            lines.append(f"{label}  /  {state}\n{row['detail']}")
        self.projects.body.setPlainText("\n\n".join(lines) or "No recent projects reported.")

    def project_menu(self):
        folder, ok = QInputDialog.getItem(self, "Projects", "Project folder", list(self.project_rows), 0, False)
        if ok and folder:
            status, ok = QInputDialog.getItem(self, "Project status", folder,
                ["In progress", "Completed", "Paused", "No active task reported"], 0, False)
            if ok:
                QSettings("LEO", "ProjectStatus").setValue(folder, status)
                self.receive_projects(self.project_rows)

    def receive_mail(self, rows):
        initial = not getattr(self, "mail_loaded", False)
        self.mail_loaded = True
        self.mail_rows = rows
        self.mail_ids = tuple(row[0] for row in rows)
        for number, (identifier, sender, subject, _) in enumerate(rows, 1):
            if identifier not in self.seen_mail and self.announce.isChecked():
                name, address = parseaddr(sender)
                kind = "New unread" if not initial else "Unread"
                self.announcements.append(f"{kind} email {number} from {(name or address)[:60]}. {subject[:110]}.")
            self.seen_mail.add(identifier)

    def mail_menu(self):
        choices = ["Compose new email"] + [f"{i}. {row[2][:70]}" for i,row in enumerate(self.mail_rows, 1)]
        rows = list(self.mail_rows)
        choice, ok = QInputDialog.getItem(self, "Mail", "Choose a message", choices, 0, False)
        if not ok:
            return
        index = choices.index(choice)
        if index:
            identifier = rows[index-1][0]
            action, ok = QInputDialog.getItem(self, "Mail", choice, ["Read", "Reply"], 0, False)
            if not ok:
                return
            if action == "Read":
                self.owner.mail_command("read " + identifier)
                return
            prefix = "draft " + identifier + " "
        else:
            recipient, ok = QInputDialog.getText(self, "New email", "Email address or recent sender name")
            if not ok or not recipient.strip() or "|" in recipient:
                return
            prefix = "compose " + recipient.strip() + " | AUTO | "
        words, ok = QInputDialog.getMultiLineText(self, "Draft for review", "What should the email say?")
        if ok and words.strip():
            self.owner.mail_command(prefix + words.strip())

    def open_whatsapp(self):
        import webbrowser
        webbrowser.open("https://web.whatsapp.com/")

    def linkedin_menu(self):
        import webbrowser
        from urllib.parse import urlencode
        pages = {"Profile viewers": "me/profile-views/", "Notifications": "notifications/", "Find jobs": "jobs/search/"}
        choice, ok = QInputDialog.getItem(self, "LinkedIn", "Open signed-in page", list(pages), 0, False)
        if not ok:
            return
        path = pages[choice]
        if choice == "Find jobs":
            query, ok = QInputDialog.getText(self, "Jobs", "Role or field")
            if not ok or not query.strip():
                return
            location, ok = QInputDialog.getText(self, "Jobs", "Location (optional)")
            if not ok:
                return
            path += "?" + urlencode(dict(sortBy="DD", keywords=query, location=location))
        webbrowser.open("https://www.linkedin.com/" + path)

    def _refresh(self):
        self.clock.setText(datetime.now().strftime("%a  %d %b   /   %H:%M:%S").upper())
        if self.activity_path:
            text = previews()
            if self.wa.body.toPlainText() != text:
                self.wa.body.setPlainText(text)
        idle_wake = self.owner.kind == "wake" and self.owner.status.text() == "Listening for “Hey LEO”"
        if self.announcements and (self.owner.worker is None or idle_wake):
            if self.announce.isChecked():
                self.owner.announce_mail(" ".join(self.announcements) + " Say reply to email number one, followed by your instructions, to draft a reply.")
            self.announcements.clear()
        active = pulse_active(self.activity_path, "whatsapp.pulse")
        self.whatsapp.setText("Handling a request" if active else "No recent activity")
        if self.sampler is not None:
            try:
                readings = self.sampler.cpu_percent(interval=None), self.sampler.virtual_memory().percent
            except (OSError, self.sampler.Error):
                readings = ()
            self.emblem.readings = tuple(round(v) for v in readings) if readings else (None, None)
            self.charts[0].record(readings or None)
            try:
                import os
                disk = self.sampler.disk_usage(os.environ.get("SystemDrive", "") + "/").percent
            except (OSError, self.sampler.Error):
                disk = None
            for (bar, value), percent in zip(self.meters, (*self.emblem.readings, disk)):
                bar.setValue(round(percent or 0))
                value.setText(f"{percent:.0f}%" if percent is not None else "—")
            try:
                io = self.sampler.net_io_counters()
            except (OSError, self.sampler.Error):
                io = None
            current = (monotonic(), io.bytes_recv, io.bytes_sent) if io else None
            self.charts[1].record(rates(self.previous_io, current) if current else None)
            self.previous_io = current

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
