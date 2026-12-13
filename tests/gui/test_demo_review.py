"""Problems found while capturing the demo video: labels that misled or were clipped."""

from __future__ import annotations

import time

from plumbcenter import runner
from plumbcenter.gui.widgets.app_card import AppCard
from plumbcenter.registry import REGISTRY

from .test_hub_pages import _pump, _window


def test_provider_chip_only_on_apps_that_use_a_provider(qapp):
    # README "Works with": PlumbCheck and PlumbBridge do not read providers.json, PlumbScout not yet.
    assert {a.id for a in REGISTRY if not a.uses_providers} == {"plumbcheck", "plumbscout", "plumbbridge"}
    for spec in REGISTRY:
        card = AppCard(spec)
        assert card.provider_btn.isHidden() is not spec.uses_providers, spec.id


def test_filter_field_shows_its_whole_placeholder(qapp, isolated_settings, temp_workspace, provider_store):
    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        win.resize(1600, 1000)
        win.show()
        qapp.processEvents()
        box = win.apps_page.search_input
        text_room = box.width() - 60   # frame, stylesheet padding and the clear button
        assert box.fontMetrics().horizontalAdvance(box.placeholderText()) <= text_room
    finally:
        win.close()


def test_empty_log_of_a_selected_process_is_explained(qapp, isolated_settings, temp_workspace,
                                                      provider_store, monkeypatch):
    rows = [{"app": "plumbgate", "action": "app", "pid": 4242, "running": True,
             "started_at": time.time() - 5, "url": None, "log": None}]
    monkeypatch.setattr(runner, "status", lambda app_id=None: list(rows))
    monkeypatch.setattr(runner, "tail_log", lambda a, b, lines=50: "")
    win = _window(isolated_settings, temp_workspace, provider_store)
    try:
        page = win.processes_page
        win.navigate("processes")
        assert _pump(qapp, lambda: page.table.rowCount() == 1)
        assert page.selected() is not None
        assert "Select a process" not in page.log.placeholderText()
        assert page.log.placeholderText().startswith("No output yet")
    finally:
        win.close()
