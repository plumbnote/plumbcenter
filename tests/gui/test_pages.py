"""Tests for Apps, Providers, Settings, and Diagnostics pages."""

from __future__ import annotations

import json
import sys
import types
from dataclasses import dataclass
from pathlib import Path

from plumbcenter.gui.mainwindow import MainWindow
from plumbcenter.registry import REGISTRY
from tests.gui.conftest import wait_for_background


def test_apps_page_reflects_temp_workspace(qapp, isolated_settings, temp_workspace, provider_store):
    isolated_settings.setValue("workspace/root", str(temp_workspace))
    win = MainWindow(settings=isolated_settings, provider_store=provider_store)
    win.show()
    wait_for_background(150)

    try:
        apps = win.apps_page
        assert len(apps._cards) == len(REGISTRY) == 7
        assert "2/7 installed" in apps.summary_badge.text()

        pc_card = apps._cards["plumbcheck"]
        assert pc_card.install_btn.isHidden() is True
        assert pc_card.version_badge.text() == "v1.2.3"

        code_card = apps._cards["plumbcode"]
        assert code_card.install_btn.isHidden() is False

        # Filter to installed only -> 2 visible
        apps._set_filter("installed")
        visible = [c for c in apps._cards.values() if not c.isHidden()]
        assert len(visible) == 2
        apps._set_filter("available")
        assert len([c for c in apps._cards.values() if not c.isHidden()]) == 5

        # Installed vs available: uninstall only where there is something to remove.
        assert pc_card.uninstall_btn.isHidden() is False
        assert code_card.uninstall_btn.isHidden() is True
        dr_card = apps._cards["plumbdoctor"]
        assert dr_card.primary_action_btn.text() == "Launch"

        # A running desktop app has nothing to "open": the button says so and Uninstall hides.
        dr_card.update_state(apps._statuses["plumbdoctor"], running_proc={"action": "app", "url": None})
        assert dr_card.primary_action_btn.text() == "Running" and not dr_card.primary_action_btn.isEnabled()
        assert dr_card.uninstall_btn.isHidden() is True
    finally:
        win.close()


def test_uninstall_asks_first_and_cancel_keeps_the_checkout(qapp, isolated_settings, temp_workspace,
                                                            provider_store, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    isolated_settings.setValue("workspace/root", str(temp_workspace))
    win = MainWindow(settings=isolated_settings, provider_store=provider_store)
    win.show()
    wait_for_background(150)
    try:
        asked = []
        monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.informativeText()) or 0)
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: None)   # dismissed = cancel
        win.apps_page._on_uninstall("plumbdoctor")
        wait_for_background(150)
        assert asked and str(temp_workspace / "plumbdoctor") in asked[0]
        assert (temp_workspace / "plumbdoctor").is_dir()
    finally:
        win.close()


def test_uninstall_lists_ignored_files_and_asks_a_second_time(qapp, isolated_settings, temp_workspace,
                                                              provider_store, monkeypatch):
    from PySide6.QtWidgets import QMessageBox, QPlainTextEdit
    from plumbcenter import installer

    isolated_settings.setValue("workspace/root", str(temp_workspace))
    win = MainWindow(settings=isolated_settings, provider_store=provider_store)
    win.show()
    wait_for_background(150)
    try:
        asked, deleted = [], []
        monkeypatch.setattr(installer, "ignored_user_files", lambda app_id, root=None: [".env", "data/"])
        monkeypatch.setattr(installer, "uninstall", lambda *a, **k: deleted.append(k))
        def _exec(self):
            listing = self.findChild(QPlainTextEdit)   # the second dialog lists files in a text area
            asked.append(listing.toPlainText() if listing else self.informativeText())
            return 0

        monkeypatch.setattr(QMessageBox, "exec", _exec)
        # Confirm the first dialog, dismiss the second.
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: next(
            (b for b in self.buttons() if b.text() == "Uninstall"), None))
        win.apps_page._on_uninstall("plumbdoctor")
        wait_for_background(150)
        assert len(asked) == 2 and ".env" in asked[1] and "data/" in asked[1]
        assert deleted == []
    finally:
        win.close()


