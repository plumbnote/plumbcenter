"""GitHub Releases (and PyPI) version check and verified download for the hub and sibling apps.

Network use is limited to the public GitHub API (read-only, no token), PyPI's JSON API, and
release-asset downloads from GitHub's own hosts. A download is never run as downloaded: an app
update unpacks it in place of the old build (selfupdate.py), only after the checksum matched.
A download needs a sha256 published with the release (GitHub's digest or a
.sha256 file) and must match it. That proves integrity in transit, not who built the file:
whoever can publish a release can publish its hash. The exe is not code-signed.
"""

from __future__ import annotations

import hashlib
import os
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from . import __version__, installer
from .discovery import AppStatus, find_checkout, hub_root, scan
from .registry import GITHUB_OWNER, REGISTRY, get_app

__all__ = [
    "UpdaterError", "ReleaseAsset", "ReleaseInfo", "UpdateStatus", "HUB_ID",
    "parse_version", "is_newer", "fetch_latest_release", "check_updates",
    "pick_asset", "download_asset", "apply_update",
    "cache_path", "status_to_dict", "save_cache", "load_cache", "cached_rows",
    "NO_UPDATE_CHECK_ENV", "checks_disabled", "fetch_pypi_version", "newest",
]

HUB_ID = "plumbcenter"
API_HOST = "api.github.com"
PYPI_HOST = "pypi.org"
DOWNLOAD_HOSTS = frozenset({
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})
MAX_DOWNLOAD_BYTES = 400 * 1024 * 1024
_UA = "plumbcenter-updater"


class UpdaterError(Exception):
    pass


NO_UPDATE_CHECK_ENV = "PLUMBNOTE_NO_UPDATE_CHECK"


def checks_disabled() -> Optional[str]:
    """Why release checks are off (the env var, or `"update_check": false` in settings.json), else None."""
    if os.environ.get(NO_UPDATE_CHECK_ENV, "").strip() not in ("", "0"):
        return f"update checks are turned off by {NO_UPDATE_CHECK_ENV}"
    from .shared_settings import read_settings, settings_path   # late: shared_settings imports providers
    if read_settings().get("update_check") is False:
        return f'update checks are turned off in {settings_path()} ("update_check": false)'
    return None


def hub_download_supported() -> bool:
    """PlumbCenter's release asset is the Windows build; other systems update with git or pip."""
    return os.name == "nt"


@dataclass(frozen=True)
class ReleaseAsset:
    name: str
    url: str
    size: int = 0
    sha256: Optional[str] = None     # lowercase hex, from GitHub's `digest` field when present


@dataclass(frozen=True)
class ReleaseInfo:
    repo: str
    tag: str
    version: str
    url: str
    published_at: Optional[str] = None
    prerelease: bool = False
    assets: Tuple[ReleaseAsset, ...] = ()


@dataclass
class UpdateStatus:
    app_id: str
    name: str
    installed: bool
    current: Optional[str]
    latest: Optional[str] = None
    release_url: Optional[str] = None
    update_available: bool = False
    state: str = "unknown"          # "up-to-date" | "update" | "ahead" | "no-release" | "unknown" | "error"
    message: str = ""
    release: Optional[ReleaseInfo] = field(default=None, repr=False)
    source: str = ""                # how it is installed: "checkout", or outside: "desktop" | "uv" | "pipx" | "venv"


_SHA = re.compile(r"(?=.*[a-f])[0-9a-f]{7,40}")   # `git describe --always` with no tag in reach
_VER = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")
_PAST_TAG = re.compile(r"-(\d+)-g[0-9a-f]+$")   # `git describe`: <tag>-<commits since>-g<sha>


def parse_version(text: Optional[str]) -> Optional[Tuple[int, int, int]]:
    """'v1.2.3', '1.2', '1.2.3-rc1' -> (1, 2, 3). None when there is no number."""
    if not text or _SHA.fullmatch(str(text).strip()):
        return None
    m = _VER.search(str(text).strip().lstrip("vV"))
    if not m:
        return None
    return tuple(int(g) if g else 0 for g in m.groups())  # type: ignore[return-value]


def is_newer(latest: Optional[str], current: Optional[str]) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def newest(*versions: Optional[str]) -> Optional[str]:
    """The highest of the given versions (e.g. the GitHub release and PyPI), ignoring unparseable ones."""
    known = [v for v in versions if parse_version(v) is not None]
    return max(known, key=parse_version) if known else None


