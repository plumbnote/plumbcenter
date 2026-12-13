"""Pass 5: an unknown process check keeps the record, logs are read in a bounded window,
`providers set-key` with an empty non-console stdin exits 2, PLUMB_DEBUG accepts any non-zero value."""

import json
import os
import subprocess
import sys

import pytest

from plumbcenter import cli, runner


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("PLUMBCENTER_STATE", str(tmp_path / "state"))
    rec = {"app": "plumbgate", "action": "app", "pid": 4242, "exe": "python.exe", "log": ""}
    runner._save_procs({"plumbgate:app": rec})
    return rec


def _records():
    return runner._load_procs()


def test_a_failed_process_check_keeps_the_record(state, monkeypatch):
    monkeypatch.setattr(runner, "_is_alive", lambda *a, **k: None)   # e.g. tasklist timed out
    assert [r["pid"] for r in runner.status()] == [4242]
    with pytest.raises(runner.RunnerError):
        runner.stop("plumbgate", "app")
    assert "plumbgate:app" in _records()
    with pytest.raises(runner.RunnerError):
        runner._start_locked(runner.get_app("plumbgate"), runner.get_app("plumbgate").action("app"), None, [])
    assert "plumbgate:app" in _records()


def test_a_process_that_is_positively_gone_is_forgotten(state, monkeypatch):
    monkeypatch.setattr(runner, "_is_alive", lambda *a, **k: False)
    assert runner.status() == []
    assert _records() == {}


@pytest.mark.skipif(os.name != "nt", reason="tasklist is Windows only")
def test_tasklist_timeout_is_unknown_not_dead(monkeypatch):
    def timeout(*a, **k):
        raise subprocess.TimeoutExpired("tasklist", 10)

    monkeypatch.setattr(runner.subprocess, "run", timeout)
    assert runner._is_alive(os.getpid()) is None


def test_one_failed_windows_check_does_not_forget_a_running_app(monkeypatch):
    monkeypatch.setattr(runner.os, "name", "nt")
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    answers = iter(["", "python.exe"])                 # first tasklist misses, second sees it
    monkeypatch.setattr(runner, "_process_name", lambda pid: next(answers))
    assert runner._is_alive(1234, "python.exe") is True
    calls = []
    monkeypatch.setattr(runner, "_process_name", lambda pid: calls.append(pid) or "")
    assert runner._is_alive(1234, "python.exe") is False and len(calls) == 3   # gone after 3 misses
    monkeypatch.setattr(runner, "_process_name", lambda pid: None)
    assert runner._is_alive(1234, "python.exe") is None                       # never readable: unknown


def test_tail_log_reads_only_the_end_of_a_huge_log(tmp_path, monkeypatch):
    monkeypatch.setenv("PLUMBCENTER_STATE", str(tmp_path))
    log = tmp_path / "logs" / "plumbgate-app.log"
    log.parent.mkdir()
    log.write_bytes(b"old line\n" * 350_000 + b"last line\n")   # ~3 MB, past the 2 MB window
    assert runner._LOG_WINDOW == 2 * 1024 * 1024
    monkeypatch.setattr(type(log), "read_text", lambda *a, **k: pytest.fail("read the whole log"))
    assert runner.tail_log("plumbgate", "app", lines=2) == "old line\nlast line"


def test_status_finds_the_url_without_reading_a_whole_huge_log(state, tmp_path, monkeypatch):
    log = tmp_path / "huge.log"
    log.write_bytes(b"listening on http://127.0.0.1:5000\n" + b"x" * 2_000_000)
    state.update(app="plumbcheck", action="studio", log=str(log))   # studio has a url_pattern
    runner._save_procs({"plumbcheck:studio": state})
    monkeypatch.setattr(runner, "_is_alive", lambda *a, **k: True)
    real = type(log).read_text
    monkeypatch.setattr(type(log), "read_text",
                        lambda self, *a, **k: pytest.fail("read the whole log") if self == log else real(self, *a, **k))
    assert [r["url"] for r in runner.status()] == ["http://127.0.0.1:5000"]


def test_set_key_with_empty_non_console_stdin_exits_2(tmp_path):
    env = dict(os.environ, PLUMBNOTE_HOME=str(tmp_path), PLUMBCENTER_HOME=str(tmp_path))
    proc = subprocess.run([sys.executable, "-m", "plumbcenter", "providers", "set-key", "openai"],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30, env=env)
    assert proc.returncode == 2
    assert "no key on stdin" in proc.stderr
    assert not (tmp_path / "providers.json").exists() or "openai" not in json.loads(
        (tmp_path / "providers.json").read_text(encoding="utf-8")).get("providers", {})


@pytest.mark.parametrize("value", ["1", "true", "yes"])
def test_plumb_debug_is_on_for_any_non_zero_value(value, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.discovery, "scan", lambda *a, **k: 1 / 0)
    monkeypatch.setenv("PLUMB_DEBUG", value)
    assert cli.main(["--root", str(tmp_path), "list"]) == 3
    assert "Traceback" in capsys.readouterr().err
    monkeypatch.setenv("PLUMB_DEBUG", "0")
    assert cli.main(["--root", str(tmp_path), "list"]) == 3
    assert "Traceback" not in capsys.readouterr().err
