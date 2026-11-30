"""CLI surfaces for v1.1: cached update metadata and provider health history."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stderr, redirect_stdout

import plumbcenter.cli as cli
from plumbcenter import updater
from plumbcenter.providers import history
from plumbcenter.providers.health import HealthEntry


def _run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(args)
    return code, out.getvalue(), err.getvalue()


def test_updates_reads_empty_cache_without_network():
    code, out, err = _run(["updates"])
    assert code == 0 and "no cached update check yet" in out and err == ""


def test_updates_refresh_saves_and_prints_metadata(monkeypatch):
    rel = updater.ReleaseInfo("stepan4002/plumbcenter", "v1.1.0", "1.1.0",
                              "https://github.com/stepan4002/plumbcenter/releases/tag/v1.1.0",
                              published_at="2026-11-30T18:00:00Z",
                              assets=(updater.ReleaseAsset("PlumbCenter-1.1.0-win64.zip", "https://github.com/x", 10),))
    statuses = [updater.UpdateStatus("plumbcenter", "PlumbCenter", True, "1.0.0", "1.1.0",
                                     rel.url, True, "update", "v1.1.0 available", rel)]
    monkeypatch.setattr(updater, "check_updates", lambda *a, **k: statuses)

    code, out, _ = _run(["updates", "--refresh", "--json"])
    assert code == 0
    payload = json.loads(out)
    assert payload["statuses"][0]["asset_name"] == "PlumbCenter-1.1.0-win64.zip"
    assert payload["generated_at"]
    assert updater.load_cache()["statuses"][0]["app_id"] == "plumbcenter"

    code, out, _ = _run(["updates", "--json"])
    assert code == 0 and json.loads(out)["statuses"][0]["latest"] == "1.1.0"


def test_providers_health_history_prints_rollup():
    history.record([HealthEntry("openai", "OpenAI", "fail", 5, "x")],
                   checked_at="2026-11-30T19:00:00Z")
    history.record([HealthEntry("openai", "OpenAI", "fail", 7, "x")],
                   checked_at="2026-11-30T19:05:00Z")
    code, out, _ = _run(["providers", "health", "--history", "5"])
    assert code == 0
    assert "checks: 2" in out and "openai" in out and "2" in out


def test_providers_health_history_json_is_redacted():
    history.record([HealthEntry("openai", "OpenAI", "ok", 10, "SECRET", "$1 left")],
                   checked_at="2026-11-30T19:00:00Z")
    code, out, _ = _run(["providers", "health", "--history", "1", "--json"])
    assert code == 0
    payload = json.loads(out)
    assert payload["summary"]["providers"]["openai"]["last_quota"] == "$1 left"
    assert "SECRET" not in out
