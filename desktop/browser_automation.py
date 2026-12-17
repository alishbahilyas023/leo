"""The LEO browser workspace for isolated Skyvern jobs."""

import base64
import json

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QPlainTextEdit, QSplitter, QVBoxLayout, QWidget

from config import DEFAULT_MODEL
from desktop.worker import Worker
from desktop.workspace import button, label
from integrations.skyvern.client import SkyvernBrowser
from integrations.skyvern.instructions import plan
from llm.ollama_client import OllamaClient
from security.permissions import ToolError


class BrowserAutomation(QWidget):
    def __init__(self, owner, engine=None):
        super().__init__(owner)
        self.owner = owner
        self.engine = engine if engine is not None else SkyvernBrowser()
        self.worker = self.decision = None
        self.image = QPixmap()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label("Browser automation", "title"))
        layout.addWidget(label("Describe a public website task or enter one step per line. Each run opens a fresh Skyvern browser."))

        self.instructions = QPlainTextEdit(placeholderText="Search for machine learning jobs\nExtract jobs")
        self.instructions.setAccessibleName("Browser instructions")
        self.instructions.setFixedHeight(110)
        layout.addWidget(self.instructions)
        row = QHBoxLayout()
        self.saved = QComboBox()
        self.saved.setAccessibleName("Saved browser workflows")
        self.saved.activated.connect(self._load)
        self.load_button = button("Workflows", self._refresh_workflows)
        self.save_button = button("Save workflow", self._save)
        self.history = button("History", self._history)
        self.run_button = button("Run", self.start, "primary")
        self.stop_button = button("Stop", self.cancel)
        row.addWidget(self.saved, 1)
        for widget in (self.load_button, self.save_button, self.history, self.run_button, self.stop_button):
            row.addWidget(widget)
        layout.addLayout(row)

        self.approval = QFrame()
        question = QVBoxLayout(self.approval)
        question.setContentsMargins(0, 0, 0, 0)
        question.addWidget(label("Review this browser action", "section"))
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setMaximumHeight(130)
        question.addWidget(self.preview)
        responses = QHBoxLayout()
        responses.addWidget(button("Approve this action", lambda: self._answer(True), "primary"))
        responses.addWidget(button("Decline", lambda: self._answer(False)))
        responses.addStretch()
        question.addLayout(responses)
        layout.addWidget(self.approval)
        self.approval.hide()

        splitter = QSplitter()
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setAccessibleName("Browser results")
        self.output.setPlaceholderText("Progress and results appear here.")
        self.output.document().setMaximumBlockCount(1600)
        splitter.addWidget(self.output)
        self.screen = QLabel("Browser preview", alignment=Qt.AlignmentFlag.AlignCenter)
        self.screen.setAccessibleName("Latest browser screenshot")
        self.screen.setMinimumWidth(140)
        self.screen.setMinimumHeight(110)
        splitter.addWidget(self.screen)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)
        splitter.splitterMoved.connect(self._show_image)
        layout.addWidget(splitter, 1)
        self.status = label("Ready · local Skyvern")
        layout.addWidget(self.status)
        self._controls()

    def start(self):
        if self.worker is not None:
            return
        text = self.instructions.toPlainText().strip()
        if not text:
            self.status.setText("Enter a browser instruction first.")
            return
        self._launch(lambda: plan(text, OllamaClient(DEFAULT_MODEL)))

    def _launch(self, make_plan):
        self.output.clear()
        self.image = QPixmap()
        self.screen.setText("Browser preview")
        self.status.setText("Preparing browser workflow…")

        def job(worker):
            steps = make_plan()
            if worker.stop.is_set():
                return
            worker.update.emit("result", json.dumps(steps, indent=2, ensure_ascii=False))
            outcome = self.engine.run(steps, worker.stop, worker.update.emit, worker.confirm)
            worker.update.emit("status", {"completed": "Completed", "declined": "Action declined",
                                           "stopped": "Stopped", "failed": "Workflow failed"}[outcome])

        self.worker = Worker(job, self)
        self.worker.update.connect(self._update)
        self.worker.confirmation.connect(self._confirm)
        self.worker.failed.connect(self._error)
        self.worker.finished.connect(self._finished)
        self._controls()
        self.worker.start()

    def _controls(self):
        active = self.worker is not None
        self.stop_button.setEnabled(active)
        for widget in (self.instructions, self.saved, self.load_button, self.save_button, self.run_button, self.history):
            widget.setEnabled(not active)

    @Slot(str, str)
    def _update(self, kind, text):
        if self.worker is None or self.worker.stop.is_set():
            return
        if kind == "status":
            self.status.setText(text)
            self.output.appendPlainText(text)
        elif kind == "result":
            self.output.appendPlainText(text)
        elif kind == "screenshot":
            if self.image.loadFromData(base64.b64decode(text), "JPEG"):
                self._show_image()

    def _show_image(self):
        if not self.image.isNull():
            self.screen.setPixmap(self.image.scaled(self.screen.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                    Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._show_image()

    @Slot(object)
    def _confirm(self, decision):
        if self.worker is None or self.worker.stop.is_set() or self.owner.closing:
            decision.ready.set()
            return
        self.decision = decision
        self.preview.setPlainText(decision.message)
        self.approval.show()
        self.status.setText("Waiting for your approval")
        self.owner.open_page(self)

    def _answer(self, approved):
        decision, self.decision = self.decision, None
        self.approval.hide()
        self.preview.clear()
        if decision is not None:
            decision.approved = approved
            decision.ready.set()

    def cancel(self):
        if self.worker is not None:
            self.worker.stop.set()
            self._answer(False)
            self.status.setText("Stopping browser workflow…")

    @Slot(str, bool)
    def _error(self, message, _):
        self.status.setText(message)
        self.output.appendPlainText(message)

    @Slot()
    def _finished(self):
        if self.worker.stop.is_set():
            self.status.setText("Stopped")
        self.worker.deleteLater()
        self.worker = None
        self._answer(False)
        self._controls()
        if self.owner.closing:
            self.owner.close()

    def _refresh_workflows(self):
        try:
            names = self.engine.store.names()
            self.saved.clear()
            self.saved.addItem("Choose a saved workflow")
            self.saved.addItems(names)
        except ToolError as exc:
            self.status.setText(str(exc))

    def _save(self):
        try:
            steps = plan(self.instructions.toPlainText())
            name, ok = QInputDialog.getText(self, "Save browser workflow", "Workflow name")
            if ok:
                self.engine.store.save(name.strip(), steps)
                self._refresh_workflows()
                self.status.setText("Workflow saved locally · enter form values each time")
        except ToolError as exc:
            self.status.setText(str(exc))

    def _load(self, index):
        if index == 0:
            return
        try:
            steps = self.engine.store.load(self.saved.itemText(index))
            formats = {"open": "Open {target}", "jobs": "Search for {target} jobs",
                       "click": 'Click "{target}"', "fill": 'Fill "{target}" with "{value}"',
                       "scroll": "Scroll {target}",
                       "inspect": "Inspect", "extract": "Extract {target}",
                       "validate": 'Check the page contains "{target}"', "download": 'Download "{target}"'}
            self.instructions.setPlainText("\n".join(formats[step["action"]].format(**step) for step in steps))
        except (KeyError, ToolError) as exc:
            self.status.setText(str(exc))

    def _history(self):
        try:
            rows = self.engine.store.history()
            self.output.setPlainText("\n".join(f"{time}  {outcome}  {steps}" for time, steps, outcome in rows)
                                     or "No browser workflows have run yet.")
        except ToolError as exc:
            self.status.setText(str(exc))
