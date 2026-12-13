"""Apps installed by their own installer (not cloned by PlumbCenter) are found and launched."""
import os
import shutil
import subprocess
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


@pytest.mark.parametrize("app_id", ["plumbcode", "plumbbridge"])
def test_command_line_apps_launch_their_tui_in_a_console_that_closes_on_quit(app_id):
    app = get_app(app_id)
    launch = next(a for a in app.actions if a.kind == "serve")   # the card's primary button
    assert (launch.name, launch.label, launch.console) == ("app", "Launch", True)
    # The window closes on a normal quit; `|| pause` keeps "pip install ...[tui]" readable on a failure.
    assert launch.argv == ("cmd", "/c", "{python}", "-m", app_id, "tui", "||", "pause")
    assert app.extras == "tui"   # "Set up" installs Textual
    assert app.action("terminal").argv[-1] == "--help"   # the fallback stays


def test_installed_command_line_app_launches_tui_with_its_own_exe(local, monkeypatch):
    exe = _touch(local / "plumbcode" / "venv" / "Scripts" / "plumbcode.exe")
    monkeypatch.setattr(runner.shutil, "which", lambda name: "cmd.exe" if name == "cmd" else None)
    app = get_app("plumbcode")
    launch, terminal = runner._installed_argv(app, app.action("app"), None), runner._installed_argv(
        app, app.action("terminal"), None)
    assert launch[:2] == ["cmd.exe", "/c"] and launch[3:] == ["tui", "||", "pause"]
    assert terminal[:2] == ["cmd.exe", "/k"]   # Open in terminal stays open for the next command
    assert Path(launch[2]).samefile(exe)   # macOS: case-insensitive, either spelling
    assert terminal[-1] == "--help"


def test_health_reports_an_external_install(local, monkeypatch, tmp_path):
    _touch(local / "PlumbGate" / "bin" / "plumbgate-gui.exe")
    assert runner.health("plumbgate", root=tmp_path / "hub")["state"] == "ok"


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe line parsing")
@pytest.mark.parametrize("code", [0, 3])
def test_tui_command_line_survives_spaces_and_parens_and_pauses_only_on_failure(tmp_path, code):
    """`cmd /c "<python> -m app tui || pause"` with the worst path Windows ships: spaces and `(x86)`."""
    folder = tmp_path / "Program Files (x86)" / "my app"
    folder.mkdir(parents=True)
    fake_python = folder / "python.cmd"
    fake_python.write_text(f"@echo %*> \"{tmp_path / 'args.txt'}\"\r\n@exit /b {code}\r\n", encoding="ascii")
    marker = tmp_path / "paused.txt"
    argv = [shutil.which("cmd"), "/c", str(fake_python), "-m", "plumbcode", "tui", "||",
            "echo", "paused>", str(marker)]   # stands in for `pause`, which would wait for a key
    line = runner._command_line(argv)
    assert isinstance(line, str)
    subprocess.run(line, capture_output=True, text=True, timeout=30)
    assert (tmp_path / "args.txt").read_text().strip() == "-m plumbcode tui"
    assert marker.exists() is (code != 0)


def test_command_line_leaves_other_argv_alone():
    assert runner._command_line(["cmd.exe", "/k", "x", "--help"]) == ["cmd.exe", "/k", "x", "--help"]
    assert runner._command_line(["python", "-m", "plumbgate"]) == ["python", "-m", "plumbgate"]