def test_providers_save_test_and_defaults_without_leaking_key(
    qapp, isolated_settings, temp_workspace, provider_store, monkeypatch
):
    sentinel_key = "sk-SENTINEL-NEVER-WRITE-TO-JSON-998877"
    isolated_settings.setValue("workspace/root", str(temp_workspace))
    win = MainWindow(settings=isolated_settings, provider_store=provider_store)
    win.show()
    win.navigate("providers")
    wait_for_background()

    try:
        page = win.providers_page
        openai_card = page._cards["openai"]
        ollama_card = page._cards["ollama"]

        # Only Ollama has an editable base URL
        assert openai_card.url_input.isReadOnly() is True
        assert ollama_card.url_input.isReadOnly() is False

        # Save OpenAI with sentinel key
        openai_card.enable_cb.setChecked(True)
        openai_card.key_input.setText(sentinel_key)
        openai_card.model_input.setText("gpt-4.1-mini")
        openai_card.save_btn.click()
        wait_for_background()

        # Key field MUST be cleared and NEVER echoed back
        assert openai_card.key_input.text() == ""
        assert sentinel_key not in openai_card.key_input.placeholderText()
        assert openai_card.key_badge.text() == "Key saved"
        assert provider_store.get_key("openai") == sentinel_key

        # Assign per-app default
        combo = page._default_combos["plumbcheck"]
        idx = combo.findData("openai")
        assert idx >= 0
        combo.setCurrentIndex(idx)
        wait_for_background()

        # Verify providers.json is valid JSON and NEVER contains the sentinel key
        plumbnote_home = Path(provider_store.home if hasattr(provider_store, "home") else provider_store._home)
        json_file = plumbnote_home / "providers.json"
        assert json_file.is_file()
        raw_text = json_file.read_text(encoding="utf-8")
        assert sentinel_key not in raw_text
        data = json.loads(raw_text)
        assert data["defaults"]["plumbcheck"] == "openai"
        assert data["providers"]["openai"]["enabled"] is True

        # Mock tester.test_connection and click Test connection
        @dataclass
        class _FakeTestResult:
            ok: bool
            status: int
            message: str
            latency_ms: int

        fake_tester = types.SimpleNamespace(
            test_connection=lambda spec, api_key, base_url=None, timeout=10.0: _FakeTestResult(
                ok=(api_key == sentinel_key), status=200, message="Authenticated", latency_ms=42
            )
        )
        fake_pkg = types.ModuleType("plumbcenter.providers")
        fake_pkg.tester = fake_tester
        monkeypatch.setitem(sys.modules, "plumbcenter.providers", fake_pkg)
        monkeypatch.setitem(sys.modules, "plumbcenter.providers.tester", fake_tester)

        openai_card.test_btn.click()
        wait_for_background(150)
        assert "Authenticated" in openai_card.test_status_label.text()
        assert "42 ms" in openai_card.test_status_label.text()
        assert sentinel_key not in openai_card.test_status_label.text()
    finally:
        win.close()


def test_diagnostics_page_populates_and_copies_report(
    qapp, isolated_settings, temp_workspace, provider_store, monkeypatch
):
    from plumbcenter.gui.pages import diagnostics as diag_mod

    monkeypatch.setattr(diag_mod, "_probe_cmd", lambda cmd: f"{cmd[0]} mock-1.0")
    isolated_settings.setValue("workspace/root", str(temp_workspace))
    win = MainWindow(settings=isolated_settings, provider_store=provider_store)
    win.show()
    win.navigate("diagnostics")
    wait_for_background(250)

    try:
        diag = win.diagnostics_page
        assert diag.table.rowCount() == len(REGISTRY)
        report = diag.format_report_text()
        assert "PlumbCenter Diagnostics Report" in report
        assert "PlumbCheck" in report
        diag.copy_report()
        assert qapp.clipboard().text() == report
    finally:
        win.close()


def test_uninstall_dialog_lists_every_file_it_will_delete(qapp):
    from PySide6.QtWidgets import QPlainTextEdit, QWidget

    from plumbcenter.gui.pages.apps import _ignored_files_box

    ignored = [f"data/file{i}.db" for i in range(40)]
    parent = QWidget()  # keep the parent alive, or Qt deletes the box
    box, _btn = _ignored_files_box(parent, "PlumbDoctor", ignored)
    shown = box.findChild(QPlainTextEdit).toPlainText().splitlines()
    assert shown == ignored  # files 16+ are not deleted unseen
