"""User-directed Windows desktop controls with local accessibility inspection."""

import re
import sys

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QFrame, QHBoxLayout, QLineEdit, QListWidget, QMessageBox, QPushButton, QVBoxLayout, QWidget

from desktop.worker import Worker
from desktop.workspace import button, label
from tools.window_accessibility import run, windows


class ComputerControl(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.worker = None
        self.controls = []
        self.window = None
        self.outline = QFrame(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint |
                              Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.outline.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.outline.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.outline.setStyleSheet("QFrame {background: transparent; border: 4px solid #8be1ca;}")
        self.highlight = QTimer(self, singleShot=True)
        self.highlight.timeout.connect(self.outline.hide)
        layout = QVBoxLayout(self)
        layout.addWidget(label("Computer control", "title"))
        layout.addWidget(label("Select a window and allow LEO to read its accessible controls. Commands act on that window."))
        row = QHBoxLayout()
        self.targets = QComboBox()
        self.targets.setMinimumContentsLength(12)
        self.targets.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.targets.currentIndexChanged.connect(self._changed)
        self.refresh = button("Find windows", self.refresh_windows)
        self.inspect = button("Allow & inspect", lambda: self.submit("inspect"), "primary")
        self.stop = button("Stop", self.cancel)
        row.addWidget(self.targets, 1)
        for widget in (self.refresh, self.inspect, self.stop):
            row.addWidget(widget)
        layout.addLayout(row)
        self.listing = QListWidget()
        self.listing.setAccessibleName("Accessible controls")
        layout.addWidget(self.listing, 1)
        self.status = label("Find windows to begin." if sys.platform == "win32" else "Computer control requires Windows.")
        layout.addWidget(self.status)
        layout.addWidget(label("Commands · focus · point 3 · click 3 · type 3: text · scroll down 3 · scroll up 3"))
        row = QHBoxLayout()
        self.prompt = QLineEdit(placeholderText="Enter a control command")
        self.prompt.returnPressed.connect(self.submit)
        self.send = button("Run", self.submit, "primary")
        mic = QPushButton("Hold to dictate")
        mic.pressed.connect(self._dictate)
        mic.released.connect(owner.workspace._release)
        row.addWidget(self.prompt, 1)
        row.addWidget(mic)
        row.addWidget(self.send)
        layout.addLayout(row)
        self._enable()

    def _enable(self):
        ready = self.worker is None and sys.platform == "win32"
        for control in (self.targets, self.refresh, self.inspect, self.prompt, self.send):
            control.setEnabled(ready)
        self.stop.setEnabled(self.worker is not None or self.outline.isVisible())

    def _changed(self):
        self.window = None
        self.controls = []
        self.listing.clear()
        self.outline.hide()

    def refresh_windows(self):
        self.targets.clear()
        for window in windows():
            self.targets.addItem(window[2], window)
        self.status.setText("Choose a window, then allow inspection." if self.targets.count() else "No other windows found.")

    def submit(self, command=None):
        if self.worker is not None:
            return
        window = self.targets.currentData()
        if not window:
            self.status.setText("Find and select a target window first.")
            return
        command = self.prompt.text().strip() if not isinstance(command, str) else command.strip()
        expected, value = None, ""
        if command.lower() in {"focus", "inspect"}:
            operation = command.lower()
            if operation == "inspect" and window != self.window:
                choice = QMessageBox.question(self, "Read window", f"Read accessible labels in this window?\n{window[2]}")
                if choice != QMessageBox.StandardButton.Yes:
                    return
        else:
            match = re.fullmatch(r"(point|click|type|scroll up|scroll down)\s+(\d{1,3})(?:\s*:\s*(.*))?", command, re.I)
            if not match or not 1 <= int(match[2]) <= len(self.controls) or window != self.window:
                self.status.setText("Inspect the window first, then enter a command with a listed control number.")
                return
            operation = match[1].lower().removeprefix("scroll ")
            value = match[3] or ""
            if (operation == "type" and (not value or len(value) > 1000 or not value.isprintable())) or (operation != "type" and match[3] is not None):
                self.status.setText("Type requires printable text of 1–1000 characters after the colon.")
                return
            expected = self.controls[int(match[2]) - 1]
            if operation in {"click", "type"}:
                preview = f"{window[2]}\n{expected.name} ({expected.kind})\n"
                preview += f"Replace the field text with:\n{value}" if operation == "type" else "Invoke this control. This may submit data or make a change."
                decision = QMessageBox(self)
                decision.setWindowTitle("Approve desktop action")
                decision.setTextFormat(Qt.TextFormat.PlainText)
                decision.setText(preview)
                decision.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                decision.setDefaultButton(QMessageBox.StandardButton.No)
                self.decision = decision
                approved = decision.exec() == QMessageBox.StandardButton.Yes
                self.decision = None
                if not approved:
                    return
        self.prompt.clear()
        result = []
        worker = Worker(lambda job: result.append(run(window, operation, expected, value, job.stop)), self)
        self.worker = worker
        worker.failed.connect(lambda message, _: self.status.setText(message))

        def done():
            self.worker = None
            if worker.stop.is_set():
                self.status.setText("Stopped.")
            elif result:
                if operation == "inspect":
                    self.window, self.controls = window, result[0]
                    self.listing.clear()
                    for index, control in enumerate(self.controls, 1):
                        self.listing.addItem(f"{index}. {control.name} · {control.kind}")
                    self.status.setText(f"Read {len(self.controls)} accessible controls.")
                elif operation == "point":
                    self.point(result[0])
                else:
                    self.status.setText(result[0])
                    self.controls = []
                    self.listing.clear()
            worker.deleteLater()
            self._enable()
            if self.owner.closing:
                self.owner.close()

        worker.finished.connect(done)
        self.status.setText("Reading window…" if operation == "inspect" else "Working in selected window…")
        self._enable()
        worker.start()

    def point(self, bounds):
        primary = QApplication.primaryScreen()
        ratio = primary.devicePixelRatio()
        left, top, right, bottom = bounds
        box = QRect(round(left / ratio), round(top / ratio),
                    round((right - left) / ratio), round((bottom - top) / ratio))
        if not primary.geometry().contains(box) or not box.isValid():
            self.status.setText("Highlighting requires a visible control on the primary display.")
            return
        self.outline.setGeometry(box)
        self.outline.show()
        self.highlight.start(4000)
        self.status.setText("Highlighted the selected control for four seconds.")

    def cancel(self):
        decision = getattr(self, "decision", None)
        if decision:
            decision.reject()
        if self.worker is not None:
            self.worker.stop.set()
        self.outline.hide()
        self.highlight.stop()
        self._enable()

    def _dictate(self):
        workspace = self.owner.workspace
        if self.worker is None and workspace.worker is None and self.owner.worker is None:
            workspace._record(target=self.prompt, status=self.status)
