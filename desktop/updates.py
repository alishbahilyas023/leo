"""Read-only notification previews. Background jobs never touch widgets."""

from datetime import datetime
from email.utils import parseaddr

from PySide6.QtCore import Qt, QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QTextEdit, QVBoxLayout

from integrations.credentials import load
from integrations.github.client import github_get
from integrations.gmail.client import access_token, list_messages


def fetch(account):
    if account == "codex":
        from desktop.codex_info import snapshot
        projects, usage = snapshot()
        return "CODEX", usage, projects
    if account == "github":
        token = load("github")
        if not token:
            return "NOT CONNECTED", "Connect with python -m integrations.setup github"
        profile = github_get("/user", token=token)
        repos = []
        for page in range(1, 11):
            batch = github_get(f"/user/repos?affiliation=owner&sort=updated&per_page=100&page={page}", token=token)
            repos.extend(batch)
            if len(batch) < 100:
                break
        total = profile.get("public_repos", 0)
        private = profile.get("owned_private_repos")
        counts = f"{total} public" if private is None else f"{total+private} owned ({private} private)"
        return "PROFILE", f"@{profile['login']} · {counts} · {len(repos)} listed · {profile['followers']} followers\n" + "\n".join(
            f"{r['name']}  /  {r.get('language') or '—'}  /  {r['updated_at'][:10]}" for r in repos)
    token = load(account)
    if not token:
        return "NOT CONNECTED", "Open Integrations for setup instructions."
    if account == "gmail-read":
        rows = list_messages("is:unread", access_token(account))
        lines = []
        for _, sender, subject, _ in rows:
            name, address = parseaddr(sender)
            lines.append(f"{len(lines)+1}. {name or address or 'Unknown sender'}   /   {subject or '(No subject)'}")
        return f"{len(lines)} SHOWN  /  {datetime.now():%H:%M}", "\n".join(lines) or "No unread updates.", rows
    else:
        rows = github_get("/notifications?per_page=20", token=token)
        lines = [f"{r['repository']['full_name']}   /   {r['subject']['title']}" for r in rows]
    return f"{len(lines)} SHOWN  /  {datetime.now():%H:%M}", "\n".join(lines) or "No unread updates."


class Result(QObject):
    ready = Signal(object)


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
        self.result.ready.emit(result)


class Feed(QFrame):
    received = Signal(object)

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
        self.state.setMinimumWidth(115)
        self.state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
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

    @Slot(object)
    def display(self, result):
        status, text = result[:2]
        if len(result) > 2:
            self.received.emit(result[2])
        if self.account == "codex" and status == "UNAVAILABLE":
            text = "Codex did not respond. Check the local CLI and sign-in."
            self.received.emit({})
        if self.account == "gmail-read" and len(result) < 3:
            self.received.emit([])
        self.pending = None
        self.state.setText(status)
        self.body.setPlainText(text)
