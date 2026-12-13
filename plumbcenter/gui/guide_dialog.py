"""The `?` guide: guided tours of the main screens (content in plumbcenter/guide.py, shared with the CLI).

Kept out of mainwindow.py on purpose: `install_guide(window)` is the only hook, so restyles of the
window do not touch this file.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QVBoxLayout, QWidget)

from ..guide import TOURS


class GuideDialog(QDialog):
    """Non-modal: each step switches the main window to the page it talks about."""

    def __init__(self, window: Optional[QWidget] = None) -> None:
        super().__init__(window)
        self._window = window
        self.setWindowTitle("PlumbCenter guide")
        self.setModal(False)
        self.resize(760, 400)
        self._tour = 0
        self._step = 0

        self.tours = QListWidget(self)
        self.tours.setAccessibleName("Tours")
        for tour in TOURS:
            self.tours.addItem(tour.title)
        self.tours.setFixedWidth(250)
        self.tours.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tours.currentRowChanged.connect(self.start_tour)

        # Step card: badge, title, body, then the matching terminal command in a mono subpanel.
        card = QFrame(self)
        card.setProperty("panel", True)
        self.counter = QLabel(card)
        self.counter.setProperty("badge", True)
        self.counter.setProperty("badgeTone", "info")
        self.title = QLabel(card)
        self.title.setProperty("role", "sectionTitle")
        self.body = QLabel(card)
        self.body.setProperty("role", "cardBody")
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cli_box = QFrame(card)
        self.cli_box.setProperty("subpanel", True)
        cli_lay = QVBoxLayout(self.cli_box)
        cli_lay.setContentsMargins(10, 8, 10, 8)
        cli_lay.setSpacing(2)
        cli_caption = QLabel("In a terminal", self.cli_box)
        cli_caption.setProperty("role", "muted")
        self.cli = QLabel(self.cli_box)
        self.cli.setProperty("role", "mono")
        self.cli.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cli_lay.addWidget(cli_caption)
        cli_lay.addWidget(self.cli)
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 14, 16, 14)
        card_lay.setSpacing(8)
        card_lay.addWidget(self.counter, 0, Qt.AlignmentFlag.AlignLeft)
        card_lay.addWidget(self.title)
        card_lay.addWidget(self.body)
        card_lay.addStretch(1)
        card_lay.addWidget(self.cli_box)

        self.back_btn = QPushButton("Back", self)
        self.back_btn.clicked.connect(lambda: self.show_step(self._step - 1))
        self.next_btn = QPushButton("Next", self)
        self.next_btn.setProperty("variant", "primary")
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self._next)
        close_btn = QPushButton("Close", self)
        close_btn.setProperty("variant", "ghost")
        close_btn.clicked.connect(self.close)

        header = QLabel("Guided tours", self)
        header.setProperty("role", "pageTitle")
        sub = QLabel("Each step opens the screen it explains. Press ? or F1 any time.", self)
        sub.setProperty("role", "pageSubtitle")

        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(card, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(close_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.back_btn)
        buttons.addWidget(self.next_btn)
        right.addLayout(buttons)
        body_row = QHBoxLayout()
        body_row.setSpacing(16)
        body_row.addWidget(self.tours)
        body_row.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(4)
        layout.addWidget(header)
        layout.addWidget(sub)
        layout.addSpacing(12)
        layout.addLayout(body_row, 1)
        self.tours.setCurrentRow(0)

    def start_tour(self, index: int) -> None:
        if 0 <= index < len(TOURS):
            self._tour = index
            self.show_step(0)

    def show_step(self, index: int) -> None:
        steps = TOURS[self._tour].steps
        self._step = max(0, min(index, len(steps) - 1))
        step = steps[self._step]
        self.counter.setText(f"Step {self._step + 1} of {len(steps)}")
        self.title.setText(step.title)
        self.body.setText(step.body)
        self.cli.setText(step.cli or "")
        self.cli_box.setVisible(bool(step.cli))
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
        hint.setToolTip(hint.toolTip() + " · ? or F1 guided tours")
        bar = hint.parentWidget().layout() if hint.parentWidget() is not None else None
        if bar is not None:   # a real button in the status bar, so the mouse opens it too
            btn = window.guide_button = QPushButton("?  Guide", hint.parentWidget())
            btn.setProperty("variant", "ghost")
            btn.setFlat(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip("Guided tours (? or F1)")
            btn.setAccessibleName("Open the guide")
            btn.clicked.connect(lambda: open_guide(window))
            bar.insertWidget(bar.indexOf(hint) + 1, btn)


FIRST_RUN_KEY = "guide/first_run_shown"


def show_guide_on_first_run(window: QWidget, settings, tries: int = 20) -> Optional[GuideDialog]:
    """Open the tours once, the first time PlumbCenter starts on this computer.

    Waits until the main window is on screen (a dialog opened before it has nothing to sit on), and
    records the tour as seen only once it is visible, so a start that never showed it tries again.
    """
    if str(settings.value(FIRST_RUN_KEY, "")).lower() in ("1", "true"):
        return None
    if not window.isVisible() or window.isMinimized():
        if tries > 0:
            QTimer.singleShot(500, lambda: show_guide_on_first_run(window, settings, tries - 1))
        return None
    dlg = open_guide(window)
    if dlg is not None and dlg.isVisible():
        settings.setValue(FIRST_RUN_KEY, True)
        settings.sync()
    return dlg
