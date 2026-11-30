"""Local provider health/quota history in ``<PLUMBNOTE_HOME>/health-history.json``.

Only the fields the health sweep already shows are stored: provider id, state,
latency, and the quota string a provider exposes. Messages, base URLs, API keys,
and request headers are never written. The file is capped and written atomically;
a corrupt or missing file reads as an empty history.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .store import plumbnote_home

__all__ = [
    "FILE_NAME", "MAX_CHECKS", "history_path", "snapshot", "record",
    "load_history", "summarize_history",
]

FILE_NAME = "health-history.json"
MAX_CHECKS = 50


def history_path(home=None) -> Path:
    return plumbnote_home(home) / FILE_NAME


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def snapshot(entries: Iterable[Any], checked_at: Optional[str] = None) -> Dict[str, Any]:
    """Minimal redacted snapshot: id, state, latency and quota only."""
    providers = []
    for e in entries:
        state = str(getattr(e, "state", "unknown"))
        if state not in ("ok", "fail", "skipped"):
            state = "unknown"
        providers.append({
            "id": str(getattr(e, "id", "")),
            "state": state,
            "latency_ms": int(getattr(e, "latency_ms", 0) or 0),
            "quota": str(getattr(e, "quota", "") or ""),
        })
    return {"checked_at": checked_at or _now(), "providers": providers}


def _read_all(path: Path) -> List[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    checks = data.get("checks") if isinstance(data, dict) else None
    if not isinstance(checks, list):
        return []
    return [c for c in checks if isinstance(c, dict) and isinstance(c.get("providers"), list)]


def load_history(path=None, home=None) -> List[Dict[str, Any]]:
    """Oldest-first valid snapshots; never raises."""
    return _read_all(Path(path) if path else history_path(home))


def record(entries: Iterable[Any], path=None, home=None, checked_at: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Append one snapshot and keep the newest ``MAX_CHECKS``. Returns it, or None if the write failed."""
    target = Path(path) if path else history_path(home)
    snap = snapshot(entries, checked_at)
    checks = _read_all(target)
    checks.append(snap)
    checks = checks[-MAX_CHECKS:]
    tmp = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(
            json.dumps({"version": 1, "checks": checks}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, target)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return None
    return snap


def summarize_history(history: Optional[List[Dict[str, Any]]] = None, path=None, home=None) -> Dict[str, Any]:
    """Per-provider rollup: last state, checks, ok/fail counts, consecutive failures, last quota."""
    checks = history if history is not None else load_history(path, home)
    out: Dict[str, Any] = {"checks": len(checks), "last_checked": checks[-1].get("checked_at") if checks else None,
                           "providers": {}}
    for check in checks:
        for p in check.get("providers") or []:
            pid = str(p.get("id") or "")
            if not pid:
                continue
            row = out["providers"].setdefault(pid, {
                "last_state": "unknown", "last_latency_ms": 0, "last_quota": "",
                "checks": 0, "ok": 0, "failed": 0, "skipped": 0,
                "consecutive_failures": 0, "last_ok_at": None,
            })
            row["checks"] += 1
            state = str(p.get("state") or "unknown")
            if state in ("ok", "fail", "skipped"):
                row[{"ok": "ok", "fail": "failed", "skipped": "skipped"}[state]] += 1
            if state == "ok":
                row["consecutive_failures"] = 0
                row["last_ok_at"] = check.get("checked_at")
            elif state == "fail":
                row["consecutive_failures"] += 1
            row["last_state"] = state
            row["last_latency_ms"] = int(p.get("latency_ms") or 0)
            if p.get("quota"):
                row["last_quota"] = str(p["quota"])
    return out
