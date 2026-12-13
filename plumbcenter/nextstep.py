"""What to do next with an app, from what the hub already knows (no I/O here).

Shared by ``plumbcenter status`` (a command to type) and the Apps page cards (a button to click).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from .registry import get_app

# States: broken, not-installed, needs-setup, update-available, ready. `status` exits 1 only for "broken".


def _first_command(app_id: str) -> Optional[str]:
    app = get_app(app_id)
    if app is None:
        return None
    for kind, verb in (("serve", "start"), ("run", "run")):
        if any(a.kind == kind and not a.console for a in app.actions):   # a terminal is no next step in one
            return f"plumbcenter {verb} {app_id}"
    return None


def _fix_for(reason: str, app_id: str) -> str:
    """Turn one health reason into a sentence that says what to do."""
    if reason.startswith("missing executable: "):
        exe = reason.split(": ", 1)[1]
        return f"Install {exe} and make sure it is on PATH."
    if "before the rename" in reason:
        return f"Run plumbcenter update {app_id} to point it at github.com/plumbnote/{app_id}."
    if "official repository" in reason:
        return (f"This folder is not a clone of github.com/plumbnote/{app_id}. "
                f"Move it out of the apps folder, then install {app_id} again.")
    return reason[:1].upper() + reason[1:] + ("" if reason.endswith(".") else ".")


def next_step(app_id: str, installed: bool, health: Optional[Dict[str, Any]] = None,
              update: Optional[Dict[str, Any]] = None) -> Dict[str, Optional[str]]:
    """``{"state", "reason", "command", "hint"}``.

    ``health`` is ``runner.health()``; ``update`` is a row of the cached update check
    (``updater.status_to_dict``). ``command`` is for the CLI, ``hint`` for the GUI, and either
    is None when there is nothing to do.
    """
    if not installed:
        return {"state": "not-installed", "reason": "not installed",
                "command": f"plumbcenter install {app_id}", "hint": "Click Install to download it."}
    health = health or {}
    reasons = list(health.get("reasons") or [])
    if health.get("state") == "error" and reasons:
        fix = _fix_for(reasons[0], app_id)
        return {"state": "broken", "reason": reasons[0], "command": None, "hint": fix}
    if any("dependencies not installed" in r for r in reasons):
        return {"state": "needs-setup", "reason": "dependencies not installed",
                "command": f"plumbcenter setup {app_id}", "hint": "Click Set up to install its dependencies."}
    if update and update.get("state") == "update":
        latest = update.get("latest") or "a newer release"
        if "uncommitted changes" in reasons:
            return {"state": "update-available", "reason": f"{latest} is available; the folder has local changes",
                    "command": None,
                    "hint": f"{latest} is available. Commit or discard your local changes, then click Update."}
        return {"state": "update-available", "reason": f"{latest} is available",
                "command": f"plumbcenter update {app_id}", "hint": f"{latest} is available. Click Update."}
    return {"state": "ready", "reason": "; ".join(reasons) or "ready",
            "command": _first_command(app_id), "hint": None}
