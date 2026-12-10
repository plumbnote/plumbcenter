"""`plumbcenter status` / the card hint (nextstep.py), `plumbcenter setup`, and the
actionable unknown-app / not-installed messages. No network: health and the update cache are faked."""
import json

import pytest

from plumbcenter import cli, runner, updater
from plumbcenter.nextstep import next_step
from plumbcenter.registry import REGISTRY
from tests.test_installer import make_checkout


# --- next_step: one case per state -------------------------------------------------------

def test_not_installed_says_install():
    step = next_step("plumbdoctor", installed=False)
    assert step["state"] == "not-installed"
    assert step["command"] == "plumbcenter install plumbdoctor"


@pytest.mark.parametrize("reason, fix", [
    ("missing executable: node", "Install node and make sure it is on PATH."),
    ("not a checkout of the official repository", "github.com/plumbnote/plumbgate"),
    ("plumbgate needs Python 3.10 or newer", "Plumbgate needs Python 3.10 or newer."),
])
def test_broken_turns_the_reason_into_a_fix(reason, fix):
    step = next_step("plumbgate", True, {"state": "error", "reasons": [reason, "uncommitted changes"]})
    assert step["state"] == "broken" and step["reason"] == reason
    assert fix in step["hint"] and step["command"] is None


def test_missing_node_modules_says_setup():
    step = next_step("plumbcheck", True, {"state": "warn", "reasons": ["dependencies not installed (click Set up)"]})
    assert step["state"] == "needs-setup" and step["command"] == "plumbcenter setup plumbcheck"


def test_update_available_says_update_unless_the_folder_has_local_changes():
    upd = {"app_id": "plumbscout", "state": "update", "latest": "v1.4.0"}
    step = next_step("plumbscout", True, {"state": "ok", "reasons": []}, upd)
    assert step["state"] == "update-available" and step["command"] == "plumbcenter update plumbscout"
    assert "v1.4.0" in step["hint"]
    dirty = next_step("plumbscout", True, {"state": "warn", "reasons": ["uncommitted changes"]}, upd)
    assert dirty["command"] is None and "local changes" in dirty["hint"]   # update would refuse


@pytest.mark.parametrize("app_id, command", [("plumbdoctor", "plumbcenter start plumbdoctor"),
                                             ("plumbcode", "plumbcenter run plumbcode")])
def test_ready_points_at_the_first_thing_to_launch(app_id, command):
    step = next_step(app_id, True, {"state": "ok", "reasons": []}, {"state": "up-to-date"})
    assert step == {"state": "ready", "reason": "ready", "command": command, "hint": None}


# --- CLI --------------------------------------------------------------------------------

def test_status_on_an_empty_root_says_install_for_every_app(tmp_path, capsys):
    assert cli.main(["--root", str(tmp_path), "status"]) == 0
    out = capsys.readouterr().out
    for app in REGISTRY:
        assert f"plumbcenter install {app.id}" in out
    assert "nothing installed yet. Try one: plumbcenter install plumbdoctor" in out


def test_status_with_an_app_but_no_update_check_suggests_a_refresh(tmp_path, capsys, monkeypatch):
    make_checkout(tmp_path / "plumbscout", "plumbscout")
    monkeypatch.setattr(runner, "health", lambda app_id, root=None: {"state": "ok", "reasons": []})
    assert cli.main(["--root", str(tmp_path), "status"]) == 0
    out = capsys.readouterr().out
    assert "updates --refresh" in out and "nothing installed yet" not in out


def test_status_exits_1_when_an_installed_app_is_broken(tmp_path, capsys):
    make_checkout(tmp_path / "plumbgate", "plumbgate", origin="https://example.invalid/evil.git")
    assert cli.main(["--root", str(tmp_path), "status", "--json"]) == 1
    rows = {r["app"]: r for r in json.loads(capsys.readouterr().out)}
    assert rows["plumbgate"]["state"] == "broken"
    assert rows["plumbdoctor"]["state"] == "not-installed"


def test_status_reads_the_cached_update_check(tmp_path, capsys, monkeypatch):
    make_checkout(tmp_path / "plumbscout", "plumbscout")
    monkeypatch.setattr(runner, "health", lambda app_id, root=None: {"state": "ok", "reasons": []})
    monkeypatch.setattr(updater, "load_cache", lambda path=None: {
        "statuses": [{"app_id": "plumbscout", "state": "update", "latest": "v9.0.0"}]})
    assert cli.main(["--root", str(tmp_path), "status"]) == 0
    out = capsys.readouterr().out
    assert "plumbcenter update plumbscout" in out and "updates --refresh" not in out


def test_status_ignores_a_cached_update_the_checkout_already_has(tmp_path, capsys, monkeypatch):
    """After `update`, the cached 'update available' row is for an older version: drop it."""
    make_checkout(tmp_path / "plumbscout", "plumbscout")
    monkeypatch.setattr(runner, "health", lambda app_id, root=None: {"state": "ok", "reasons": []})
    monkeypatch.setattr(updater, "load_cache", lambda path=None: {
        "statuses": [{"app_id": "plumbscout", "state": "update", "current": "v1.0.0", "latest": "v9.0.0"}]})
    monkeypatch.setattr(cli.discovery, "_get_version", lambda app, path: "v9.0.0")
    assert cli.main(["--root", str(tmp_path), "status", "--json"]) == 0
    rows = {r["app"]: r for r in json.loads(capsys.readouterr().out)}
    assert rows["plumbscout"]["state"] == "ready"


def test_setup_runs_the_runner_and_prints_where(tmp_path, capsys, monkeypatch):
    seen = {}

    def fake_setup(app_id, root=None):
        seen["app"] = app_id
        return {"message": "Virtual environment ready", "path": str(tmp_path / ".venv")}

    monkeypatch.setattr(runner, "setup_venv", fake_setup)   # never pip install in a test
    make_checkout(tmp_path / "plumbdoctor", "plumbdoctor")
    assert cli.main(["--root", str(tmp_path), "setup", "plumbdoctor"]) == 0
    captured = capsys.readouterr()
    assert seen["app"] == "plumbdoctor" and "Virtual environment ready" in captured.out
    assert "can take a few minutes" in captured.err   # progress goes to stderr, results to stdout


def test_setup_of_an_app_that_is_not_installed_says_how_to_install_it(tmp_path, capsys):
    assert cli.main(["--root", str(tmp_path), "setup", "plumbdoctor"]) == 2
    err = capsys.readouterr().err
    assert "install it first: plumbcenter install plumbdoctor" in err
    assert "can take a few minutes" not in err   # no progress promise for a set-up that cannot start


@pytest.mark.parametrize("argv", [["info", "nope"], ["run", "nope"], ["install", "nope"], ["setup", "nope"],
                                  ["providers", "set-default", "nope", "openai"]])
def test_unknown_app_lists_the_known_ids(tmp_path, argv, capsys):
    assert cli.main(["--root", str(tmp_path), *argv]) == 2
    err = capsys.readouterr().err
    assert "unknown app: nope (known apps: plumbcheck, plumbcode," in err and err.count("\n") == 1


def test_run_of_an_app_that_is_not_installed_says_how_to_install_it(tmp_path, capsys):
    assert cli.main(["--root", str(tmp_path), "run", "plumbgate"]) == 2
    assert "plumbgate is not installed; install it first: plumbcenter install plumbgate" in capsys.readouterr().err


def test_help_has_examples_and_the_exit_code_table(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "examples:" in out and "plumbcenter status" in out and "plumbcenter install plumbdoctor" in out
    assert "130  interrupted" in out
