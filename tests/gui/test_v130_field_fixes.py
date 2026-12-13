"""GUI fixes from the hands-on v1.3.0 test: launch crashes, live Running state, Update all, the Guide
button and the first-run tour. Offscreen; no network, no real installs."""

from __future__ import annotations

import subprocess
import sys
import threading
import time

from plumbcenter import runner
from plumbcenter.gui import guide_dialog
from plumbcenter.gui.guide_dialog import GuideDialog, show_guide_on_first_run
from tests.gui.test_hub_pages import _pump, _status, _window


def test_a_launch_that_crashes_shows_a_red_toast_with_view_log(qapp, isolated_settings, temp_workspace,
                                                               provider_store, monkeypatch):
    proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(2)"])
    runner._children[proc.pid] = proc
    proc.wait(timeout=30)
    monkeypatch.setattr(runner, "status", lambda app_id=None: [])
    monkeypatch.setattr(runner, "tail_log", lambda a, b, lines=50: "ModuleNotFoundError: plumbnote_common")
    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        page = win.apps_page
        opened = []
        monkeypatch.setattr(page, "_on_open_logs", lambda a, b: opened.append((a, b)))
        page._launches[proc.pid] = ("plumbdoctor", "app", time.time())
        page._apply_procs([])
        toast = next(t for t in win.toast._toasts if t.property("toastTone") == "danger")
        assert "exit code 2" in toast.label.text() and "plumbnote_common" in toast.label.text()
        assert toast.action_btn.text() == "View log"
        toast.action_btn.click()
        assert opened == [("plumbdoctor", "app")] and not page._launches
    finally:
        win.close()


def test_cards_follow_the_process_table_and_never_lose_a_click(qapp, isolated_settings, temp_workspace,
                                                                provider_store, monkeypatch):
    rows = [{"app": "plumbcheck", "action": "studio", "pid": 4242, "running": True,
             "started_at": time.time(), "url": None, "log": None}]
    monkeypatch.setattr(runner, "status", lambda app_id=None: list(rows))
    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        win.show()
        page = win.apps_page
        assert _pump(qapp, lambda: page.summary_badge.text().endswith("1 running"))
        card = page._cards["plumbcheck"]
        assert card.running_badge.isVisibleTo(card)

        rows.clear()   # the app window was closed outside PlumbCenter
        page.poll_processes()
        assert _pump(qapp, lambda: "running" not in page.summary_badge.text())
        assert not card.running_badge.isVisibleTo(card)

        # A refresh with the same cards must not re-add them: that hid them mid-click (the lost first click).
        added = []
        in_grid = page.grid_layout.count()
        monkeypatch.setattr(page.grid_layout, "addWidget", lambda *a: added.append(a))
        page._relayout_cards()
        assert added == [] and page.grid_layout.count() == in_grid > 0   # and none taken out (1.3.1)
    finally:
        win.close()


def test_update_all_queues_rows_and_ends_with_one_summary(qapp, isolated_settings, temp_workspace,
                                                          provider_store):
    sweep = [
        _status("plumbcenter", "PlumbCenter", True, "1.0.0", "1.1.0", "update", True),
        _status("plumbdoctor", "PlumbDoctor", True, "1.0.0", "1.3.0", "update", True),
        _status("plumbcode", "PlumbCode", True, "1.0.0", "1.3.0", "update", True),
        _status("plumbgate", "PlumbGate", False, None, "1.0.0", "unknown"),
    ]
    gate = threading.Event()
    applied = []

    def apply(app_id, root=None):
        gate.wait(10)
        applied.append(app_id)
        if app_id == "plumbcode":
            raise RuntimeError("working tree has uncommitted changes")
        return {"ok": True, "action": "updated", "ref": "v1.3.0", "commit": "abc"}

    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        page = win.updates_page
        page._checker = lambda root: sweep
        page._apply = apply
        refreshed = []
        page._on_updated = lambda: refreshed.append(True)
        page.check()
        assert _pump(qapp, lambda: len(page._rows) == 4 and page.update_all_btn.isEnabled())

        page.update_all_btn.click()
        # One at a time, in order; PlumbCenter itself (restarts) and missing apps are left out.
        assert page._rows["plumbdoctor"].action_btn.text() == "Working..."
        assert page._rows["plumbcode"].action_btn.text() == "Queued"
        assert page._rows["plumbcenter"].action_btn.text() != "Queued"
        assert not page.check_btn.isEnabled() and not page.update_all_btn.isEnabled()

        gate.set()
        assert _pump(qapp, lambda: not page._busy() and page.check_btn.isEnabled())
        assert applied == ["plumbdoctor", "plumbcode"]
        assert refreshed == [True]   # the Apps cards were refreshed right after the update that worked
        texts = [t.label.text() for t in win.toast._toasts]
        assert any("Updated 1 of 2 apps" in t and "PlumbCode" in t for t in texts)
        assert not any(t.startswith("PlumbDoctor: updated") for t in texts)   # one summary, not one per app
    finally:
        gate.set()
        win.close()