def _https_host_ok(url: str, hosts) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "").lower() in hosts and not parts.username


class _HostRestrictedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts) -> None:
        super().__init__()
        self._hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _https_host_ok(newurl, self._hosts):
            raise UpdaterError(f"refusing redirect to {urlsplit(newurl).hostname or 'unknown host'}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, hosts, accept: str, timeout: float):
    if not _https_host_ok(url, hosts):
        raise UpdaterError("url is not an allowed https GitHub host")
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": _UA})
    if urlsplit(url).hostname == API_HOST:
        token = _github_token()
        if token:   # unredirected: never sent on to another host
            req.add_unredirected_header("Authorization", f"Bearer {token}")
        etag = _ETAGS.get(url)
        if etag:
            req.add_unredirected_header("If-None-Match", etag)
    return urllib.request.build_opener(_HostRestrictedRedirect(hosts)).open(req, timeout=timeout)


def _parse_release(repo: str, data: Dict[str, Any]) -> ReleaseInfo:
    tag = str(data.get("tag_name") or "")
    assets: List[ReleaseAsset] = []
    for a in data.get("assets") or []:
        digest = str(a.get("digest") or "")
        sha = digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else None
        url = str(a.get("browser_download_url") or "")
        if a.get("name") and url:
            assets.append(ReleaseAsset(str(a["name"]), url, int(a.get("size") or 0), sha))
    return ReleaseInfo(
        repo=repo, tag=tag, version=tag.lstrip("vV"), url=str(data.get("html_url") or ""),
        published_at=data.get("published_at"), prerelease=bool(data.get("prerelease")),
        assets=tuple(assets),
    )


# Unauthenticated GitHub API calls are limited to 60 an hour, and one Check for updates makes about ten.
RELEASE_CACHE_TTL = 600            # seconds: reuse a release answer this fresh without asking GitHub
_ETAGS: Dict[str, str] = {}        # url -> ETag of the cached answer; a 304 does not count against the limit
_NO_TOKEN = object()
# Two different failures, never mixed up: no connection at all, and a reachable GitHub that refuses.
UNREACHABLE_MESSAGE = "Can't reach GitHub. Check your internet connection and try again."
LIMIT_MESSAGE = ("GitHub is reachable, but its limit of 60 update checks an hour without a GitHub sign-in "
                 "is used up. Try again {after}.")
_TOKEN: Any = _NO_TOKEN


def _github_token() -> Optional[str]:
    """GITHUB_TOKEN / GH_TOKEN, else `gh auth token`: 5000 calls an hour instead of 60. Kept in memory
    for this process only; never written anywhere or logged."""
    global _TOKEN
    if _TOKEN is _NO_TOKEN:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            import shutil
            import subprocess
            from .proc import NO_WINDOW
            gh = shutil.which("gh")
            if gh:
                try:
                    out = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=5,
                                         stdin=subprocess.DEVNULL, **NO_WINDOW)
                    token = out.stdout.strip() if out.returncode == 0 else None
                except (OSError, subprocess.SubprocessError):
                    token = None
        _TOKEN = token or None
    return _TOKEN


def _rate_limit_message(exc: urllib.error.HTTPError) -> Optional[str]:
    """The user-facing text when a 403/429 is GitHub's rate limit, else None (a real refusal)."""
    headers = exc.headers or {}
    if exc.code != 429 and headers.get("X-RateLimit-Remaining") != "0":
        return None
    try:
        when = datetime.fromtimestamp(int(headers.get("X-RateLimit-Reset") or ""))
        after = f"after {when:%H:%M}"
    except (TypeError, ValueError, OSError, OverflowError):
        after = "in an hour"
    return LIMIT_MESSAGE.format(after=after)


def _http_error_message(code: int) -> str:
    return f"GitHub returned an error (HTTP {code}); try again later."


def _release_cache_path() -> Path:
    from .runner import state_dir
    return state_dir() / "github-releases.json"


