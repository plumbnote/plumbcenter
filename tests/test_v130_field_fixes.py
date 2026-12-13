"""Fixes from the hands-on v1.3.0 test on Windows: dependencies after Update (B1), the desktop build
Launch runs (B2) and launch crashes (exit codes). No network, no real installs."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from plumbcenter import discovery, outside, runner, updater
from plumbcenter.discovery import AppStatus
from plumbcenter.registry import get_app

APP = "plumbdoctor"


def _status(installed=True, version="1.3.0", app_path=None, launch_version=None) -> AppStatus:
    spec = get_app(APP)
    return AppStatus(spec.id, spec.name, spec.tagline, spec.stage, spec.repo, spec.web_url, installed,
                     "/ws/plumbdoctor" if installed else None, version, "main", "abc1234", False, [],
                     app_path=app_path, launch_version=launch_version)


def _rel(tag="v1.3.0"):
    return updater.ReleaseInfo(repo=get_app(APP).repo, tag=tag, version=tag.lstrip("v"),
                               url=f"https://github.com/plumbnote/{APP}/releases/tag/{tag}")


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    co = tmp_path / "plumbdoctor"
    co.mkdir()
    monkeypatch.setattr(updater, "find_checkout", lambda app, root: co)
    return co


def _patch_update(monkeypatch, status, action="updated"):
    monkeypatch.setattr(updater, "scan", lambda root=None: [status])
    monkeypatch.setattr(updater.installer, "update",
                        lambda app_id, root=None, tag=None: {"ok": True, "app": app_id, "action": action,
                                                             "ref": tag, "commit": "def5678"})


# -- B1: an app that was set up gets its dependencies again ---------------------------------------

def test_update_reinstalls_dependencies_when_the_app_has_a_venv(monkeypatch, checkout):
    (checkout / ".venv").mkdir()
    _patch_update(monkeypatch, _status())
    calls = []
    monkeypatch.setattr(runner, "setup_venv", lambda app_id, root=None: calls.append(app_id) or {"ok": True})
    res = updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())
    assert calls == [APP] and res["action"] == "updated" and "problems" not in res


def test_update_does_not_set_up_an_app_that_never_was(monkeypatch, checkout):
    _patch_update(monkeypatch, _status())
    monkeypatch.setattr(runner, "setup_venv", lambda *a, **k: pytest.fail("no .venv: nothing to refresh"))
    assert updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())["action"] == "updated"


def test_a_failed_reinstall_keeps_the_update_and_says_to_click_set_up(monkeypatch, checkout):
    (checkout / ".venv").mkdir()
    _patch_update(monkeypatch, _status())

    def boom(app_id, root=None):
        raise runner.RunnerError("pip failed\nERROR: No matching distribution for plumbnote-common")

    monkeypatch.setattr(runner, "setup_venv", boom)
    res = updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())
    assert res["action"] == "updated"
    assert "plumbnote-common" in res["notice"] and "Set up" in res["notice"]


# -- B2: the desktop build Launch opens is the one that gets updated and shown ---------------------

def test_update_also_updates_the_desktop_build_next_to_a_checkout(monkeypatch, checkout):
    _patch_update(monkeypatch, _status(app_path="C:/Programs/PlumbDoctor/PlumbDoctor.exe",
                                       launch_version="1.1.0"), action="up-to-date")
    seen = []
    monkeypatch.setattr(outside, "update", lambda app_id, fetcher=None: seen.append(app_id) or
                        {"ok": True, "action": "updated", "ref": "v1.3.0"})
    res = updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())
    assert seen == [APP] and res["action"] == "updated" and res["desktop"] == "v1.3.0"


def test_a_current_desktop_build_is_not_an_error(monkeypatch, checkout):
    _patch_update(monkeypatch, _status(app_path="C:/P/PlumbDoctor.exe", launch_version="1.3.0"))

    def up_to_date(app_id, fetcher=None):
        raise updater.UpdaterError("PlumbDoctor 1.3.0 is up to date")

    monkeypatch.setattr(outside, "update", up_to_date)
    res = updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())
    assert "problems" not in res and "notice" not in res


def test_a_failed_desktop_update_is_reported_not_hidden(monkeypatch, checkout):
    _patch_update(monkeypatch, _status(app_path="C:/P/PlumbDoctor.exe", launch_version="1.1.0"))

    def running(app_id, fetcher=None):
        raise updater.UpdaterError("PlumbDoctor is running; stop it first")

    monkeypatch.setattr(outside, "update", running)
    res = updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())
    assert "desktop build" in res["notice"] and "stop it first" in res["notice"]


def test_check_compares_the_version_launch_runs():
    """Studio's card said 1.3.0 (the checkout) while Launch opened the 1.1.0 desktop build."""
    st = _status(version="1.3.0", app_path="C:/P/PlumbDoctor.exe", launch_version="1.1.0")
    res = {s.app_id: s for s in updater.check_updates(statuses=[st], fetcher=lambda repo: _rel())}[APP]
    assert res.current == "1.1.0" and res.update_available and res.source == "desktop"


def test_discovery_reads_the_desktop_build_version(monkeypatch, tmp_path):
    exe = tmp_path / "PlumbDoctor.exe"
    monkeypatch.setattr(discovery, "launcher_kind", lambda app, path: "desktop")
    monkeypatch.setattr(outside, "installed_version", lambda app, method, root: "1.1.0" if method == "desktop" else None)
    assert discovery._desktop_version(get_app(APP), exe) == "1.1.0"
    monkeypatch.setattr(discovery, "launcher_kind", lambda app, path: "pipx")
    assert discovery._desktop_version(get_app(APP), exe) is None
    assert discovery._desktop_version(get_app(APP), None) is None


# -- Launch failures: a child that exits non-zero within seconds is reported ----------------------

def _child(code: int) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-c", f"import sys; sys.exit({code})"])
    runner._children[proc.pid] = proc
    proc.wait(timeout=30)
    return proc


def test_a_launch_that_exits_non_zero_at_once_is_a_failure():
    proc = _child(3)
    started = time.time()
    assert runner._is_alive(proc.pid) is False          # our own child: read from its handle, no tasklist
    assert runner.exit_code(proc.pid) == 3
    assert runner.launch_failed(proc.pid, started) == 3


def test_a_clean_exit_or_a_late_crash_is_not_a_launch_failure():
    ok = _child(0)
    assert runner.launch_failed(ok.pid, time.time()) is None
    late = _child(1)
    assert runner.launch_failed(late.pid, time.time() - 60) is None   # it ran for a minute first


def test_exit_code_is_unknown_for_processes_we_did_not_start():
    assert runner.exit_code(0) is None and runner.exit_code(999999) is None
