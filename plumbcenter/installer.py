"""Installation and update of Plumbnote apps."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional
from urllib.parse import urlsplit, urlunsplit

from .discovery import find_checkout, hub_root
from .registry import AppSpec, get_app, not_installed_message, unknown_app_message
from .proc import NO_WINDOW


class InstallError(Exception):
    """Raised when installation cannot proceed."""

    def __init__(self, message: str = "", exit_code: int = 3) -> None:
        super().__init__(message)
        self.exit_code = exit_code   # README "Exit codes": 1 refused by a safety check, 2 bad input, 3 runtime


class UnknownAppError(InstallError):
    """Raised when app id is not in the registry."""

    def __init__(self, message: str = "") -> None:
        super().__init__(message, exit_code=2)


# Hook for tests to override clone URL
def clone_url_for(app: AppSpec) -> str:
    """Return the clone URL for an app. Can be monkeypatched in tests."""
    return app.clone_url


def _run_git(path: Path, args: list, timeout: int = 30) -> subprocess.CompletedProcess:
    """Run git command in path, return CompletedProcess."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    # Never walk up into an enclosing repo: a broken checkout must not report its parent's state.
    env["GIT_CEILING_DIRECTORIES"] = str(Path(path).resolve().parent)
    return subprocess.run(
        ["git", "-C", str(path)] + args,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env, **NO_WINDOW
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


def _strip_userinfo(url: str) -> str:
    """Drop ``user:token@`` from a scheme URL, so credentials are never compared or shown."""
    parts = urlsplit(url.strip())
    if parts.scheme and "@" in parts.netloc:
        return urlunsplit(parts._replace(netloc=parts.netloc.rsplit("@", 1)[1]))
    return url.strip()


def _norm_url(url: str) -> str:
    url = _strip_userinfo(url).replace("\\", "/").rstrip("/").lower()
    return url[:-4] if url.endswith(".git") else url


def _on_github(origin: str, repos) -> bool:
    got = _norm_url(origin)
    return any(got in (f"https://github.com/{repo}", f"git@github.com:{repo}", f"ssh://github.com/{repo}")
               for repo in repos)


# The personal account that held the apps before the plumbnote organisation. It is no longer
# registered and anyone could claim it: never trust or fetch from it. `update` only moves a
# checkout that still points there to the official repository. (Split so the old name is not
# written whole anywhere in the repository.)
_PRE_RENAME_OWNER = "stepan" + "4002"


def _is_official_origin(app: AppSpec, origin: str) -> bool:
    if _norm_url(origin) == _norm_url(clone_url_for(app)):
        return True
    return _on_github(origin, [app.repo.lower()])


def _is_pre_rename_origin(app: AppSpec, origin: str) -> bool:
    return _on_github(origin, [f"{_PRE_RENAME_OWNER}/{app.id}"])


def origin_problem(app: AppSpec, checkout: Path) -> Optional[str]:
    """None when ``checkout`` was cloned from the app's official repository, else a reason
    that is safe to show (credentials in the origin URL are removed)."""
    origin = _try_git(checkout, ["remote", "get-url", "origin"]).stdout.strip()
    if _is_official_origin(app, origin):
        return None
    hint = f" (an address from before the rename: `plumbcenter update {app.id}` moves it)" if \
        _is_pre_rename_origin(app, origin) else ""
    return f"{app.id}: origin of {checkout} is {_strip_userinfo(origin) or 'not set'}, not {app.clone_url}{hint}"


def _tag_commit(target_dir: Path, tag: str) -> str:
    """Commit a release tag points at, or "" when the checkout has no such tag."""
    return _try_git(target_dir, ["rev-parse", "--verify", "-q", f"refs/tags/{tag}^{{commit}}"]).stdout.strip()


def _head(target_dir: Path) -> str:
    return _try_git(target_dir, ["rev-parse", "--short", "HEAD"]).stdout.strip()


# Written into .git at install time: uninstall only deletes folders the hub cloned itself.
_MARKER = "plumbcenter-installed"
# Ignored paths that "Set up" or a build recreates; anything else ignored may be user data.
# Generic names (build, dist, .cache...) only count at the top of the checkout: exports/dist/ may be data.
_REBUILDABLE_TOP = (".venv", "venv", "build", "dist", ".tox", ".cache", ".plumbcenter")
_REBUILDABLE_ANY = ("node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache")


def _ignored_user_files(target_dir: Path) -> list:
    """Git-ignored paths in the checkout that are not rebuildable caches (.env, data/...)."""
    res = _try_git(target_dir, ["status", "--porcelain", "--ignored=matching"])
    if res.returncode != 0:
        raise InstallError(f"git could not inspect {target_dir} ({res.stderr.strip() or 'no output'}). "
                           "Nothing was deleted.")
    found = []
    for line in res.stdout.splitlines():
        if not line.startswith("!! "):
            continue
        path = line[3:].strip().strip('"')
        parts = [p for p in path.split("/") if p]
        rebuildable = (parts and parts[0] in _REBUILDABLE_TOP) or any(
            p in _REBUILDABLE_ANY or p.endswith((".egg-info", ".pyc")) for p in parts)
        if not rebuildable:
            found.append(path)
    return found


def ignored_user_files(app_id: str, root: Optional[Path] = None) -> list:
    """What an uninstall would delete that git does not track and no build recreates."""
    app = get_app(app_id)
    target_dir = find_checkout(app, Path(root) if root is not None else hub_root()) if app else None
    return _ignored_user_files(target_dir) if target_dir else []


def install(app_id: str, root: Optional[Path] = None, tag: Optional[str] = None) -> Dict[str, Any]:
    """Clone app into root/dir_names[0], at release ``tag`` when given (else the default
    branch). Returns dict with ok/action/path/commit."""
    app = get_app(app_id)
    if app is None:
        raise UnknownAppError(unknown_app_message(app_id))

    if root is None:
        root = hub_root()
    root = Path(root)

    # The checkout may live under an alias dir_name, e.g. "plumcheck" for plumbcheck.
    target_dir = find_checkout(app, root)
    if target_dir is not None:
        raise InstallError("already installed", exit_code=2)

    # Clone target must stay inside root (reject path escapes).
    candidate = root / app.dir_names[0]
    if not _is_inside_root(candidate, root):
        raise InstallError("target path escapes root", exit_code=2)

    # Ensure root exists.
    root.mkdir(parents=True, exist_ok=True)

    # If a non-git folder already exists at the primary dir name, refuse (never overwrite).
    primary = root / app.dir_names[0]
    if primary.exists() and not (primary / ".git").exists():
        raise InstallError(
            f"{app_id}: target folder {app.dir_names[0]} already exists and is not a git checkout",
            exit_code=2,
        )

    # Clone the repo into the first available alias dir name.
    url = clone_url_for(app)
    # `primary` did not exist before the clone (checked above), so any leftover is ours.
    try:
        result = _try_git(root, ["clone", url, app.dir_names[0]], timeout=300)
    except InstallError:   # timed out after git had made the folder
        if primary.exists():
            _rmtree(primary)
        raise
    if result.returncode != 0:
        if primary.exists():
            _rmtree(primary)
        raise InstallError(
            f"git clone failed: {result.stderr.strip() or 'no output from git'}. "
            f"Check your network connection and that {url} is reachable, then try again."
        )

    installed_dir = root / app.dir_names[0]
    (installed_dir / ".git" / _MARKER).write_text("cloned by plumbcenter\n", encoding="utf-8")
    if tag:
        sha = _tag_commit(installed_dir, tag)
        if not sha:
            _rmtree(installed_dir)
            raise InstallError(f"{app_id}: release tag {tag} is not in {url}. Nothing was installed.", exit_code=2)
        # Fresh clone, nothing local to lose: move the branch back to the release commit.
        reset = _try_git(installed_dir, ["reset", "--hard", "-q", sha])
        if reset.returncode != 0:
            _rmtree(installed_dir)
            raise InstallError(f"{app_id}: could not check out {tag}: {reset.stderr.strip()}")
    return {
        "ok": True,
        "app": app_id,
        "path": str(installed_dir),
        "action": "cloned",
        "ref": tag or "default branch",
        "commit": _head(installed_dir),
        "output": result.stdout.strip(),
    }


def update(app_id: str, root: Optional[Path] = None, tag: Optional[str] = None) -> Dict[str, Any]:
    """Fetch, then fast-forward to release ``tag`` when given, else to ``origin/<branch>``.
    Returns dict with ok/action/path/ref/commit."""
    app = get_app(app_id)
    if app is None:
        raise UnknownAppError(unknown_app_message(app_id))

    if root is None:
        root = hub_root()
    root = Path(root)

    # The checkout may live under an alias dir_name; refuse if none found.
    target_dir = find_checkout(app, root)
    if target_dir is None:
        raise InstallError(not_installed_message(app.id), exit_code=2)

    # Reject path escapes.
    if not _is_inside_root(target_dir, root):
        raise InstallError("target path escapes root", exit_code=2)

    # A pre-rename origin must never serve a fetch: point it at the official repository first.
    if _is_pre_rename_origin(app, _try_git(target_dir, ["remote", "get-url", "origin"]).stdout.strip()):
        moved = _try_git(target_dir, ["remote", "set-url", "origin", clone_url_for(app)])
        if moved.returncode != 0:
            raise InstallError(f"{app_id}: could not point origin at {app.clone_url}: {moved.stderr.strip()}")

    # Only pull code the hub will later run from the official repository.
    problem = origin_problem(app, target_dir)
    if problem:
        raise InstallError(f"{problem}. The hub only updates official checkouts; "
                           "update this one with git yourself.", exit_code=1)

    # Check for dirty work tree: update refuses.
    if _try_git(target_dir, ["status", "--porcelain"]).stdout.strip():
        raise InstallError(
            f"{app_id}: working tree has uncommitted changes. "
            f"Commit, stash or discard them in {target_dir}, then update again.",
            exit_code=1,
        )

    # `git pull` follows branch.<name>.remote, which may be a remote we never checked: pin to origin.
    branch = _try_git(target_dir, ["symbolic-ref", "--short", "-q", "HEAD"]).stdout.strip()
    if not branch:
        raise InstallError(f"{app_id}: {target_dir} is not on a branch (detached HEAD). "
                           "Check out a branch, then update again.", exit_code=1)
    upstream_remote = _try_git(target_dir, ["config", "--get", f"branch.{branch}.remote"]).stdout.strip()
    if upstream_remote not in ("", "origin"):
        raise InstallError(
            f"{app_id}: branch {branch} tracks the remote '{upstream_remote}', not origin. "
            "The hub only updates from the official origin; update this checkout with git yourself.",
            exit_code=1,
        )
    try:
        fetch_result = _run_git(target_dir, ["fetch", "--tags", "origin"], timeout=120)
        # A failed fetch must not fast-forward to a stale origin/<branch>.
        if fetch_result.returncode != 0:
            raise InstallError(f"git fetch failed: {fetch_result.stderr.strip()}")
        ref = f"origin/{branch}"
        if tag:
            ref = _tag_commit(target_dir, tag)
            if not ref:
                raise InstallError(f"{app_id}: release tag {tag} is not in {app.clone_url}", exit_code=2)
        pull_result = _run_git(target_dir, ["merge", "--ff-only", ref], timeout=120)
    except subprocess.TimeoutExpired:
        raise InstallError(f"git operations timed out for {app_id}")
    except FileNotFoundError:
        raise InstallError("git is not installed or not on PATH")

    if pull_result.returncode != 0:
        if "fast-forward" in pull_result.stderr.lower() or "not possible" in pull_result.stderr.lower():
            raise InstallError(f"{app_id}: pull is not a fast-forward", exit_code=1)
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
        "ref": tag or f"origin/{branch}",
        "commit": _head(target_dir),
        "output": out,
    }