def _load_release_cache() -> Dict[str, Any]:
    try:
        data = json.loads(_release_cache_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_release_cache(cache: Dict[str, Any]) -> None:
    path = _release_cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass   # a cache that cannot be written only costs another request


def fetch_latest_release(repo: str, timeout: float = 10.0) -> Optional[ReleaseInfo]:
    """Latest published (non-draft, non-prerelease) release, or None when the repo has none.

    Answers are cached in the state folder: reused for RELEASE_CACHE_TTL seconds, then revalidated
    with If-None-Match, so an unchanged release costs nothing against GitHub's hourly limit."""
    import time
    url = f"https://{API_HOST}/repos/{repo}/releases/latest"
    cache = _load_release_cache()
    hit = cache.get(url) if isinstance(cache.get(url), dict) else None
    if hit and time.time() - float(hit.get("at") or 0) < RELEASE_CACHE_TTL:
        data = hit.get("data")
    else:
        if hit and hit.get("etag"):
            _ETAGS[url] = str(hit["etag"])
        try:
            with _open(url, {API_HOST}, "application/vnd.github+json", timeout) as resp:
                data = json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
                etag = (getattr(resp, "headers", None) or {}).get("ETag")
        except urllib.error.HTTPError as exc:
            if exc.code == 304 and hit:
                data, etag = hit.get("data"), hit.get("etag")
            elif exc.code == 404:
                data, etag = None, None
            elif exc.code in (403, 429):
                raise UpdaterError(_rate_limit_message(exc) or _http_error_message(exc.code)) from exc
            else:
                raise UpdaterError(_http_error_message(exc.code)) from exc
        except ValueError as exc:   # it answered, but not with JSON
            raise UpdaterError("GitHub returned an answer PlumbCenter could not read; try again later.") from exc
        except (urllib.error.URLError, OSError) as exc:   # no network, DNS, timeout, connection refused
            raise UpdaterError(UNREACHABLE_MESSAGE) from exc
        finally:
            _ETAGS.pop(url, None)
        cache[url] = {"at": time.time(), "etag": etag, "data": data if isinstance(data, dict) else None}
        _save_release_cache(cache)
    if not isinstance(data, dict) or not data.get("tag_name"):
        return None
    return _parse_release(repo, data)


def fetch_pypi_version(project: str, timeout: float = 10.0) -> Optional[str]:
    """Latest version of ``project`` on PyPI, or None when it is not there or PyPI is unreachable."""
    try:
        with _open(f"https://{PYPI_HOST}/pypi/{project}/json", {PYPI_HOST}, "application/json", timeout) as resp:
            data = json.loads(resp.read(5_000_000).decode("utf-8", "replace"))
        version = (data.get("info") or {}).get("version")
        return str(version) if version else None
    except (UpdaterError, urllib.error.URLError, OSError, ValueError, AttributeError):
        return None


Fetcher = Callable[[str], Optional[ReleaseInfo]]


def check_updates(root=None, fetcher: Optional[Fetcher] = None,
                  statuses: Optional[List[AppStatus]] = None,
                  pypi_fetcher: Optional[Callable[[str], Optional[str]]] = None) -> List[UpdateStatus]:
    """One entry for the hub itself and one per registry app. Never raises per app; raises
    UpdaterError when checks are turned off (see checks_disabled)."""
    off = checks_disabled()
    if off:
        raise UpdaterError(f"{off}; `plumbcenter updates --enable` turns them back on")
    fetch = fetcher or fetch_latest_release
    if statuses is None:
        statuses = scan(root)
    by_id = {s.id: s for s in statuses}
    targets: List[Tuple[str, str, str, bool, Optional[str], str]] = [
        (HUB_ID, "PlumbCenter", f"{GITHUB_OWNER}/{HUB_ID}", True, __version__, "")
    ]
    from . import outside   # late: outside imports this module
    for spec in REGISTRY:
        st = by_id.get(spec.id)
        if st and not st.installed and st.app_path:   # desktop build, uv/pipx tool or venv
            found = outside.describe(spec)
            if found:
                targets.append((spec.id, spec.name, spec.repo, True, found[2], found[0]))
                continue
        # With a desktop build next to the checkout, Launch runs the build: compare its version.
        current = (st.launch_version or st.version) if st else None
        source = ("desktop" if st.launch_version else "checkout") if st and st.installed else ""
        targets.append((spec.id, spec.name, spec.repo, bool(st and st.installed), current, source))

    out: List[UpdateStatus] = []
    for app_id, name, repo, installed, current, source in targets:
        us = UpdateStatus(app_id, name, installed, current, source=source)
        try:
            rel = fetch(repo)
            if source in outside.PIP_METHODS:   # installed from PyPI: a PyPI-only release counts too
                pypi = (pypi_fetcher or fetch_pypi_version)(app_id)
                if pypi and (rel is None or is_newer(pypi, rel.version)):
                    rel = ReleaseInfo(repo, f"v{pypi}", pypi, f"https://pypi.org/project/{app_id}/{pypi}/")
        except UpdaterError as exc:
            us.state, us.message = "error", str(exc)
            out.append(us)
            continue
        except Exception as exc:  # noqa: BLE001 - a bad fetcher must not abort the sweep
            us.state, us.message = "error", f"check failed: {exc}"
            out.append(us)
            continue
        if rel is None:
            us.state, us.message = "no-release", "No GitHub release published yet"
        else:
            us.latest, us.release_url, us.release = rel.version, rel.url, rel
            if not installed:
                us.state, us.message = "unknown", f"Latest release {rel.tag}; not installed"
            elif parse_version(current) is None:
                us.state = "unknown"
                us.message = f"Latest release {rel.tag}; installed version unknown"
            elif is_newer(rel.version, current):
                us.state, us.update_available = "update", True
                us.message = f"{rel.tag} available (installed {current})"
            elif _PAST_TAG.search(current or ""):
                # A checkout past the tag is the default branch, not the release: never "up to date".
                n = _PAST_TAG.search(current).group(1)
                us.state = "ahead"
                us.message = f"{n} commits past {rel.tag}: installed from the default branch, not a release"
            else:
                us.state, us.message = "up-to-date", f"Up to date ({current})"
        out.append(us)
    _flag_stale_outside_installs(out, by_id)
    return out


def _flag_stale_outside_installs(out: List[UpdateStatus], by_id: Dict[str, AppStatus]) -> None:
    """A checkout can be current while the app's own installer left an older venv behind, which is
    what its Start Menu entry opens. Say so, and offer Update (it upgrades that venv too)."""
    from . import outside
    for us in out:
        st = by_id.get(us.app_id)
        if not (st and st.installed and st.app_path and not st.launch_version and us.latest):
            continue
        found = outside.describe(get_app(us.app_id))
        if not found or found[0] == "desktop" or not found[2] or not is_newer(us.latest, found[2]):
            continue
        us.update_available, us.state = True, "update"
        us.message = (f"{us.message}. The {us.name} your Start Menu opens ({found[0]} install in {found[1]}) "
                      f"is {found[2]}; Update upgrades it to {us.latest}")


def pick_asset(release: ReleaseInfo, prefer: Tuple[str, ...] = ("win64", ".zip")) -> Optional[ReleaseAsset]:
    """Best downloadable asset: prefer names containing `prefer` tokens, never checksum files."""
    candidates = [a for a in release.assets if not a.name.lower().endswith((".sha256", ".sha256sum", ".txt", ".sig"))]
    for token in prefer:
        for a in candidates:
            if token in a.name.lower():
                return a
    return candidates[0] if candidates else None


def _checksum_from_sidecar(release: ReleaseInfo, asset: ReleaseAsset, timeout: float) -> Optional[str]:
    """From ``<asset>.sha256``, or from a ``SHA256SUMS(.txt)`` list (``<hash>  [*]<name>`` lines)."""
    for a in release.assets:
        lower = a.name.lower()
        single = lower in (asset.name.lower() + ".sha256", asset.name.lower() + ".sha256sum")
        if not single and lower not in ("sha256sums", "sha256sums.txt"):
            continue
        try:
            with _open(a.url, DOWNLOAD_HOSTS, "application/octet-stream", timeout) as resp:
                text = resp.read(65536).decode("utf-8", "replace")
        except (UpdaterError, urllib.error.URLError, OSError):
            return None
        if single:
            m = re.search(r"\b([0-9a-fA-F]{64})\b", text)
            return m.group(1).lower() if m else None
        for line in text.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]) and \
                    parts[1].lstrip("*").strip() == asset.name:
                return parts[0].lower()
    return None


