"""Shared fixtures for offscreen PySide6 GUI tests."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QThreadPool
from PySide6.QtTest import QTest

from plumbcenter.gui.app import create_application


@pytest.fixture(scope="session")
def qapp():
    app = create_application(["plumbcenter-test"])
    yield app


@pytest.fixture(autouse=True)
def _destroy_windows_after_each_test():
    """Delete every window a test leaves behind.

    ``win.close()`` only hides a window. Leaked windows stay alive in the session-wide
    QApplication, and each later ``QApplication.setStyleSheet`` re-polishes all of their
    widgets: the suite got slower with every test (11 minutes under load, read as a hang).
    """
    yield
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return
    QThreadPool.globalInstance().waitForDone(30000)   # no worker may call back into a dead widget
    QCoreApplication.processEvents()                  # deliver their queued results first
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


@pytest.fixture()
def isolated_settings(tmp_path: Path) -> QSettings:
    ini_path = tmp_path / "plumbcenter-settings.ini"
    return QSettings(str(ini_path), QSettings.Format.IniFormat)


@pytest.fixture(scope="session")
def temp_workspace(tmp_path_factory) -> Path:
    """Create a temp workspace with two fake git checkouts (plumbcheck, plumbdoctor)."""
    ws = tmp_path_factory.mktemp("workspace")

    # Create a real minimal git repo for plumbcheck with package.json
    pc = ws / "plumbcheck"
    pc.mkdir()
    (pc / "package.json").write_text('{"name": "plumbcheck", "version": "1.2.3"}\n', encoding="utf-8")
    subprocess.run(["git", "init"], cwd=str(pc), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@plumbnote.dev"], cwd=str(pc), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(pc), capture_output=True, check=True)
    subprocess.run(["git", "add", "."], cwd=str(pc), capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(pc), capture_output=True, check=True)

    # Create a real minimal git repo for plumbdoctor
    pd = ws / "plumbdoctor"
    pd.mkdir()
    (pd / "README.md").write_text("# PlumbDoctor\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=str(pd), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@plumbnote.dev"], cwd=str(pd), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(pd), capture_output=True, check=True)
    subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(pd), capture_output=True, check=True)

    return ws


def wait_for_background(ms: int = 120, timeout_ms: int = 30000) -> None:
    """Flush QThreadPool and Qt event loop cleanly in offscreen tests."""
    QThreadPool.globalInstance().waitForDone(timeout_ms)
    QTest.qWait(ms)


@pytest.fixture()
def provider_store(tmp_path: Path, monkeypatch):
    """Return a real ProviderStore backed by MemoryBackend in a temp PLUMBNOTE_HOME."""
    plumbnote_home = tmp_path / "plumbnote_home"
    plumbnote_home.mkdir()
    monkeypatch.setenv("PLUMBNOTE_HOME", str(plumbnote_home))

    from plumbcenter.providers.secrets import MemoryBackend
    from plumbcenter.providers.store import ProviderStore

    return ProviderStore(home=plumbnote_home, secrets=MemoryBackend())