def uninstall(app_id: str, root: Optional[Path] = None, force: bool = False,
              delete_ignored: bool = False, foreign: bool = False,
              confirmed_ignored: Optional[list] = None) -> Dict[str, Any]:
    """Delete an app's checkout. Refuses while it runs, and when the checkout holds anything
    that exists nowhere else. Each kind needs its own override: ``force`` for uncommitted
    changes and unpushed commits (any ref, detached HEAD, stashes), ``delete_ignored`` for
    git-ignored user files (.env, data/), ``foreign`` for a folder the hub did not clone.
    ``confirmed_ignored``: the files the user was shown; with ``delete_ignored`` any other
    ignored file found now (created after the prompt) makes the uninstall refuse."""
    app = get_app(app_id)
    if app is None:
        raise UnknownAppError(unknown_app_message(app_id))
    root = Path(root) if root is not None else hub_root()
    target_dir = find_checkout(app, root)
    if target_dir is None:
        raise InstallError(not_installed_message(app.id), exit_code=2)
    if not _is_inside_root(target_dir, root):
        raise InstallError("target path escapes root", exit_code=2)

    from . import runner  # late: runner imports discovery, keep installer import-light
    if runner.status(app.id):
        raise InstallError(f"{app.id} is running; stop it first", exit_code=1)

    if not foreign and not (target_dir / ".git" / _MARKER).is_file():
        raise InstallError(
            f"{app.id}: {target_dir} was not installed by PlumbCenter (it may be your own checkout). "
            "Nothing was deleted. Delete it yourself, or run "
            f"`plumbcenter uninstall {app.id} --foreign` if you are sure.",
            exit_code=1,
        )
    trash = target_dir.with_name(target_dir.name + ".removing")
    if trash.exists():   # never delete a folder we have not inspected
        raise InstallError(
            f"{app.id}: {trash} is left over from an interrupted uninstall. Nothing was deleted. "
            "Check that folder and delete it yourself, then uninstall again.",
            exit_code=1,
        )
    if delete_ignored and confirmed_ignored is not None:
        unseen = sorted(set(_ignored_user_files(target_dir)) - set(confirmed_ignored))
        if unseen:
            raise InstallError(f"{app.id}: new files appeared since you confirmed: {', '.join(unseen[:10])}. "
                               "Nothing was deleted. Uninstall again to review them.", exit_code=1)
    if not delete_ignored:
        ignored = _ignored_user_files(target_dir)
        if ignored:
            shown = ", ".join(ignored[:10]) + (f" and {len(ignored) - 10} more" if len(ignored) > 10 else "")
            raise InstallError(
                f"{app.id}: {target_dir} holds files git does not track: {shown}. Uninstalling would "
                "delete them. Back them up, or uninstall with --delete-ignored.",
                exit_code=1,
            )
    if not force:
        status = _try_git(target_dir, ["status", "--porcelain"])
        # --all = every ref (branches, tags, refs/stash) plus HEAD, so a detached HEAD counts too.
        unpushed = _try_git(target_dir, ["log", "--all", "--not", "--remotes", "--oneline", "-1"])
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
                "Commit or back them up, or uninstall with force.",
                exit_code=1,
            )
        if unpushed.stdout.strip():   # commits or stashes that no remote has
            raise InstallError(
                f"{app.id}: {target_dir} has commits or stashes that were never pushed; uninstalling "
                "would delete them. Push them, or uninstall with force.",
                exit_code=1,
            )
    # Rename first: it fails up front when a file is locked, instead of deleting half a checkout.
    try:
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
