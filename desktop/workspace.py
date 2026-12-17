"""LEO's local, persistent chat workspace."""

import json
from dataclasses import asdict
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSaveFile, Qt, QTimer, Slot
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from core.intent_router import windows_utility_request
from desktop.activity import desktop_activity
from desktop.worker import Worker
from desktop.workspace_chat import MAX_INSTRUCTIONS, MAX_PROMPT, VISION_MODEL, ask
from desktop.workspace_files import read_attachment
from desktop.workspace_store import Turn, WorkspaceStore
from memory.database import MemoryStoreError
from voice.endpoint import AudioFrame, Utterance
from voice.microphone import Microphone, VoiceError


def label(text, style="muted"):
    widget = QLabel(text, objectName=style)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    return widget


def button(text, run, style=""):
    widget = QPushButton(text, objectName=style)
    widget.clicked.connect(run)
    return widget


class Workspace(QWidget):
    def __init__(self, owner, store=None):
        super().__init__(owner)
        self.owner = owner
        self.store = store if store is not None else WorkspaceStore()
        self.chat = None
        self.turns = []
        self.worker = None
        self.operation = ""
        self.loaded = False
        self.pending = ""
        self.draft = ""
        self.screen_image = b""
        self.capture = QTimer(self, singleShot=True)
        self.capture.timeout.connect(self._capture_screen)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label("Local workspace", "title"))
        tools = QHBoxLayout()
        self.model = QComboBox()
        self.model.setAccessibleName("Local Qwen model")
        self.model.addItem(owner.session.client.model)
        self.model.activated.connect(self._model_changed)
        self.refresh = button("Refresh models", self._refresh_models)
        self.instructions = button("Instructions", self._instructions)
        self.memory = QCheckBox("Use memory")
        self.memory.setToolTip("Use explicitly saved preferences from the Memory page")
        self.memory.toggled.connect(lambda enabled: self._save_setting("memory", str(int(enabled))))
        for control in (self.model, self.refresh, self.instructions, self.memory):
            tools.addWidget(control)
        tools.addStretch()
        layout.addLayout(tools)

        content = QHBoxLayout()
        history = QVBoxLayout()
        self.search = QLineEdit(placeholderText="Search chats")
        self.search.textChanged.connect(self._refresh_history)
        self.chats = QListWidget()
        self.chats.setAccessibleName("Saved chats")
        self.chats.setFixedWidth(160)
        self.chats.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.chats.currentItemChanged.connect(self._select_chat)
        self.new = button("New chat", self._new_chat)
        self.delete = button("Delete chat", self._delete_chat)
        self.export = button("Export chat", self._export)
        for control in (self.search, self.chats, self.new, self.export, self.delete):
            history.addWidget(control)
        content.addLayout(history)

        chat = QVBoxLayout()
        self.transcript = QPlainTextEdit(readOnly=True)
        self.transcript.setAccessibleName("Local chat transcript")
        self.transcript.setPlaceholderText("Ask a question or attach a document.")
        chat.addWidget(self.transcript, 1)
        actions = QHBoxLayout()
        self.turn_picker = QComboBox()
        self.turn_picker.setAccessibleName("Exchange to edit or regenerate")
        self.edit = QPushButton("Edit")
        edit_menu = QMenu(self.edit)
        edit_menu.addAction("Edit prompt and regenerate", self._edit)
        edit_menu.addAction("Edit reply", self._edit_reply)
        self.edit.setMenu(edit_menu)
        self.regenerate = button("Regenerate", self._regenerate)
        self.read = button("Read aloud", self._read)
        for control in (self.turn_picker, self.edit, self.regenerate, self.read):
            actions.addWidget(control)
        actions.addStretch()
        chat.addLayout(actions)

        files = QHBoxLayout()
        self.attach = button("Attach", self._attach)
        self.file = QComboBox()
        self.file.setAccessibleName("Chat attachments")
        self.file.setMinimumContentsLength(10)
        self.file.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.file.activated.connect(self._file_changed)
        self.remove = button("Remove", self._detach)
        self.documents = QCheckBox("Use documents")
        self.documents.setChecked(True)
        self.screen = button("Capture screen", self._schedule_capture)
        files.addWidget(self.attach)
        files.addWidget(self.file, 1)
        for control in (self.remove, self.documents, self.screen):
            files.addWidget(control)
        chat.addLayout(files)

        composer = QHBoxLayout()
        self.prompt = QLineEdit(placeholderText="Message LEO locally")
        self.prompt.setMaxLength(MAX_PROMPT)
        self.prompt.returnPressed.connect(self._submit)
        self.mic = QPushButton("Hold to talk")
        self.mic.pressed.connect(self._record)
        self.mic.released.connect(self._release)
        self.send = button("Send", self._submit, "primary")
        self.stop = button("Stop", self.cancel)
        composer.addWidget(self.prompt, 1)
        for control in (self.mic, self.send, self.stop):
            composer.addWidget(control)
        chat.addLayout(composer)
        self.status = label("Local · Ollama on this PC")
        chat.addWidget(self.status)
        content.addLayout(chat, 1)
        layout.addLayout(content, 1)
        self.stop_shortcut = QShortcut(QKeySequence("Esc"), self)
        self.stop_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.stop_shortcut.activated.connect(self.cancel)
        self._controls()

    @property
    def using_microphone(self):
        return self.operation == "recording"

    def open(self):
        if self.loaded:
            return
        try:
            self.memory.blockSignals(True)
            self.memory.setChecked(self.store.setting("memory") == "1")
            self._refresh_history()
            if self.chats.count():
                self.chats.setCurrentRow(0)
            self.loaded = True
            self._refresh_models()
        except MemoryStoreError as exc:
            self.status.setText(str(exc))
        finally:
            self.memory.blockSignals(False)

    def _save_setting(self, key, value):
        try:
            self.store.set(key, value)
        except MemoryStoreError as exc:
            self.status.setText(str(exc))

    def _model_changed(self):
        self._save_setting("model", self.model.currentText())

    def _refresh_models(self):
        self._run("Checking local models", lambda _: self.owner.session.client.installed_models(), self._models_ready)

    def _models_ready(self, models):
        current = self.store.setting("model", self.model.currentText())
        self.model.clear()
        self.model.addItems(models)
        if current in models:
            self.model.setCurrentText(current)
        elif self.owner.session.client.model in models:
            self.model.setCurrentText(self.owner.session.client.model)
        self.status.setText("Ready · local inference" if models else "No local Qwen models. Run ollama pull qwen2.5:1.5b.")

    def _refresh_history(self):
        try:
            chats = self.store.chats(self.search.text())
        except MemoryStoreError as exc:
            self.status.setText(str(exc))
            return
        self.chats.blockSignals(True)
        self.chats.clear()
        for identifier, title in chats:
            item = QListWidgetItem(title, self.chats)
            item.setData(Qt.ItemDataRole.UserRole, identifier)
            item.setToolTip(title)
            if identifier == self.chat:
                self.chats.setCurrentItem(item)
        self.chats.blockSignals(False)

    def _select_chat(self, item):
        if item is not None:
            self._load(item.data(Qt.ItemDataRole.UserRole))

    def _load(self, chat):
        try:
            self.turns = self.store.turns(chat) if chat is not None else []
            self.chat = chat
            self.screen_image = b""
            self._files()
            self._render()
        except MemoryStoreError as exc:
            self.status.setText(str(exc))
        self._controls()

    def _new_chat(self):
        self._load(None)
        self._refresh_history()
        self.prompt.clear()
        self.prompt.setFocus()

    def _ensure_chat(self):
        if self.chat is None:
            self.chat = self.store.new()
            self._refresh_history()
        return self.chat

    def _delete_chat(self):
        if self.chat is not None and QMessageBox.question(self, "Delete chat", "Delete this chat and its local attachments?") == QMessageBox.StandardButton.Yes:
            try:
                self.store.delete(self.chat)
                self._new_chat()
                self.status.setText("Chat deleted")
            except MemoryStoreError as exc:
                self.status.setText(str(exc))

    def _instructions(self):
        try:
            value, accepted = QInputDialog.getMultiLineText(self, "Reusable instructions", "Apply to new replies in this workspace",
                                                            self.store.setting("instructions"))
            if accepted:
                if len(value) <= MAX_INSTRUCTIONS:
                    self.store.set("instructions", value.strip())
                else:
                    self.status.setText(f"Instructions must be at most {MAX_INSTRUCTIONS} characters.")
        except MemoryStoreError as exc:
            self.status.setText(str(exc))

    def _render(self, history=None):
        shown = self.turns if history is None else history
        exchanges = [f"You\n{turn.prompt}\n\nLEO · {turn.model}\n{turn.answer}" +
                     ("\n\nSources\n" + "\n\n".join(turn.sources) if turn.sources else "") for turn in shown]
        self.transcript.setPlainText("\n\n".join(exchanges))
        self.transcript.moveCursor(QTextCursor.MoveOperation.End)
        if history is None:
            self.turn_picker.clear()
            self.turn_picker.addItems([f"Turn {i}" for i in range(1, len(shown) + 1)])
            self.turn_picker.setCurrentIndex(len(shown) - 1)

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export local chat", "leo-chat.json", "JSON (*.json)")
        if path:
            try:
                payload = {"turns": [asdict(turn) for turn in self.turns],
                           "attachments": [name for _, name, _ in self.store.files(self.chat)]}
                data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
                output = QSaveFile(path)
                if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(data) != len(data) or not output.commit():
                    raise OSError("Windows could not write the selected file.")
                self.status.setText("Chat exported")
            except (MemoryStoreError, OSError) as exc:
                self.status.setText(f"Could not export this chat. {exc}")

    def _files(self):
        selected = self.file.currentData()
        self.file.clear()
        self.file.addItem("Files in chat", None)
        if self.chat is not None:
            for identifier, name, image in self.store.files(self.chat):
                self.file.addItem(name, (identifier, bool(image)))
                self.file.setItemData(self.file.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
        if selected:
            index = self.file.findData(selected)
            self.file.setCurrentIndex(max(0, index))

    def _file_changed(self):
        selected = self.file.currentData()
        if selected and selected[1]:
            self.status.setText("Selected image will be included in the next question.")
        self._controls()

    def _attach(self):
        path, _ = QFileDialog.getOpenFileName(self, "Attach a local file", "", "Files (*.txt *.md *.csv *.log *.pdf *.docx *.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        try:
            chat = self._ensure_chat()
        except MemoryStoreError as exc:
            self.status.setText(str(exc))
            return

        def job(worker):
            upload = read_attachment(Path(path), worker.stop)
            if not worker.stop.is_set():
                self.store.attach(chat, upload)
                return bool(upload.image)

        def ready(image):
            self._files()
            if image:
                self.file.setCurrentIndex(self.file.count() - 1)
            else:
                self.documents.setChecked(True)
            self.status.setText("File attached locally")

        self._run("Reading local file", job, ready)

    def _detach(self):
        selected = self.file.currentData()
        if selected and QMessageBox.question(self, "Remove attachment", "Remove the stored attachment? Excerpts already cited in replies remain in the chat.") == QMessageBox.StandardButton.Yes:
            try:
                self.store.detach(self.chat, selected[0])
                self._files()
                self.status.setText("Attachment removed")
            except MemoryStoreError as exc:
                self.status.setText(str(exc))
            self._controls()

    def _schedule_capture(self):
        if self.screen_image:
            self.screen_image = b""
            self.status.setText("Screen capture discarded")
            self._controls()
            return
        consent = QMessageBox.question(self, "Capture the primary screen", "In five seconds LEO will read the primary display. Switch to the app you want help with. The capture stays in memory until you send or discard it. Continue?")
        if consent == QMessageBox.StandardButton.Yes:
            self.status.setText("Switch to the target app · capturing in five seconds")
            self.capture.start(5000)
            self._controls()

    def _capture_screen(self):
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        capture = screen.grabWindow(0) if screen else None
        self.screen_image = b""
        if capture is not None and not capture.isNull():
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            capture.scaled(1024, 768, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation).save(buffer, "JPEG", 85)
            self.screen_image = bytes(data)
        self.status.setText("Screen ready · select a vision model and ask about it" if self.screen_image
                            else "The desktop did not provide a screen capture.")
        self._controls()

    def _submit(self):
        prompt = self.prompt.text().strip()
        if prompt and self.worker is None and self.owner.route_browser(prompt):
            self.prompt.clear()
            return
        if prompt and self.worker is not None and self.operation == "answer" and not self.worker.stop.is_set():
            if not self.pending:
                self.pending = prompt
                self.prompt.clear()
                self.status.setText("Follow-up queued · Stop clears it")
        elif prompt and self.worker is None and not self.capture.isActive():
            self._send_prompt(prompt)

    def _send_prompt(self, prompt):
        if not windows_utility_request(prompt):
            self._answer(prompt, len(self.turns))
            return

        def launch(worker):
            with desktop_activity():
                return self.owner.session.respond(prompt, worker.confirm, cancel=worker.stop)

        self.prompt.clear()
        self._run("Opening app…", launch, self.status.setText)

    def _edit(self):
        position = self.turn_picker.currentIndex()
        if position >= 0:
            prompt, accepted = QInputDialog.getText(self, "Edit and regenerate", "Edit this prompt",
                                                    text=self.turns[position].prompt)
            if accepted and prompt.strip():
                self._answer(prompt.strip(), position)

    def _regenerate(self):
        position = self.turn_picker.currentIndex()
        if position >= 0:
            self._answer(self.turns[position].prompt, position)

    def _edit_reply(self):
        position = self.turn_picker.currentIndex()
        if position < 0:
            return
        original = self.turns[position]
        answer, accepted = QInputDialog.getMultiLineText(self, "Edit reply", "Save your edited reply without its generated citations", original.answer)
        if accepted and answer.strip():
            try:
                revision = Turn(original.prompt, answer.strip(), "Edited locally")
                self._load(self.store.save(self.chat, position, revision, expected=self.turns))
                self._refresh_history()
                self.status.setText("Edited reply saved locally")
            except MemoryStoreError as exc:
                self.status.setText(str(exc))

    def _answer(self, prompt, position):
        model = self.model.currentText()
        if self.worker is not None or not model:
            return
        if len(prompt) > MAX_PROMPT:
            self.status.setText(f"Messages can be up to {MAX_PROMPT} characters.")
            return
        try:
            chat = self._ensure_chat()
            instructions = self.store.setting("instructions")
        except MemoryStoreError as exc:
            self.status.setText(str(exc))
            return
        selected, use_docs, use_memory = self.file.currentData(), self.documents.isChecked(), self.memory.isChecked()
        screenshot, self.screen_image = self.screen_image, b""
        if screenshot:
            self.file.setCurrentIndex(0)
        history = self.turns[:position]
        previous = self.turns

        def job(worker):
            files = self.store.attachments(chat, selected[0] if selected and selected[1] and not screenshot else None)
            files = [file for file in files if use_docs or file.image]
            preferences = self.owner.session.memory.relevant(prompt) if use_memory else []
            return ask(model, prompt, history, instructions, preferences, files, screenshot, worker.stop,
                       lambda chunk: worker.update.emit("token", chunk))

        def done(turn):
            self.chat = self.store.save(chat, position, turn, expected=previous)
            self._load(self.chat)
            self._refresh_history()
            self.status.setText("Ready · saved locally")

        self.draft = prompt
        self.prompt.clear()
        self._render(history)
        self._stream(f"\n\nYou\n{prompt}\n\nLEO · {model}\n")
        self._run("Generating locally", job, done, operation="answer")

    def _stream(self, text):
        self.transcript.moveCursor(QTextCursor.MoveOperation.End)
        self.transcript.insertPlainText(text)
        self.transcript.ensureCursorVisible()

    def _record(self, *, target=None, status=None):
        if self.owner.worker is not None:
            self.status.setText("Stop the Assistant operation before using the workspace microphone.")
            return
        language = self.owner.language.currentText()
        timeout = self.owner.whisper_timeout.value() / 1000

        def job(worker):
            pcm = Microphone().record_until(worker.release)
            if worker.stop.is_set():
                return None
            worker.update.emit("status", "Transcribing locally")
            if language == "English":
                ended = monotonic()
                utterance = Utterance((AudioFrame(ended, pcm),), ended)
                transcript = self.owner.session.dual_stt.turn(worker.stop).select(
                    utterance, whisper_timeout=timeout,
                ).text
            else:
                transcript = self.owner.session.transcribe(pcm, language, endpointed=True)
            if not transcript:
                raise VoiceError("I could not hear an instruction. Hold the button while speaking.")
            return transcript

        def ready(transcript):
            entry = target if target is not None else self.prompt
            entry.setText(transcript)
            entry.setFocus()
            self.status.setText("Review your transcription, then send it")

        self._run("Listening · release to transcribe", job, ready, operation="recording")
        if status is not None and self.using_microphone:
            status.setText(self.status.text())
            self.worker.update.connect(lambda key, text: status.setText(text) if key == "status" else None)
            self.worker.finished.connect(lambda: status.setText(self.status.text()))

    def _release(self):
        if self.using_microphone and self.worker is not None:
            self.worker.release.set()

    def _read(self):
        position = self.turn_picker.currentIndex()
        if position < 0:
            return
        answer = self.turns[position].answer

        def job(worker):
            audio = self.owner.playback.submit(answer, worker.stop, worker.release,
                                               lambda: worker.update.emit("status", "Speaking locally"))
            while not audio.done.wait(0.05) and not worker.stop.is_set():
                pass
            if audio.error:
                raise VoiceError(audio.error)

        self._run("Preparing speech", job, lambda _: self.status.setText("Ready · local inference"))

    def _run(self, status, job, done, *, operation="work"):
        if self.worker is not None:
            return
        result = []
        worker = Worker(lambda active: result.append(job(active)), self)
        self.worker, self.operation = worker, operation
        self.status.setText(status)
        self._controls()
        worker.update.connect(self._worker_update)
        worker.failed.connect(self._show_error)
        worker.finished.connect(lambda: self._finished(worker, done, result))
        worker.start()

    @Slot(str, str)
    def _worker_update(self, key, value):
        if self.worker is not None and not self.worker.stop.is_set():
            if key == "token":
                self._stream(value)
            elif key == "status":
                self.status.setText(value)

    @Slot(str, bool)
    def _show_error(self, message, _):
        self.status.setText(message)

    def _finished(self, worker, done, result):
        answer = self.operation == "answer"
        stopped = worker.stop.is_set()
        succeeded = bool(result) and not stopped
        self.worker, self.operation = None, ""
        worker.deleteLater()
        if stopped:
            self.status.setText("Stopped")
        if succeeded:
            try:
                done(result[0])
            except MemoryStoreError as exc:
                self.status.setText(str(exc))
                succeeded = False
        if answer and not succeeded:
            self._render()
            if not self.prompt.text():
                self.prompt.setText(self.pending or self.draft)
        queued, self.pending = self.pending, ""
        self.draft = ""
        self._controls()
        if self.owner.closing and self.owner.worker is None:
            self.owner.close()
        elif succeeded and queued:
            draft = self.prompt.text()
            self._send_prompt(queued)
            self.prompt.setText(draft)

    def cancel(self):
        if self.worker is None and not self.capture.isActive() and not self.screen_image:
            return
        self.pending = ""
        self.screen_image = b""
        self.capture.stop()
        if self.worker is not None:
            self.worker.stop.set()
            self.worker.release.set()
            self.status.setText("Stopping")
        else:
            self.status.setText("Stopped")
        self._controls()

    def _controls(self):
        busy = self.worker is not None
        waiting = self.capture.isActive()
        ready = not busy and not waiting
        for widget in (self.search, self.chats, self.new, self.model, self.refresh, self.memory,
                       self.instructions, self.attach, self.file, self.documents):
            widget.setEnabled(ready)
        for widget in (self.turn_picker, self.edit, self.regenerate, self.read):
            widget.setEnabled(ready and bool(self.turns))
        self.remove.setEnabled(ready and self.file.currentData() is not None)
        self.delete.setEnabled(ready and self.chat is not None)
        self.export.setEnabled(ready and self.chat is not None and bool(self.turns))
        self.screen.setEnabled(ready)
        self.screen.setText("Discard screen" if self.screen_image else "Capture screen")
        self.stop.setEnabled(busy or waiting or bool(self.screen_image))
        self.mic.setEnabled(ready or self.using_microphone)
        self.send.setEnabled(bool(self.model.currentText()) and (ready or self.operation == "answer"))
        self.send.setText("Queue next" if self.operation == "answer" else "Send")