def test_the_footer_guide_is_a_button(qapp, isolated_settings, temp_workspace, provider_store):
    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        win.guide_button.click()
        assert isinstance(win._guide_dialog, GuideDialog) and win._guide_dialog.isVisible()
        win._guide_dialog.close()
    finally:
        win.close()


def test_the_tour_opens_once_on_first_run(qapp, isolated_settings, temp_workspace, provider_store, monkeypatch):
    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        # Not on screen yet: no dialog, and the tour is not marked as seen (1.3.1 marked it anyway).
        monkeypatch.setattr(guide_dialog.QTimer, "singleShot", lambda ms, fn: None)
        assert show_guide_on_first_run(win, isolated_settings) is None
        assert not isolated_settings.value(guide_dialog.FIRST_RUN_KEY)
        win.show()
        dlg = show_guide_on_first_run(win, isolated_settings)
        assert isinstance(dlg, GuideDialog) and dlg.isVisible()
        assert str(isolated_settings.value(guide_dialog.FIRST_RUN_KEY)).lower() == "true"
        dlg.close()
        assert show_guide_on_first_run(win, isolated_settings) is None   # once only
    finally:
        win.close()


def test_a_window_saved_on_a_missing_monitor_comes_back_on_screen(qapp, isolated_settings, temp_workspace,
                                                                  provider_store):
    win = _window(isolated_settings, temp_workspace, provider_store)
    win.move(-20000, -20000)
    win.save_geometry()
    win.close()
    again = _window(isolated_settings, temp_workspace, provider_store)
    try:
        screen = qapp.primaryScreen().availableGeometry()
        assert screen.intersects(again.frameGeometry())
    finally:
        again.close()


def test_hub_update_result_and_download_progress_are_shown(qapp, isolated_settings, temp_workspace,
                                                           provider_store):
    from plumbcenter.gui.pages.updates import download_text, report_hub_update
    assert download_text(45 * 2**20, 90 * 2**20) == "Downloading 50%"
    assert download_text(12 * 2**20, 0) == "Downloading 12 MB"
    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        report_hub_update(win.toast, None)
        assert not win.toast._toasts
        report_hub_update(win.toast, {"ok": False, "version": "1.3.2", "reason": "the folder stayed in use"})
        report_hub_update(win.toast, {"ok": True, "version": "1.3.2", "reason": ""})
        texts = {t.property("toastTone"): t.label.text() for t in win.toast._toasts}
        assert texts["danger"] == "Update to 1.3.2 failed: the folder stayed in use. Nothing was changed."
        assert texts["success"] == "PlumbCenter updated to 1.3.2."
    finally:
        win.close()


def test_the_hub_row_shows_download_progress(qapp, isolated_settings, temp_workspace, provider_store):
    gate = threading.Event()

    def apply(app_id, root=None, progress=None):
        progress(30 * 2**20, 90 * 2**20)
        gate.wait(10)
        return {"ok": True, "action": "downloaded", "tag": "v9.0.0", "path": str(temp_workspace / "x.zip")}

    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        page = win.updates_page
        page._checker = lambda root: [_status("plumbcenter", "PlumbCenter", True, "1.0.0", "9.0.0", "update", True)]
        page._apply = apply
        page.check()
        assert _pump(qapp, lambda: "plumbcenter" in page._rows)
        page._enqueue("plumbcenter")
        assert _pump(qapp, lambda: page._rows["plumbcenter"].action_btn.text() == "Downloading 33%")
    finally:
        gate.set()
        win.close()


def test_update_all_keeps_its_progress_when_a_check_finishes_meanwhile(qapp, isolated_settings, temp_workspace,
                                                                       provider_store):
    """1.3.2: the page's own check ended after Update all and rebuilt every row as "Update available"."""
    sweep = [
        _status("plumbdoctor", "PlumbDoctor", True, "1.0.0", "1.3.0", "update", True),
        _status("plumbcode", "PlumbCode", True, "1.0.0", "1.3.0", "update", True),
    ]
    gate = threading.Event()

    def apply(app_id, root=None):
        gate.wait(10)
        return {"ok": True, "action": "updated", "ref": "v1.3.0", "commit": "abc"}

    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        page = win.updates_page
        page._checker = lambda root: sweep
        page._apply = apply
        page._on_updated = lambda: None
        page.check()
        assert _pump(qapp, lambda: len(page._rows) == 2 and page.update_all_btn.isEnabled())
        page.update_all_btn.click()
        assert page.update_all_btn.text() == "Updating..." and not page.update_all_btn.isEnabled()
        page._show(sweep)   # a check that was already running comes back now
        assert page._rows["plumbdoctor"].action_btn.text() == "Working..."
        assert page._rows["plumbcode"].action_btn.text() == "Queued"
        gate.set()
        assert _pump(qapp, lambda: not page._busy() and page.check_btn.isEnabled())
        assert page.update_all_btn.text() == "Update all"
    finally:
        gate.set()
        win.close()
