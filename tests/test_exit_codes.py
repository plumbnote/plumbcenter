"""The suite exit-code table (README, "Exit codes"): one case per code. No network."""
import pytest

from plumbcenter import cli, installer
from plumbcenter.providers import health
from tests.test_installer import make_checkout


def _demo(root, body):
    checkout = make_checkout(root / "plumbgate", "plumbgate")
    (checkout / "demo").mkdir()
    (checkout / "demo" / "run.py").write_text(body)


def test_0_success(tmp_path):
    assert cli.main(["--root", str(tmp_path), "list"]) == 0


def test_1_a_safety_check_refuses(tmp_path, capsys):
    make_checkout(tmp_path / "plumbgate", "plumbgate", origin="https://example.invalid/evil.git")
    assert cli.main(["--root", str(tmp_path), "run", "plumbgate", "demo"]) == 1
    assert "official repository" in capsys.readouterr().err


def test_1_a_provider_is_down(tmp_path, monkeypatch):
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))
    monkeypatch.setattr(health, "ping_all", lambda store: [health.HealthEntry("openai", "OpenAI", "fail")])
    assert cli.main(["providers", "health", "--no-record"]) == 1


@pytest.mark.parametrize("argv", [["run", "nope"], ["install", "nope"], ["run", "plumbgate", "demo"]])
def test_2_usage_or_input_error(tmp_path, argv, capsys):
    assert cli.main(["--root", str(tmp_path), *argv]) == 2   # unknown app / not installed
    err = capsys.readouterr().err
    assert err.startswith("plumbcenter: error: ") and "Traceback" not in err


def test_2_bad_flags():
    with pytest.raises(SystemExit) as exc:
        cli.main(["list", "--no-such-flag"])
    assert exc.value.code == 2


def test_3_clone_failure(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(installer, "clone_url_for", lambda app: str(tmp_path / "no-such-repo.git"))
    assert cli.main(["--root", str(tmp_path / "hub"), "install", "plumbdoctor", "--main"]) == 3
    assert "git clone failed" in capsys.readouterr().err


def test_3_unexpected_error_is_one_line_unless_debug(tmp_path, monkeypatch, capsys):
    def boom(*_a, **_k):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(cli.discovery, "scan", boom)
    assert cli.main(["--root", str(tmp_path), "list"]) == 3
    assert capsys.readouterr().err == "plumbcenter: error: disk on fire\n"
    monkeypatch.setenv("PLUMB_DEBUG", "1")
    assert cli.main(["--root", str(tmp_path), "list"]) == 3
    assert "Traceback" in capsys.readouterr().err


def test_130_interrupted(tmp_path, monkeypatch, capsys):
    def interrupt(*_a, **_k):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.discovery, "scan", interrupt)
    assert cli.main(["--root", str(tmp_path), "list"]) == 130
    assert capsys.readouterr().err == "plumbcenter: error: interrupted\n"


@pytest.mark.parametrize("app_code", [1, 7])
def test_run_passes_the_apps_own_exit_code_through(tmp_path, app_code):
    _demo(tmp_path, f"import sys; sys.exit({app_code})\n")
    assert cli.main(["--root", str(tmp_path), "run", "plumbgate", "demo"]) == app_code


def test_run_timeout_is_a_runtime_error(tmp_path, monkeypatch):
    _demo(tmp_path, "import time; time.sleep(30)\n")
    real = cli._load_runner().run_action
    monkeypatch.setattr(cli._load_runner(), "run_action", lambda *a, **k: real(*a, **{**k, "timeout": 1}))
    assert cli.main(["--root", str(tmp_path), "run", "plumbgate", "demo"]) == 3
