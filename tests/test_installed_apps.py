"""Apps installed by their own installer (not cloned by PlumbCenter) are found and launched."""
from pathlib import Path

import pytest

from plumbcenter import discovery, runner
from plumbcenter.discovery import find_installed as real_find_installed   # conftest stubs the module attribute
from plumbcenter.registry import get_app


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(discovery, "find_installed", real_find_installed)
    return tmp_path


def test_finds_each_installer_layout(local):
    gate = _touch(local / "PlumbGate" / "bin" / "plumbgate-gui.exe")
    check = _touch(local / "Programs" / "PlumbCheck" / "PlumbCheck.exe")
    code = _touch(local / "plumbcode" / "venv" / "Scripts" / "plumbcode.exe")
    assert real_find_installed(get_app("plumbgate")) == gate
    assert real_find_installed(get_app("plumbcheck")) == check
    assert real_find_installed(get_app("plumbcode")).samefile(code)   # macOS: case-insensitive, either spelling
    assert real_find_installed(get_app("plumbbridge")) is None


def test_desktop_build_beats_gui_script(local):
    _touch(local / "PlumbStudio" / "venv" / "Scripts" / "plumbstudio-gui.exe")
    desktop = _touch(local / "Programs" / "PlumbStudio" / "PlumbStudio.exe")
    app = get_app("plumbstudio")
    assert real_find_installed(app) == desktop
    assert discovery.launcher_kind(app, desktop) == "desktop"


def test_launch_prefers_desktop_build_even_with_a_checkout(local, tmp_path):
    exe = _touch(local / "Programs" / "PlumbCheck" / "PlumbCheck.exe")
    app = get_app("plumbcheck")
    assert runner._installed_argv(app, app.action("studio"), checkout=tmp_path) == [str(exe)]


def test_gui_script_used_only_without_a_checkout(local, tmp_path):
    exe = _touch(local / "PlumbGate" / "bin" / "plumbgate-gui.exe")
    app = get_app("plumbgate")
    assert runner._installed_argv(app, app.action("app"), checkout=None) == [str(exe)]
    assert runner._installed_argv(app, app.action("app"), checkout=tmp_path) is None


def test_cli_only_install_cannot_open_a_window(local):
    _touch(local / "PlumbDoctor" / "bin" / "plumbdoctor.exe")
    app = get_app("plumbdoctor")
    with pytest.raises(runner.RunnerError, match="command-line tool only"):
        runner._installed_argv(app, app.action("app"), checkout=None)


def test_command_line_apps_open_a_terminal():
    for app_id in ("plumbcode", "plumbbridge"):
        action = get_app(app_id).action("terminal")
        assert action.kind == "serve" and action.console and action.argv[:2] == ("cmd", "/k")


def test_health_reports_an_external_install(local, monkeypatch, tmp_path):
    _touch(local / "PlumbGate" / "bin" / "plumbgate-gui.exe")
    assert runner.health("plumbgate", root=tmp_path / "hub")["state"] == "ok"