def download_asset(release: ReleaseInfo, asset: ReleaseAsset, dest_dir, timeout: float = 30.0,
                   progress: Optional[Callable[[int, int], None]] = None) -> Dict[str, Any]:
    """Download `asset` into `dest_dir` and check it against the sha256 the release publishes.

    Returns {"path", "sha256", "verified"}. Raises UpdaterError when the release publishes no
    checksum (nothing is downloaded) or on a mismatch (file removed). The file is never
    executed or extracted; on Windows it gets the internet zone mark (Mark-of-the-Web).
    """
    name = Path(asset.name).name          # strip any path components from the remote name
    if not name or name in (".", ".."):
        raise UpdaterError("asset has no usable file name")
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / name
    part = dest_dir / (name + ".part")
    expected = asset.sha256 or _checksum_from_sidecar(release, asset, timeout)
    if not expected:
        raise UpdaterError(f"release {release.tag} publishes no sha256 for {name}; not downloaded")

    h = hashlib.sha256()
    total = 0
    try:
        with _open(asset.url, DOWNLOAD_HOSTS, "application/octet-stream", timeout) as resp, open(part, "wb") as fh:
            size = int(resp.headers.get("Content-Length") or asset.size or 0)
            if size > MAX_DOWNLOAD_BYTES:
                raise UpdaterError("asset is larger than the allowed download size")
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise UpdaterError("download exceeded the allowed size")
                h.update(chunk)
                fh.write(chunk)
                if progress:
                    progress(total, size)
    except (urllib.error.URLError, OSError) as exc:
        part.unlink(missing_ok=True)
        raise UpdaterError(f"download failed: {exc}") from exc
    except UpdaterError:
        part.unlink(missing_ok=True)
        raise

    digest = h.hexdigest()
    if expected and digest != expected:
        part.unlink(missing_ok=True)
        raise UpdaterError("checksum mismatch; the download was discarded")
    part.replace(final)
    if os.name == "nt":   # Mark-of-the-Web: SmartScreen and Office treat the file as downloaded
        try:
            with open(str(final) + ":Zone.Identifier", "w", encoding="ascii") as fh:
                fh.write("[ZoneTransfer]\nZoneId=3\n")
        except OSError:
            pass
    return {"path": str(final), "sha256": digest, "verified": True}


