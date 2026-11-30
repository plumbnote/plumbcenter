"""Provider health history is redacted, capped, atomic, and tolerant of corruption."""

from __future__ import annotations

import json
from pathlib import Path

from plumbcenter.providers import history
from plumbcenter.providers.health import HealthEntry

SENTINEL = "sk-history-SENTINEL-0123456789"


def _entries(ok=True):
    return [
        HealthEntry("openai", "OpenAI", "ok" if ok else "fail", 120 if ok else 5,
                    f"HTTP 200 {SENTINEL}", "$4.50 left of $10.00"),
        HealthEntry("groq", "Groq", "skipped", 0, "Not enabled"),
    ]


def test_record_writes_only_redacted_fields(tmp_path):
    path = tmp_path / "health-history.json"
    snap = history.record(_entries(), path=path, checked_at="2026-11-30T19:00:00Z")
    assert snap["checked_at"] == "2026-11-30T19:00:00Z"
    raw = path.read_text(encoding="utf-8")
    assert SENTINEL not in raw and "HTTP" not in raw
    data = json.loads(raw)
    assert data["version"] == 1 and len(data["checks"]) == 1
    assert data["checks"][0]["providers"][0] == {
        "id": "openai", "state": "ok", "latency_ms": 120, "quota": "$4.50 left of $10.00",
    }
    assert not list(tmp_path.glob("*.tmp"))


def test_record_caps_history_and_keeps_newest(tmp_path):
    path = tmp_path / "h.json"
    for i in range(history.MAX_CHECKS + 5):
        history.record(_entries(), path=path, checked_at=f"2026-11-30T19:{i:02d}:00Z")
    checks = history.load_history(path)
    assert len(checks) == history.MAX_CHECKS
    assert checks[-1]["checked_at"].endswith(":54:00Z")


def test_corrupt_or_missing_history_reads_empty(tmp_path):
    assert history.load_history(tmp_path / "missing.json") == []
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert history.load_history(bad) == []
    bad.write_text(json.dumps({"checks": "nope"}), encoding="utf-8")
    assert history.load_history(bad) == []
    assert history.summarize_history(path=bad)["providers"] == {}


def test_summary_tracks_last_state_quota_and_failure_streak(tmp_path):
    path = tmp_path / "h.json"
    history.record(_entries(True), path=path, checked_at="2026-11-30T19:00:00Z")
    history.record(_entries(False), path=path, checked_at="2026-11-30T19:05:00Z")
    history.record(_entries(False), path=path, checked_at="2026-11-30T19:10:00Z")
    summary = history.summarize_history(path=path)
    assert summary["checks"] == 3
    assert summary["last_checked"] == "2026-11-30T19:10:00Z"
    row = summary["providers"]["openai"]
    assert row["last_state"] == "fail" and row["failed"] == 2 and row["ok"] == 1
    assert row["consecutive_failures"] == 2 and row["last_ok_at"] == "2026-11-30T19:00:00Z"
    assert row["last_quota"] == "$4.50 left of $10.00"


def test_history_path_honours_plumbnote_home(tmp_path):
    assert history.history_path(tmp_path) == Path(tmp_path).resolve() / "health-history.json"
