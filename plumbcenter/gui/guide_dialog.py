"""The `?` guide: guided tours of the main screens (content in plumbcenter/guide.py, shared with the CLI).

Kept out of mainwindow.py on purpose: `install_guide(window)` is the only hook, so restyles of the
window do not touch this file.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout,
                               QWidget)

from ..guide import TOURS


class GuideDialog(QDialog):
    """Non-modal: each step switches the main window to the page it talks about."""

    def __init__(self, window: Optional[QWidget] = None) -> None:
        super().__init__(window)
        self._window = window
        self.setWindowTitle("PlumbCenter guide")
        self.setModal(False)
        self.resize(640, 340)
        self._tour = 0
        self._step = 0

        self.tours = QListWidget(self)
        self.tours.setAccessibleName("Tours")
        for tour in TOURS:
            self.tours.addItem(tour.title)
        self.tours.setMaximumWidth(220)
        self.tours.currentRowChanged.connect(self.start_tour)

        self.counter = QLabel(self)
        self.counter.setProperty("role", "muted")
        self.title = QLabel(self)
        self.title.setProperty("role", "pageTitle")
        self.body = QLabel(self)
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cli = QLabel(self)
        self.cli.setProperty("role", "muted")
        self.cli.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.back_btn = QPushButton("Back", self)
        self.back_btn.clicked.connect(lambda: self.show_step(self._step - 1))
        self.next_btn = QPushButton("Next", self)
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self._next)
        close_btn = QPushButton("Close", self)
        close_btn.clicked.connect(self.close)

        right = QVBoxLayout()
        for w in (self.counter, self.title, self.body, self.cli):
            right.addWidget(w)
        right.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addWidget(close_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.back_btn)
        buttons.addWidget(self.next_btn)
        right.addLayout(buttons)
        layout = QHBoxLayout(self)
        layout.addWidget(self.tours)
        layout.addLayout(right, 1)
        self.tours.setCurrentRow(0)

    def start_tour(self, index: int) -> None:
        if 0 <= index < len(TOURS):
            self._tour = index
            self.show_step(0)

    def show_step(self, index: int) -> None:
        steps = TOURS[self._tour].steps
        self._step = max(0, min(index, len(steps) - 1))
        step = steps[self._step]
        self.counter.setText(f"{TOURS[self._tour].title} · step {self._step + 1} of {len(steps)}")
        self.title.setText(step.title)
        self.body.setText(step.body)
        self.cli.setText(f"In a terminal: {step.cli}" if step.cli else "")
        self.back_btn.setEnabled(self._step > 0)
        last_tour = self._tour == len(TOURS) - 1
        self.next_btn.setText("Done" if self._step == len(steps) - 1 and last_tour else
                              "Next tour" if self._step == len(steps) - 1 else "Next")
        if hasattr(self._window, "navigate"):
            self._window.navigate(step.page)

    def _next(self) -> None:
        if self._step < len(TOURS[self._tour].steps) - 1:
            self.show_step(self._step + 1)
        elif self._tour < len(TOURS) - 1:
            self.tours.setCurrentRow(self._tour + 1)
        else:
            self.close()


def open_guide(window: QWidget) -> GuideDialog:
    dlg = getattr(window, "_guide_dialog", None)
    if dlg is None:
        dlg = window._guide_dialog = GuideDialog(window)
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    return dlg


class _QuestionMark(QObject):
    """`?` by the character typed, whatever key and modifiers make it on this keyboard layout. Only keys
    no child used reach the window: a text field keeps its `?`."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self._window and event.type() == QEvent.Type.KeyPress and event.text() == "?":
            open_guide(self._window)
            return True
        return False


def install_guide(window: QWidget) -> None:
    """`?` and F1 open the guide."""
    window.installEventFilter(_QuestionMark(window))
    QShortcut(QKeySequence("F1"), window).activated.connect(lambda: open_guide(window))
    hint = getattr(window, "status_hint_label", None)
    if hint is not None:
        hint.setText(hint.text() + " · ? guide")