def cache_path(path=None) -> Path:
    """Where update-check metadata is cached: ``<PLUMBCENTER_STATE>/update-cache.json``."""
    if path is not None:
        return Path(path)
    from .runner import state_dir

    return state_dir() / "update-cache.json"


def _release_metadata(status: UpdateStatus) -> Dict[str, Any]:
    rel = status.release
    if rel is None:
        return {"published_at": None, "asset_name": None, "asset_size": None}
    asset = pick_asset(rel)
    return {
        "published_at": rel.published_at,
        "asset_name": asset.name if asset else None,
        "asset_size": asset.size if asset else None,
    }


def status_to_dict(status: UpdateStatus) -> Dict[str, Any]:
    """Public, redacted update metadata. The ReleaseInfo object and any notes are not stored."""
    row = {
        "app_id": status.app_id,
        "name": status.name,
        "installed": bool(status.installed),
        "current": status.current,
        "latest": status.latest,
        "release_url": status.release_url,
        "update_available": bool(status.update_available),
        "state": status.state,
        "message": status.message,
    }
    row.update(_release_metadata(status))
    return row


def save_cache(statuses: List[UpdateStatus], path=None, generated_at: Optional[str] = None) -> bool:
    """Atomically save the last check for offline display. Never raises; returns False on failure."""
    target = cache_path(path)
    payload = {
        "version": 1,
        "generated_at": generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "statuses": [status_to_dict(s) for s in statuses],
    }
    tmp = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(target)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


def load_cache(path=None) -> Dict[str, Any]:
    """The saved check, or {} when missing/corrupt."""
    try:
        data = json.loads(cache_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("statuses"), list):
        return {}
    rows = [r for r in data["statuses"] if isinstance(r, dict) and r.get("app_id")]
    return {"version": data.get("version", 1), "generated_at": data.get("generated_at"), "statuses": rows}


def cached_rows(statuses: List[AppStatus]) -> Dict[str, Dict[str, Any]]:
    """Cached rows by app id, without those for a version the checkout no longer has (updated since)."""
    versions = {s.id: s.launch_version or s.version for s in statuses}
    return {r["app_id"]: r for r in load_cache().get("statuses", [])
            if r.get("current") == versions.get(r["app_id"])}


