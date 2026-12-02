"""LEO's Windows desktop interface."""

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtNetwork import QNetworkInformation
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPlainTextEdit, QPushButton,
    QScrollArea, QStackedWidget, QTextEdit, QVBoxLayout, QWidget,
)

from desktop.session import DesktopSession
from desktop.worker import Decision, Worker
from voice.microphone import Microphone, VoiceError
from voice.text_to_speech import speak
from voice.wake_word import listen_for_wake_word


def _label(text: str, style: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if style:
        label.setObjectName(style)
    return label


def _button(text: str, action: Callable, style: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(style)
    button.clicked.connect(action)
    return button


def _entry(placeholder: str) -> QLineEdit:
    entry = QLineEdit()
    entry.setPlaceholderText(placeholder)
    entry.setAccessibleName(placeholder)
    return entry


class LeoWindow(QMainWindow):
    """Present chat and local settings while one worker owns active operations."""

    def __init__(self, session: DesktopSession) -> None:
        super().__init__()
        self.session = session
        self.worker: Worker | None = None
        self.kind = ""
        self.destination = "chat"
        self.closing = False
        self.pending_text = ""
        self.action_controls = []
        self.setWindowTitle("LEO")
        self.setMinimumSize(770, 480)
        available = self.screen().availableGeometry()
        self.resize(min(1100, available.width() - 24), min(720, available.height() - 56))

        frame = QWidget()
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setCentralWidget(frame)
        sidebar = QFrame(objectName="sidebar")
        sidebar.setFixedWidth(176)
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(17, 24, 17, 18)
        nav.setSpacing(7)
        nav.addWidget(_label("LEO", "wordmark"))
        nav.addSpacing(16)
        self.nav_buttons = []
        for index, name in enumerate(("Chat", "Memory", "Integrations", "Settings")):
            button = _button(name, lambda checked=False, page=index: self._page(page), "nav")
            button.setCheckable(True)
            self.nav_buttons.append(button)
            nav.addWidget(button)
        nav.addStretch()
        nav.addWidget(_label("Local assistant", "muted"))
        layout.addWidget(sidebar)

        content = QVBoxLayout()
        content.setContentsMargins(26, 19, 26, 20)
        content.setSpacing(15)
        layout.addLayout(content, 1)
        header = QHBoxLayout()
        self.model_status = _label("Checking model", "pill")
        self.network_status = _label("Internet unknown", "pill")
        header.addWidget(self.model_status)
        header.addWidget(self.network_status)
        header.addStretch()
        self.wake = QPushButton("Hey LEO")
        self.wake.setCheckable(True)
        self.wake.setToolTip("Arm continuous wake listening until turned off")
        self.wake.toggled.connect(self._toggle_wake)
        header.addWidget(self.wake)
        content.addLayout(header)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._chat())
        self.pages.addWidget(self._memory())
        self.pages.addWidget(self._integrations())
        settings = QScrollArea()
        settings.setFrameShape(QFrame.Shape.NoFrame)
        settings.setWidgetResizable(True)
        settings.setWidget(self._settings())
        self.pages.addWidget(settings)
        content.addWidget(self.pages, 1)
        footer = QHBoxLayout()
        self.status = _label("Ready", "muted")
        footer.addWidget(self.status, 1)
        self.stop_button = _button("Stop voice", self._stop_voice)
        self.stop_button.hide()
        footer.addWidget(self.stop_button)
        content.addLayout(footer)

        self._page(0)
        self._network()
        QTimer.singleShot(0, self.check_model)

    def _page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)

    def _page_layout(self, title: str, description: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(_label(title, "title"))
        label = _label(description, "muted")
        label.setWordWrap(True)
        layout.addWidget(label)
        return page, layout

    def _chat(self) -> QWidget:
        page, layout = self._page_layout("Chat", "Ask a question or use a desktop command.")
        self.history = QTextEdit(objectName="history")
        self.history.setReadOnly(True)
        self.history.setAccessibleName("Conversation history")
        self.history.document().setMaximumBlockCount(1200)
        layout.addWidget(self.history, 1)
        self._append("LEO", "How can I help? Try a question, or enter /desktop for supported actions.")

        row = QHBoxLayout()
        self.prompt = _entry("Message LEO")
        self.prompt.returnPressed.connect(self._submit)
        row.addWidget(self.prompt, 1)
        self.mic = QPushButton("Hold to talk")
        self.mic.setAccessibleName("Microphone, hold to talk")
        self.mic.pressed.connect(self._start_record)
        self.mic.released.connect(self._release_record)
        row.addWidget(self.mic)
        self.send = _button("Send", self._submit, "primary")
        row.addWidget(self.send)
        layout.addLayout(row)
        self.action_controls.append(self.send)
        return page

    def _memory(self) -> QWidget:
        page, layout = self._page_layout("Memory", "Review the preferences and exchanges you chose to save.")
        row = QHBoxLayout()
        for title, action in (
            ("Preferences", "list"), ("Saved chats", "chats"), ("Tasks", "tasks"), ("Back up", "backup"),
        ):
            button = _button(title, lambda checked=False, name=action: self.command(f"/memory {name}", "memory"))
            self.action_controls.append(button)
            row.addWidget(button)
        layout.addLayout(row)
        self.memory_output = self._output("Memory results")
        layout.addWidget(self.memory_output, 1)
        editor = QHBoxLayout()
        name = _entry("Preference name")
        value = _entry("Preference value")
        editor.addWidget(name)
        editor.addWidget(value, 1)
        save = _button("Save", lambda: self.command(f"/memory set {name.text()} = {value.text()}", "memory"), "primary")
        forget = _button("Delete", lambda: self.command(f"/memory forget {name.text()}", "memory"))
        for button in (save, forget):
            editor.addWidget(button)
            self.action_controls.append(button)
        layout.addLayout(editor)
        return page

    def _integrations(self) -> QWidget:
        page, layout = self._page_layout(
            "Integrations", "Use GitHub and Gmail after connecting your accounts in the terminal."
        )
        row = QHBoxLayout()
        for label, command in (
            ("Repositories", "/github repos"), ("Notifications", "/github notifications"),
            ("Gmail inbox", "/gmail inbox"), ("Unread mail", "/gmail unread"),
        ):
            button = _button(label, lambda checked=False, text=command: self.command(text, "integrations"))
            self.action_controls.append(button)
            row.addWidget(button)
        layout.addLayout(row)
        self.integration_output = self._output("Integration results")
        layout.addWidget(self.integration_output, 1)
        command = _entry("/github report OWNER/REPO or /gmail read ID")
        row = QHBoxLayout()
        row.addWidget(command, 1)

        def submit() -> None:
            text = command.text().strip()
            prefix = text.split(maxsplit=1)[0].casefold() if text else ""
            if prefix not in {"/github", "/gmail"}:
                self.integration_output.setPlainText("Enter a /github or /gmail command.")
                return
            self.command(text, "integrations")

        run = _button("Run", submit, "primary")
        command.returnPressed.connect(submit)
        self.action_controls.append(run)
        row.addWidget(run)
        layout.addLayout(row)
        return page

    def _settings(self) -> QWidget:
        page, layout = self._page_layout("Settings", "Choose audio behavior and approved folders for this session.")
        layout.addWidget(_label(f"Model  ·  {self.session.client.model}", "section"))
        check = _button("Check model", self.check_model)
        self.action_controls.append(check)
        layout.addWidget(check, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(_label("Voice", "section"))
        row = QHBoxLayout()
        self.language = QComboBox()
        self.language.setAccessibleName("Transcription language")
        self.language.addItems(("Auto", "English", "Urdu"))
        row.addWidget(_label("Transcription language"))
        row.addWidget(self.language)
        self.speech = QCheckBox("Speak voice replies")
        self.speech.setChecked(True)
        row.addWidget(self.speech)
        row.addStretch()
        layout.addLayout(row)
        row = QHBoxLayout()
        for button in (
            _button("Check microphone", self._check_microphone),
            _button("Test speakers", self._test_speakers),
        ):
            self.action_controls.append(button)
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(_label("Approved search folders", "section"))
        self.folders = _label("No folders selected.", "muted")
        self.folders.setWordWrap(True)
        self.folders.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.folders)
        select = _button("Add folder", self._select_folder)
        self.action_controls.append(select)
        layout.addWidget(select, alignment=Qt.AlignmentFlag.AlignLeft)
        self.settings_result = _label("", "muted")
        self.settings_result.setWordWrap(True)
        layout.addWidget(self.settings_result)
        layout.addStretch()
        return page

    @staticmethod
    def _output(name: str) -> QPlainTextEdit:
        output = QPlainTextEdit()
        output.setReadOnly(True)
        output.setAccessibleName(name)
        return output

    def _append(self, author: str, text: str) -> None:
        cursor = self.history.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.history.document().isEmpty():
            cursor.insertBlock()
            cursor.insertBlock()
        style = QTextCharFormat()
        style.setForeground(QColor("#8be1ca" if author == "LEO" else "#b5bffa"))
        cursor.insertText(author + "\n", style)
        style.setForeground(QColor("#eef0f6"))
        cursor.insertText(text, style)
        self.history.setTextCursor(cursor)
        self.history.ensureCursorVisible()

    def _network(self) -> None:
        if QNetworkInformation.loadDefaultBackend():
            self.network = QNetworkInformation.instance()
            self.network.reachabilityChanged.connect(self._network_changed)
            self._network_changed(self.network.reachability())

    def _network_changed(self, reachability) -> None:
        state = QNetworkInformation.Reachability
        self.network_status.setText({
            state.Online: "Internet available",
            state.Disconnected: "Offline",
            state.Local: "Local network only",
            state.Site: "Internet limited",
        }.get(reachability, "Internet unknown"))

    def check_model(self) -> None:
        def check(worker):
            self.session.client.check_model()
            worker.update.emit("model", f"{self.session.client.model} ready")

        if self.worker is None:
            self.model_status.setText("Checking model")
            self._start(check, "Checking local model", "settings")

    def _submit(self) -> None:
        text = self.prompt.text().strip()
        if text and self.worker is None:
            self.prompt.clear()
            self.command(text)
        elif text and self.kind == "wake" and self.status.text() == "Listening for “Hey LEO”":
            self.pending_text = text
            self.prompt.clear()
            self.status.setText("Pausing wake listening")
            self._busy(True)
            self.worker.stop.set()

    def command(self, text: str, destination: str = "chat") -> None:
        """Send user input through a single session worker."""
        if self.worker is not None:
            return
        if destination == "chat":
            self._append("You", text)

        def job(worker):
            result = self.session.respond(text, worker.confirm)
            if not worker.stop.is_set():
                worker.update.emit(destination, result)

        self._start(job, "Working", destination)

    def _start_record(self) -> None:
        if self.worker is not None:
            return
        language, spoken = self.language.currentText(), self.speech.isChecked()
        self._start(
            lambda worker: self._voice_turn(worker, worker.release, language, spoken),
            "Listening · release to send", "chat", "record",
        )

    def _release_record(self) -> None:
        if self.worker is not None and self.kind == "record":
            self.worker.release.set()

    def _voice_turn(self, worker, release, language, spoken, timeout=15) -> None:
        pcm = Microphone().record_until(release, timeout=timeout)
        if worker.stop.is_set():
            return
        worker.update.emit("status", "Transcribing")
        text = self.session.transcribe(pcm, language)
        if worker.stop.is_set():
            return
        if not text:
            worker.update.emit("chat", "No speech detected. Try speaking closer to the microphone.")
            return
        worker.update.emit("transcript", text)
        worker.update.emit("status", "Working")
        result = self.session.respond(text, worker.confirm, voice=True)
        if not worker.stop.is_set():
            worker.update.emit("chat", result)
            if spoken:
                worker.update.emit("status", "Speaking")
                try:
                    speak(result, cancel=worker.stop)
                except VoiceError as exc:
                    worker.update.emit("chat", str(exc))

    def _toggle_wake(self, enabled: bool) -> None:
        if enabled:
            self._arm()
        elif self.kind == "wake" and self.worker is not None:
            self._stop_voice()

    def _arm(self) -> None:
        if self.worker is not None or self.closing or not self.wake.isChecked():
            return
        language, spoken = self.language.currentText(), self.speech.isChecked()

        def wake(worker):
            if listen_for_wake_word(cancel=worker.stop) and not worker.stop.is_set():
                worker.update.emit("status", "Listening · say your request now")
                self._voice_turn(worker, worker.stop, language, spoken, timeout=6)

        self._start(wake, "Listening for “Hey LEO”", "chat", "wake")

    def _stop_voice(self) -> None:
        self.wake.setChecked(False)
        if self.worker is not None and self.kind in {"record", "wake", "speaker"}:
            self.worker.stop.set()
            self.worker.release.set()

    def _check_microphone(self) -> None:
        self._start(
            lambda worker: worker.update.emit("settings", f"Microphone ready: {Microphone().status()}"),
            "Checking microphone", "settings",
        )

    def _test_speakers(self) -> None:
        def test(worker):
            speak("This is LEO. Your speaker test is complete.", cancel=worker.stop)
            if not worker.stop.is_set():
                worker.update.emit("settings", "Windows completed playback. Confirm you heard the test phrase.")

        self._start(test, "Speaking · speaker test", "settings", "speaker")

    def _select_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select a folder to search")
        if folder:
            self._start(
                lambda worker: worker.update.emit("folders", self.session.add_root(folder)),
                "Checking folder", "settings",
            )

    def _start(self, job, status: str, destination: str, kind: str = "work") -> None:
        if self.worker is not None or self.closing:
            return
        self.kind, self.destination = kind, destination
        self.status.setText(status)
        self._busy(True)
        worker = Worker(job, self)
        self.worker = worker
        worker.update.connect(self._update)
        worker.confirmation.connect(self._confirm)
        worker.failed.connect(self._failed)
        worker.finished.connect(self._finished)
        worker.start()

    def _busy(self, busy: bool) -> None:
        for control in self.action_controls:
            control.setEnabled(not busy)
        waiting_for_wake = busy and self.kind == "wake" and self.status.text() == "Listening for “Hey LEO”"
        self.prompt.setEnabled(not busy or waiting_for_wake)
        self.send.setEnabled(not busy or waiting_for_wake)
        self.mic.setEnabled(not busy or self.kind == "record")
        self.wake.setEnabled(not busy or self.kind == "wake")
        self.stop_button.setVisible(busy and self.kind in {"record", "wake", "speaker"})

    @Slot(str, str)
    def _update(self, name: str, value: str) -> None:
        if name in {"chat", "transcript"}:
            self._append("You · voice" if name == "transcript" else "LEO", value)
        elif name == "memory":
            self.memory_output.setPlainText(value)
        elif name == "integrations":
            self.integration_output.setPlainText(value)
        elif name == "folders":
            self.folders.setText(value)
        elif name == "settings":
            self.settings_result.setText(value)
        elif name == "model":
            self.model_status.setText(value)
            if self.destination == "settings":
                self.settings_result.setText(value)
        elif name == "status":
            self.status.setText(value)
            if self.worker is not None:
                self._busy(True)

    @Slot(str, bool)
    def _failed(self, message: str, model_error: bool) -> None:
        if model_error:
            self.model_status.setText("Model unavailable")
            self.model_status.setToolTip(message)
        if self.kind == "wake":
            self.wake.setChecked(False)
        self._update(self.destination, message)
        self.status.setText("Operation failed")

    @Slot()
    def _finished(self) -> None:
        self.worker.deleteLater()
        self.worker = None
        self._busy(False)
        if self.closing:
            self.close()
        elif self.pending_text:
            text, self.pending_text = self.pending_text, ""
            self.command(text)
        elif self.wake.isChecked():
            self._arm()
        elif self.status.text() != "Operation failed":
            self.status.setText("Ready")

    @Slot(object)
    def _confirm(self, decision: Decision) -> None:
        try:
            if self.closing or (self.worker and self.worker.stop.is_set()):
                return
            dialog = QDialog(self)
            dialog.setWindowTitle("Confirm action")
            dialog.resize(520, 340)
            layout = QVBoxLayout(dialog)
            preview = self._output("Action preview")
            preview.setPlainText(decision.message)
            layout.addWidget(preview, 1)
            entry = _entry("Type yes to approve")
            layout.addWidget(entry)
            buttons = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
            )
            approve = buttons.button(QDialogButtonBox.StandardButton.Ok)
            approve.setText("Approve")
            approve.setEnabled(False)
            entry.textChanged.connect(lambda text: approve.setEnabled(text.strip().casefold() == "yes"))
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            entry.setFocus()
            decision.approved = dialog.exec() == QDialog.DialogCode.Accepted and approve.isEnabled()
        finally:
            decision.ready.set()

    def closeEvent(self, event) -> None:
        if self.worker is None:
            event.accept()
            return
        self.closing = True
        self._stop_voice()
        self.worker.stop.set()
        self.status.setText("Finishing the active operation before closing")
        event.ignore()
