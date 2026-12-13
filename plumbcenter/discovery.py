"""Discovery of installed Plumbnote apps."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional, Dict, Any

from .registry import AppSpec, GITHUB_OWNER, REGISTRY, get_app
from .proc import NO_WINDOW


@dataclass
class AppStatus:
    id: str
    name: str
    tagline: str
    stage: str
    repo: str
    web_url: str
    installed: bool
    path: Optional[str]
    version: Optional[str]
    branch: Optional[str]
    commit: Optional[str]
    dirty: Optional[bool]
    actions: List[str]
    app_path: Optional[str] = None   # an install outside the workspace (desktop build, pip/pipx/venv)
    start_menu: Optional[bool] = None   # has a Start Menu shortcut (Windows only, else None)
    launch_version: Optional[str] = None   # version of the desktop build Launch runs, when there is one

    def to_dict(self) -> dict:
        return asdict(self)


def hub_root(override: Optional[str] = None) -> Path:
    """Return the directory that holds the app checkouts."""
    if override:
        return Path(override).resolve()
    env_home = os.environ.get("PLUMBCENTER_HOME")
    if env_home:
        return Path(env_home).resolve()
    return _default_root()


def _source_checkout() -> Optional[Path]:
    """The PlumbCenter git checkout this package runs from, or None when pip/exe-installed."""
    repo = Path(__file__).resolve().parent.parent
    return repo if (repo / ".git").exists() else None


def _default_root() -> Path:
    # Running from a clone: apps are its sibling folders. Installed (pip, pipx, exe): the
    # package sits in site-packages, so apps go to a per-user folder instead.
    repo = _source_checkout()
    if repo is not None:
        return repo.parent
    from .providers.store import plumbnote_home
    return plumbnote_home() / "apps"


def default_state_dir() -> Path:
    """Hub state (process table, logs, caches): PLUMBCENTER_STATE, else next to a source
    checkout, else ``<PLUMBNOTE_HOME>/plumbcenter``. Never inside site-packages."""
    env_state = os.environ.get("PLUMBCENTER_STATE")
    if env_state:
        return Path(env_state).resolve()
    repo = _source_checkout()
    if repo is not None:
        return repo / ".plumbcenter"
    from .providers.store import plumbnote_home
    return plumbnote_home() / "plumbcenter"


def find_checkout(app: AppSpec, root: Path) -> Optional[Path]:
    """Find the checkout directory for an app under root."""
    for dir_name in app.dir_names:
        candidate = root / dir_name
        if candidate.is_dir() and (candidate / ".git").exists():
            return candidate
    return None


def find_installed(app: AppSpec) -> Optional[Path]:
    """The app installed outside the workspace, best launcher first: a desktop build
    (``%LOCALAPPDATA%\\Programs\\<Name>\\<Name>.exe``), then the ``<id>-gui`` script, then the ``<id>`` CLI,
    from the family installers' folders or PATH."""
    candidates: List[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        base = Path(local)
        candidates.append(base / "Programs" / app.name / f"{app.name}.exe")
        for script in (f"{app.id}-gui", app.id):
            for folder in (app.name, app.id):   # same folder on Windows; the installers differ in case
                candidates += [base / folder / "bin" / f"{script}.exe", base / folder / "venv" / "Scripts" / f"{script}.exe"]
    for path in candidates:
        if path.is_file():
            return path
    for script in (f"{app.id}-gui", app.id):
        found = shutil.which(script)
        if found:
            return Path(found)
    return None


def launcher_kind(app: AppSpec, path: Path) -> str:
    """``desktop`` (a packaged app), ``gui`` (the ``<id>-gui`` script) or ``cli``."""
    folder = path.parent
    if folder.name.lower() == app.name.lower() and folder.parent.name.lower() == "programs":
        return "desktop"   # named like the CLI (PlumbCheck.exe), so tell it by its install folder
    return "gui" if path.stem.lower() == f"{app.id}-gui" else "cli"


def _run_git(path: Path, args: List[str], timeout: int = 15) -> Optional[str]:
    """Run git command in path, return stdout stripped, or None on failure."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    # Never walk up into an enclosing repo: a broken checkout must not report its parent's state.
    env["GIT_CEILING_DIRECTORIES"] = str(Path(path).resolve().parent)
    try:
        result = subprocess.run(
            ["git", "-C", str(path)] + args,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env, **NO_WINDOW
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def _get_version(app: AppSpec, path: Path) -> Optional[str]:
    """Get version from version_file or git describe."""
    if app.version_file:
        version_file = path / app.version_file
        if version_file.is_file():
            try:
                with open(version_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    version = data.get("version")
                    if isinstance(version, str):
                        return version
            except (json.JSONDecodeError, OSError):
                pass
    # --always: a short sha when no tag is reachable; None only when there is no commit at all.
    return _run_git(path, ["describe", "--tags", "--always"])


def _get_branch(path: Path) -> Optional[str]:
    """Get current branch name."""
    return _run_git(path, ["rev-parse", "--abbrev-ref", "HEAD"])


def _get_commit(path: Path) -> Optional[str]:
    """Get short commit SHA."""
    return _run_git(path, ["rev-parse", "--short", "HEAD"])


def _is_dirty(path: Path) -> Optional[bool]:
    """Check if working tree has uncommitted changes."""
    status = _run_git(path, ["status", "--porcelain"])
    if status is not None:
        return bool(status.strip())
    return None


def _status_for(app: AppSpec, root: Path) -> AppStatus:
    """Build an AppStatus for a single app under root."""
    checkout = find_checkout(app, root)
    if checkout:
        installed = True
        path_str = str(checkout)
        version = _get_version(app, checkout)
        branch = _get_branch(checkout)
        commit = _get_commit(checkout)
        dirty = _is_dirty(checkout)
    else:
        installed = False
        path_str = None
        version = None
        branch = None
        commit = None
        dirty = None
    return AppStatus(
        id=app.id,
        name=app.name,
        tagline=app.tagline,
        stage=app.stage,
        repo=app.repo,
        web_url=app.web_url,
        installed=installed,
        path=path_str,
        version=version,
        branch=branch,
        commit=commit,
        dirty=dirty,
        actions=[a.name for a in app.actions],
        app_path=str(found) if (found := find_installed(app)) else None,
        start_menu=_has_shortcut(app),
        launch_version=_desktop_version(app, found),
    )


def _desktop_version(app: AppSpec, found: Optional[Path]) -> Optional[str]:
    """A desktop build always wins at Launch (runner._installed_argv), so its version is the one the
    user sees, even when a checkout of another version sits in the workspace."""
    if found is None or launcher_kind(app, found) != "desktop":
        return None
    from .outside import installed_version   # late: outside imports this module
    return installed_version(app, "desktop", found.parent)


def _has_shortcut(app: AppSpec) -> Optional[bool]:
    from .shortcuts import has_shortcut   # late: shortcuts imports this module
    return has_shortcut(app)


def scan(root: Optional[Path] = None) -> List[AppStatus]:
    """Scan for all apps in REGISTRY order."""
    if root is None:
        root = hub_root()
    root = Path(root)
    return [_status_for(app, root) for app in REGISTRY]


def get_status(app_id: str, root: Optional[Path] = None) -> AppStatus:
    """Get status for a single app by id."""
    app = get_app(app_id)
    if app is None:
        raise KeyError(app_id)
    if root is None:
        root = hub_root()
    root = Path(root)
    return _status_for(app, root)


# Cache for github_metadata
_github_cache: Dict[str, Dict[str, Any]] = {}
_github_cache_time: Dict[str, float] = {}


_state_dir = default_state_dir


def github_metadata(app: AppSpec, timeout: float = 5.0, cache_ttl: float = 600) -> dict:
    """Fetch GitHub metadata for an app's repo."""
    cache_key = app.repo
    now = time.time()
    
    # Check cache
    if cache_key in _github_cache and (now - _github_cache_time.get(cache_key, 0)) < cache_ttl:
        return _github_cache[cache_key]
    
    # Ensure state dir exists for persistent cache
    state = _state_dir()
    state.mkdir(parents=True, exist_ok=True)
    cache_file = state / f"github_{app.repo.replace('/', '_')}.json"
    
    # Try file cache
    if cache_file.is_file():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = json.load(f)
                if (now - cached.get("_cached_at", 0)) < cache_ttl:
                    result = {k: v for k, v in cached.items() if k != "_cached_at"}
                    _github_cache[cache_key] = result
                    _github_cache_time[cache_key] = now
                    return result
        except (json.JSONDecodeError, OSError):
            pass
    
    result = {"error": ""}
    try:
        # Fetch repo info
        req = urllib.request.Request(
            f"https://api.github.com/repos/{app.repo}",
            headers={"Accept": "application/vnd.github.v3+json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                data = json.load(resp)
                result["stars"] = data.get("stargazers_count")
                result["pushed_at"] = data.get("pushed_at")
                result["description"] = data.get("description")
            else:
                result["error"] = f"HTTP {resp.status}"
    except Exception as e:
        result["error"] = str(e)

    if not result["error"]:   # offline or rate-limited: do not spend a second request
        try:
            req = urllib.request.Request(
                f"https://api.github.com/repos/{app.repo}/releases/latest",
                headers={"Accept": "application/vnd.github.v3+json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    result["latest_release"] = json.load(resp).get("tag_name")
                else:
                    result["error"] = f"release HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            if e.code != 404:   # 404 = no release published, not an error
                result["error"] = str(e)
        except Exception as e:
            result["error"] = str(e)

    for key in ("stars", "latest_release", "pushed_at", "description"):
        if key not in result:
            result[key] = None
    if result["error"]:
        return result   # never cache a failure: the next call retries once the network is back

    # Cache in memory and file
    _github_cache[cache_key] = result
    _github_cache_time[cache_key] = now
    try:
        cache_data = {**result, "_cached_at": now}
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(cache_data, f)
    except OSError:
        pass
    
    return result


def _hub_repo(root=None) -> Optional[Path]:
    """This PlumbCenter checkout, or None when the hub is pip/exe-installed (then site-packages
    may sit inside some unrelated repo, whose git state must not be reported as the hub's).
    ``root`` is the workspace the GUI passes."""
    here = Path(__file__).resolve().parent.parent
    if (here / ".git").exists():
        return here
    if root is not None:
        candidate = Path(root)
        if (candidate / ".git").exists() and (candidate / "plumbcenter" / "__init__.py").is_file():
            return candidate
        nested = candidate / "plumbcenter"
        if (nested / ".git").exists():
            return nested
    return None


def self_status(root=None) -> dict:
    """This hub checkout compared with the GitHub latest release. Never raises.

    ``root`` is accepted because callers pass the workspace root. The repository
    checked is this package's checkout, not an app under that workspace.
    """
    from . import __version__
    from .updater import checks_disabled, is_newer   # late: updater imports this module

    repo = _hub_repo(root)
    latest = None
    error = checks_disabled() or ""
    if not error:   # checks turned off: report why, make no request
        try:
            req = urllib.request.Request(
                f"https://api.github.com/repos/{GITHUB_OWNER}/plumbcenter/releases/latest",
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "plumbcenter",
                },
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.load(resp)
                tag = data.get("tag_name")
                latest = tag if isinstance(tag, str) and tag else None
        except urllib.error.HTTPError as exc:
            # No published release (or the repo is not visible) is not a transport failure.
            if exc.code != 404:
                error = f"HTTP {exc.code}"
        except Exception as exc:
            error = str(exc) or exc.__class__.__name__

    current = __version__
    update_available = bool(latest and not error and is_newer(latest, current))

    return {
        "current_version": current,
        "version": current,
        "latest_release": latest,
        "update_available": update_available,
        "error": error,
        "branch": _get_branch(repo) if repo else None,
        "commit": _get_commit(repo) if repo else None,
        "dirty": _is_dirty(repo) if repo else None,
        "path": str(repo) if repo else None,
    }