def apply_update(app_id: str, root=None, downloads_dir=None, fetcher: Optional[Fetcher] = None,
                 progress: Optional[Callable[[int, int], None]] = None) -> Dict[str, Any]:
    """One-click update.

    - PlumbCenter itself (Windows only, the release asset is the Windows build): download the
      latest release asset (sha256-checked) and return its path. The user runs it; the hub
      never replaces its own running files.
    - A sibling app: clone it when missing, otherwise fast-forward (refuses dirty trees). When
      the app has a GitHub release, both go to that release's tag, so "Update to vX" installs
      vX and not whatever is on main; with no release they use the default branch.
    """
    app_id = app_id.strip().lower()
    fetch = fetcher or fetch_latest_release
    if app_id == HUB_ID:
        from .runner import state_dir
        from . import selfupdate
        if selfupdate.hub_install_dir() is not None:   # the installed PlumbCenter.exe: swap and restart
            return selfupdate.start_hub_update(fetcher=fetch, progress=progress)
        if not hub_download_supported():
            raise UpdaterError("PlumbCenter release downloads are Windows builds; "
                               "on this system update with git pull or pip")
        rel = fetch(f"{GITHUB_OWNER}/{HUB_ID}")
        if rel is None:
            raise UpdaterError("PlumbCenter has no published release yet")
        asset = pick_asset(rel)
        if asset is None:
            raise UpdaterError(f"release {rel.tag} has no downloadable asset")
        res = download_asset(rel, asset, downloads_dir or (state_dir() / "downloads"), progress=progress)
        return {"ok": True, "app": app_id, "action": "downloaded", "tag": rel.tag, **res}
    status = {s.id: s for s in scan(root)}.get(app_id)
    if status is None:
        raise UpdaterError(f"unknown app: {app_id}")
    if not status.installed and status.app_path:   # installed outside the workspace: update it in place
        from . import outside
        return outside.update(app_id, fetcher=fetch)
    notice = None
    try:
        rel = fetch(get_app(app_id).repo)
        tag = rel.tag if rel else None
    except UpdaterError as exc:
        # GitHub rate-limited or unreachable: git may still work, so don't block the install.
        tag = _cached_release_tag(app_id)
        target = f"the last known release {tag}" if tag else "the default branch"
        notice = f"Could not check for a release ({exc}); using {target}."
    res = (installer.install if not status.installed else installer.update)(app_id, root=root, tag=tag)
    problems: List[str] = []
    if status.installed and res.get("action") == "updated":
        problems += _reinstall_dependencies(app_id, root)
    if status.app_path:   # a desktop build (Launch runs it) or a venv from the app's installer (Start Menu)
        desktop = _update_desktop_build(app_id, fetch)
        if isinstance(desktop, dict):
            res = {**res, "action": "updated", "desktop": desktop.get("ref")}
        else:
            problems += desktop
    if problems:
        res = {**res, "problems": problems}
        notice = " ".join(filter(None, [notice, *problems]))
    return {**res, "notice": notice} if notice else res


def _reinstall_dependencies(app_id: str, root=None) -> List[str]:
    """A release may add dependencies (1.3.0 added plumbnote-common): an app that was set up gets them
    again now, or Launch fails with ModuleNotFoundError. Returns problems, never raises."""
    from . import runner
    checkout = find_checkout(get_app(app_id), Path(root) if root is not None else hub_root())
    if checkout is None or not ((checkout / ".venv").is_dir() or (checkout / "node_modules").is_dir()):
        return []   # never set up: it runs with PlumbCenter's Python, nothing to refresh
    try:
        runner.setup_venv(app_id, root=root)
    except Exception as exc:  # noqa: BLE001 - the update itself succeeded; say what to do next
        first = str(exc).strip().splitlines()[-1:] or ["unknown error"]
        return [f"Its dependencies could not be reinstalled ({first[0]}); click Set up."]
    return []


def _update_desktop_build(app_id: str, fetch: Fetcher):
    """Update the copy installed outside the workspace next to the checkout: a desktop build, or the
    venv of the app's own installer that its Start Menu entry opens (PlumbGate stayed at 1.2.0).
    The outside.update result when it was updated, else a list of problems (empty when it already
    was the newest release, or is not an install PlumbCenter knows how to update)."""
    from . import outside
    try:
        return outside.update(app_id, fetcher=fetch)
    except UpdaterError as exc:
        if "is up to date" in str(exc) or "could not tell how it was installed" in str(exc):
            return []
        return [f"The copy installed outside PlumbCenter was not updated: {exc}."]


def _cached_release_tag(app_id: str) -> Optional[str]:
    """Tag of the last release seen for app_id in the update cache (from its release URL)."""
    for row in load_cache().get("statuses", []):
        url = row.get("release_url") or ""
        if row.get("app_id") == app_id and "/releases/tag/" in url:
            return url.rsplit("/releases/tag/", 1)[1] or None
    return None
