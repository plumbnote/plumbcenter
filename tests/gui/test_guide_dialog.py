"""The `?` guide: the shortcut opens it, and stepping through a tour moves the window to each page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from plumbcenter.guide import TOURS
from plumbcenter.gui.guide_dialog import GuideDialog
from plumbcenter.gui.mainwindow import MainWindow
from tests.gui.conftest import wait_for_background


def test_question_mark_opens_the_guide_and_tours_drive_the_window(qapp, isolated_settings, temp_workspace,
                                                                  provider_store, monkeypatch):
    monkeypatch.setenv("PLUMBNOTE_NO_UPDATE_CHECK", "1")   # the updates tour opens that page: no network
    isolated_settings.setValue("workspace/root", str(temp_workspace))
    win = MainWindow(settings=isolated_settings, provider_store=provider_store)
    win.show()
    win.activateWindow()
    wait_for_background()
    try:
        assert "?  Guide" in win.status_hint_label.text() and "F1" in win.status_hint_label.toolTip()
        QTest.keyClick(win, Qt.Key.Key_F1)
        dlg = win._guide_dialog
        assert isinstance(dlg, GuideDialog) and dlg.isVisible()
        # Styled through the shared design system's roles, not local colours.
        assert dlg.next_btn.property("variant") == "primary" and dlg.counter.property("badge") is True
        assert dlg.cli.property("role") == "mono" and not dlg.styleSheet()
        dlg.close()
        win.activateWindow()
        qapp.processEvents()
        win.nav_buttons["apps"].setFocus()   # the Apps search box keeps `?` for typing
        QTest.keyClick(win.nav_buttons["apps"], "?", Qt.KeyboardModifier.ShiftModifier)
        assert win._guide_dialog is dlg and dlg.isVisible()

        for t, tour in enumerate(TOURS):
            dlg.tours.setCurrentRow(t)
            for n, step in enumerate(tour.steps):
                assert dlg.title.text() == step.title and dlg.cli.text() == step.cli
                assert dlg.cli_box.isHidden() is (not step.cli)   # no empty terminal box
                assert dlg.counter.text() == f"Step {n + 1} of {len(tour.steps)}"
                assert win.stack.currentWidget() is win._pages[step.page]
                assert dlg.back_btn.isEnabled() is (n > 0)
                if n < len(tour.steps) - 1:
                    dlg.next_btn.click()
        assert dlg.next_btn.text() == "Done"
        dlg.back_btn.click()
        assert dlg.title.text() == TOURS[-1].steps[-2].title
        dlg.show_step(len(TOURS[-1].steps) - 1)
        dlg.next_btn.click()
        assert not dlg.isVisible()
        wait_for_background()
    finally:
        win.close()


def test_question_mark_still_types_in_text_fields(qapp, isolated_settings, temp_workspace, provider_store):
    isolated_settings.setValue("workspace/root", str(temp_workspace))
    win = MainWindow(settings=isolated_settings, provider_store=provider_store)
    win.show()
    try:
        field = QLineEdit(win)
        field.show()
        field.setFocus()
        QTest.keyClicks(field, "what?")
        assert field.text() == "what?"
        assert getattr(win, "_guide_dialog", None) is None
    finally:
        win.close()
