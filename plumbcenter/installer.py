"""Installation and update of Plumbnote apps."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional

from .discovery import find_checkout, hub_root
from .registry import AppSpec, GITHUB_OWNER, LEGACY_OWNERS, get_app


class InstallError(Exception):
    """Raised when installation cannot proceed."""
    pass


class UnknownAppError(InstallError):
    """Raised when app id is not in the registry."""
    pass


# Hook for tests to override clone URL
def clone_url_for(app: AppSpec) -> str:
    """Return the clone URL for an app. Can be monkeypatched in tests."""
    return app.clone_url


def _run_git(path: Path, args: list, timeout: int = 30) -> subprocess.CompletedProcess:
    """Run git command in path, return CompletedProcess."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", "-C", str(path)] + args,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def _is_inside_root(path: Path, root: Path) -> bool:
    """Check if path is inside root (no path escape)."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _try_git(path: Path, args: list, timeout: int = 30):
    """Run git, translating timeouts / missing git into InstallError."""
    try:
        return _run_git(path, args, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise InstallError(f"git {' '.join(args)} timed out")
    except FileNotFoundError:
        raise InstallError("git is not installed or not on PATH")


def _rmtree(path: Path) -> None:
    """rmtree that also removes the read-only files git writes on Windows."""
    def _force(func, p, _exc):
        os.chmod(p, 0o700)
        func(p)
    shutil.rmtree(path, onerror=_force)


def _norm_url(url: str) -> str:
    url = url.strip().replace("\\", "/").rstrip("/").lower()
    return url[:-4] if url.endswith(".git") else url


def _is_official_origin(app: AppSpec, origin: str) -> bool:
    got = _norm_url(origin)
    if got == _norm_url(clone_url_for(app)):
        return True
    return any(got in (f"https://github.com/{owner}/{app.id}", f"git@github.com:{owner}/{app.id}")
               for owner in (GITHUB_OWNER.lower(),) + LEGACY_OWNERS)


def install(app_id: str, root: Optional[Path] = None) -> Dict[str, Any]:
    """Clone app into root/dir_names[0]. Returns dict with ok/action/path."""
    app = get_app(app_id)
    if app is None:
        raise UnknownAppError(f"unknown app: {app_id}")

    if root is None:
        root = hub_root()
    root = Path(root)

    # The checkout may live under an alias dir_name, e.g. "plumcheck" for plumbcheck.
    target_dir = find_checkout(app, root)
    if target_dir is not None:
        raise InstallError("already installed")

    # Clone target must stay inside root (reject path escapes).
    candidate = root / app.dir_names[0]
    if not _is_inside_root(candidate, root):
        raise InstallError("target path escapes root")

    # Ensure root exists.
    root.mkdir(parents=True, exist_ok=True)

    # If a non-git folder already exists at the primary dir name, refuse (never overwrite).
    primary = root / app.dir_names[0]
    if primary.exists() and not (primary / ".git").exists():
        raise InstallError(
            f"{app_id}: target folder {app.dir_names[0]} already exists and is not a git checkout"
        )

    # Clone the repo into the first available alias dir name.
    url = clone_url_for(app)
    result = _try_git(root, ["clone", url, app.dir_names[0]], timeout=300)
    if result.returncode != 0:
        # `primary` did not exist before the clone (checked above), so a leftover is ours.
        if primary.exists():
            _rmtree(primary)
        raise InstallError(
            f"git clone failed: {result.stderr.strip() or 'no output from git'}. "
            f"Check your network connection and that {url} is reachable, then try again."
        )

    installed_dir = root / app.dir_names[0]
    return {
        "ok": True,
        "app": app_id,
        "path": str(installed_dir),
        "action": "cloned",
        "output": result.stdout.strip(),
    }


def update(app_id: str, root: Optional[Path] = None) -> Dict[str, Any]:
    """Fetch and pull with --ff-only. Returns dict with ok/action/path."""
    app = get_app(app_id)
    if app is None:
        raise UnknownAppError(f"unknown app: {app_id}")

    if root is None:
        root = hub_root()
    root = Path(root)

    # The checkout may live under an alias dir_name; refuse if none found.
    target_dir = find_checkout(app, root)
    if target_dir is None:
        raise InstallError("not installed")

    # Reject path escapes.
    if not _is_inside_root(target_dir, root):
        raise InstallError("target path escapes root")

    # Only pull code the hub will later run from the official repository.
    origin = _try_git(target_dir, ["remote", "get-url", "origin"]).stdout.strip()
    if not _is_official_origin(app, origin):
        raise InstallError(
            f"{app_id}: origin is {origin or 'not set'}, not {app.clone_url}. "
            "The hub only updates official checkouts; update this one with git yourself."
        )

    # Check for dirty work tree: update refuses.
    if _try_git(target_dir, ["status", "--porcelain"]).stdout.strip():
        raise InstallError(
            f"{app_id}: working tree has uncommitted changes. "
            f"Commit, stash or discard them in {target_dir}, then update again."
        )

    # Fetch, then pull with --ff-only.
    try:
        fetch_result = _run_git(target_dir, ["fetch"], timeout=120)
        pull_result = _run_git(target_dir, ["pull", "--ff-only"], timeout=120)
    except subprocess.TimeoutExpired:
        raise InstallError(f"git operations timed out for {app_id}")
    except FileNotFoundError:
        raise InstallError("git is not installed or not on PATH")

    if fetch_result.returncode != 0:
        raise InstallError(f"git fetch failed: {fetch_result.stderr.strip()}")

    if pull_result.returncode != 0:
        if "fast-forward" in pull_result.stderr.lower() or "not possible" in pull_result.stderr.lower():
            raise InstallError(f"{app_id}: pull is not a fast-forward")
        raise InstallError(f"git pull failed: {pull_result.stderr.strip()}")

    out = (pull_result.stdout or pull_result.stderr or "").strip()
    if "already up to date" in out.lower():
        action = "up-to-date"
    else:
        action = "updated"

    return {
        "ok": True,
        "app": app_id,
        "path": str(target_dir),
        "action": action,
        "output": out,
    }


def uninstall(app_id: str, root: Optional[Path] = None, force: bool = False) -> Dict[str, Any]:
    """Delete an app's checkout. Refuses while it runs, and (unless ``force``) when the
    checkout holds work that exists nowhere else: uncommitted changes or unpushed commits."""
    app = get_app(app_id)
    if app is None:
        raise UnknownAppError(f"unknown app: {app_id}")
    root = Path(root) if root is not None else hub_root()
    target_dir = find_checkout(app, root)
    if target_dir is None:
        raise InstallError("not installed")
    if not _is_inside_root(target_dir, root):
        raise InstallError("target path escapes root")

    from . import runner  # late: runner imports discovery, keep installer import-light
    if runner.status(app.id):
        raise InstallError(f"{app.id} is running; stop it first")

    if not force:
        status = _try_git(target_dir, ["status", "--porcelain"])
        unpushed = _try_git(target_dir, ["log", "--branches", "--not", "--remotes", "--oneline", "-1"])
        if status.returncode != 0 or unpushed.returncode != 0:
            # Could not look: never assume the folder is clean.
            raise InstallError(
                f"{app.id}: git could not inspect {target_dir} "
                f"({(status.stderr or unpushed.stderr).strip() or 'no output'}). "
                "Nothing was deleted. Fix the checkout, or uninstall with force."
            )
        if status.stdout.strip():
            raise InstallError(
                f"{app.id}: {target_dir} has uncommitted changes; uninstalling would delete them. "
                "Commit or back them up, or uninstall with force."
            )
        if unpushed.stdout.strip():   # commits on a local branch that no remote has
            raise InstallError(
                f"{app.id}: {target_dir} has commits that were never pushed; uninstalling would "
                "delete them. Push them, or uninstall with force."
            )
    # Rename first: it fails up front when a file is locked, instead of deleting half a checkout.
    trash = target_dir.with_name(target_dir.name + ".removing")
    try:
        if trash.exists():
            _rmtree(trash)   # leftover of an earlier, interrupted uninstall
        os.rename(target_dir, trash)
    except OSError as exc:
        raise InstallError(f"could not delete {target_dir}: {exc}. Nothing was deleted. "
                           "Close programs using that folder and retry.")
    try:
        _rmtree(trash)
    except OSError as exc:
        raise InstallError(f"{app.id} is uninstalled, but {trash} could not be fully deleted: {exc}. "
                           "Delete that folder yourself.")
    return {"ok": True, "app": app.id, "path": str(target_dir), "action": "uninstalled"}
