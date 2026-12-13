"""Fixes from the hands-on v1.3.0 test on Windows: dependencies after Update (B1), the desktop build
Launch runs (B2) and launch crashes (exit codes). No network, no real installs."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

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
    assert "installed outside PlumbCenter" in res["notice"] and "stop it first" in res["notice"]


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


# -- 1.3.1 re-test ----------------------------------------------------------------------------------

def test_gui_apps_launch_without_a_console(tmp_path, monkeypatch):
    """A venv's python.exe re-launches the real interpreter, which got its own empty console (Doctor)."""
    from plumbcenter.registry import REGISTRY
    for spec in REGISTRY:
        launch = spec.action("app")
        if launch is not None and not launch.console and "{python}" in launch.argv:
            assert launch.windowed, spec.id
    if sys.platform != "win32":   # pathlib cannot fake Windows paths elsewhere
        assert runner._windowed("/usr/bin/python3") == "/usr/bin/python3"
        return
    scripts = tmp_path / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    (scripts / "python.exe").write_bytes(b"")
    assert runner._windowed(str(scripts / "python.exe")) == str(scripts / "python.exe")   # no pythonw: keep
    (scripts / "pythonw.exe").write_bytes(b"")
    assert runner._windowed(str(scripts / "python.exe")) == str(scripts / "pythonw.exe")
    monkeypatch.setattr(runner, "_check_python_version", lambda python, checkout: None)
    argv = runner._build_argv(get_app("plumbdoctor").action("app"), tmp_path)
    assert argv[0] == str(scripts / "pythonw.exe") and argv[1:] == ["-m", "plumbdoctor.gui.app"]
    demo = runner._build_argv(get_app("plumbdoctor").action("demo"), tmp_path)
    assert demo[0] == str(scripts / "python.exe")   # captured output: stays python.exe


def test_update_also_upgrades_the_installer_venv_next_to_a_checkout(monkeypatch, checkout):
    """PlumbGate's Start Menu entry opened its own installer's 1.2.0 venv; Update left it there."""
    _patch_update(monkeypatch, _status(app_path="D:/apps/PlumbGate/bin/plumbgate-gui.exe"))
    seen = []
    monkeypatch.setattr(outside, "update", lambda app_id, fetcher=None: seen.append(app_id) or
                        {"ok": True, "action": "updated", "ref": "v1.3.0"})
    res = updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())
    assert seen == [APP] and "problems" not in res


def test_an_unknown_outside_launcher_is_not_an_update_problem(monkeypatch, checkout):
    _patch_update(monkeypatch, _status(app_path="C:/tools/plumbdoctor.exe"))

    def unknown(app_id, fetcher=None):
        raise updater.UpdaterError("PlumbDoctor: could not tell how it was installed; update it with its own installer")

    monkeypatch.setattr(outside, "update", unknown)
    assert "notice" not in updater.apply_update(APP, root=checkout.parent, fetcher=lambda repo: _rel())


def test_check_flags_a_stale_start_menu_venv_even_when_the_checkout_is_current(monkeypatch):
    st = _status(version="1.3.0", app_path="C:/L/PlumbDoctor/bin/plumbdoctor-gui.exe")
    monkeypatch.setattr(outside, "describe", lambda app: ("venv", Path("C:/L/PlumbDoctor/venv"), "1.2.0"))
    res = {s.app_id: s for s in updater.check_updates(statuses=[st], fetcher=lambda repo: _rel())}[APP]
    assert res.update_available and res.state == "update"
    assert "1.2.0" in res.message and "Start Menu" in res.message
    monkeypatch.setattr(outside, "describe", lambda app: ("venv", Path("C:/L/PlumbDoctor/venv"), "1.3.0"))
    res = {s.app_id: s for s in updater.check_updates(statuses=[st], fetcher=lambda repo: _rel())}[APP]
    assert not res.update_available and res.state == "up-to-date"


def test_installer_prints_progress_only_for_the_big_download():
    ps1 = (Path(__file__).resolve().parent.parent / "install.ps1").read_text(encoding="utf-8")
    assert "$total -gt 1MB" in ps1


def test_a_desktop_build_reports_the_version_stamped_in_its_exe(tmp_path, monkeypatch):
    """PlumbStudio 1.3.2 showed v1.1.0: Apps & features still had the first install's DisplayVersion."""
    monkeypatch.setattr(outside, "_registry_version", lambda name: "1.1.0")
    monkeypatch.setattr(outside, "exe_version", lambda path: "1.3.2" if path.name == "PlumbStudio.exe" else None)
    assert outside.installed_version(get_app("plumbstudio"), "desktop", tmp_path) == "1.3.2"
    monkeypatch.setattr(outside, "exe_version", lambda path: None)
    assert outside.installed_version(get_app("plumbstudio"), "desktop", tmp_path) == "1.1.0"


@pytest.mark.skipif(sys.platform != "win32", reason="reads a Windows version resource")
def test_exe_version_reads_a_real_version_resource(tmp_path):
    assert outside.exe_version(Path(sys.executable)) is not None
    assert outside.exe_version(tmp_path / "missing.exe") is None
