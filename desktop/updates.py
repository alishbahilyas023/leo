"""Read-only notification previews. Background jobs never touch widgets."""

from datetime import datetime
from email.utils import parseaddr

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QTextEdit, QVBoxLayout

from integrations.credentials import load
from integrations.github.client import github_get
from integrations.gmail.client import access_token, list_messages


def fetch(account):
    token = load(account)
    if not token:
        return "NOT CONNECTED", "Open Integrations for setup instructions."
    if account == "gmail-read":
        rows = list_messages("is:unread", access_token(account))
        lines = []
        for _, sender, subject, _ in rows:
            name, address = parseaddr(sender)
            lines.append(f"{name or address or 'Unknown sender'}   /   {subject or '(No subject)'}")
    else:
        rows = github_get("/notifications?per_page=20", token=token)
        lines = [f"{r['repository']['full_name']}   /   {r['subject']['title']}" for r in rows]
    return f"{len(lines)} SHOWN  /  {datetime.now():%H:%M}", "\n".join(lines) or "No unread updates."


class Result(QObject):
    ready = Signal(str, str)


class Check(QRunnable):
    def __init__(self, account):
        super().__init__()
        self.account = account
        self.result = Result()

    def run(self):
        try:
            result = fetch(self.account)
        except Exception:
            # Never display raw provider errors or credentials in the dashboard.
            result = "UNAVAILABLE", "Check your connection and integration setup, then refresh."
        self.result.ready.emit(*result)


class Feed(QFrame):
    def __init__(self, account, title, open_page):
        super().__init__(objectName="dashboardPanel")
        self.setMaximumHeight(180)
        self.account = account
        self.pending = None
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 10, 14, 10)
        row = QHBoxLayout()
        row.addWidget(QLabel(title, objectName="dashboardKicker"))
        row.addStretch()
        self.state = QLabel(objectName="feedState")
        row.addWidget(self.state)
        box.addLayout(row)
        self.body = QTextEdit(readOnly=True, objectName="feedBody")
        self.body.setAccessibleName(title)
        self.body.setFixedHeight(86)
        box.addWidget(self.body)
        self.open_button = QPushButton("Open Integrations", objectName="dashboardLink")
        self.open_button.clicked.connect(open_page)
        box.addWidget(self.open_button)

    def refresh(self):
        if self.pending is not None:
            return
        self.state.setText("CHECKING")
        self.pending = Check(self.account)
        self.pending.result.ready.connect(self.display)
        QThreadPool.globalInstance().start(self.pending)

    @Slot(str, str)
    def display(self, status, text):
        self.pending = None
        self.state.setText(status)
        self.body.setPlainText(text)
