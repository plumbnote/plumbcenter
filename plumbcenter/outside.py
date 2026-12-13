"""Apps installed outside the workspace: a desktop build, a uv or pipx tool, or a private venv.

Tells how an app was installed and which version it is, and updates it the same way:
``uv tool install --force`` / ``pipx install --force`` / ``pip install --upgrade`` for the
Python installs (PyPI when the release is there, else the GitHub release's source archive),
and a checksum-verified zip swap for a desktop build.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import discovery, updater
from .proc import NO_WINDOW
from .registry import AppSpec, get_app

PIP_METHODS = ("uv", "pipx", "venv")


def _tool_roots(app: AppSpec) -> List[Tuple[str, Path]]:
    """Where uv and pipx keep a tool's venv on Windows (their defaults, or UV_TOOL_DIR / PIPX_HOME)."""
    out: List[Tuple[str, Path]] = []
    uv_dir = os.environ.get("UV_TOOL_DIR") or (os.environ.get("APPDATA") and os.path.join(os.environ["APPDATA"], "uv", "tools"))
    if uv_dir:
        out.append(("uv", Path(uv_dir) / app.id))
    if os.environ.get("PIPX_HOME"):
        homes = [Path(os.environ["PIPX_HOME"])]
    else:
        homes = [Path.home() / "pipx", Path.home() / ".local" / "pipx"]
        if os.environ.get("LOCALAPPDATA"):
            homes.append(Path(os.environ["LOCALAPPDATA"]) / "pipx" / "pipx")
    out += [("pipx", h / "venvs" / app.id) for h in homes]
    return out


def tool_env(app: AppSpec, launcher: Path) -> Optional[Tuple[str, Path]]:
    """("desktop", install folder) or ("uv" | "pipx" | "venv", venv folder), else None."""
    launcher = Path(launcher)
    if discovery.launcher_kind(app, launcher) == "desktop":
        return ("desktop", launcher.parent)
    # <venv>\Scripts\<id>.exe, or <base>\bin\<id>.exe next to <base>\venv (the family installers).
    for root in (launcher.parent.parent, launcher.parent.parent / "venv"):
        if (root / "pyvenv.cfg").is_file():
            return ("venv", root)
    for method, root in _tool_roots(app):   # ~\.local\bin: a uv or pipx tool
        if (root / "pyvenv.cfg").is_file():
            return (method, root)
    return None


def _registry_version(name: str) -> Optional[str]:
    """DisplayVersion of the app's per-user Apps & features entry (desktop installers write it)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{name}") as key:
            value = winreg.QueryValueEx(key, "DisplayVersion")[0]
            return str(value) if value else None
    except (ImportError, OSError):
        return None


def _set_registry_version(name: str, version: str) -> None:
    """Keep Apps & features (and the next update check) in step after a desktop swap."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{name}",
                            0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)
    except (ImportError, OSError):
        pass


_DIST = re.compile(r"^(?P<name>[A-Za-z0-9_.]+)-(?P<version>[^-]+)\.dist-info$")


def exe_version(path: Path) -> Optional[str]:
    """FileVersion of a Windows exe ("1.3.2" from 1.3.2.0), or None. The build stamps it; the Apps &
    features entry can lag behind (it said 1.1.0 for a 1.3.2 PlumbStudio)."""
    try:
        import ctypes
        from ctypes import wintypes
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
            return None
        info = ctypes.c_void_p()
        length = wintypes.UINT()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(info), ctypes.byref(length)) or not info.value:
            return None
        ms, ls = ctypes.cast(info, ctypes.POINTER(wintypes.DWORD * 4)).contents[2:4]   # VS_FIXEDFILEINFO
    except (AttributeError, OSError, ValueError):
        return None
    parts = [ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF]
    if not any(parts):
        return None
    return ".".join(str(n) for n in (parts[:3] if parts[3] == 0 else parts))


def installed_version(app: AppSpec, method: str, root: Path) -> Optional[str]:
    if method == "desktop":
        return exe_version(Path(root) / f"{app.name}.exe") or _registry_version(app.name)
    for sp in [root / "Lib" / "site-packages", *root.glob("lib/python*/site-packages")]:
        for info in sp.glob("*.dist-info") if sp.is_dir() else ():
            m = _DIST.match(info.name)
            if m and m.group("name").lower().replace("_", "-") == app.id:
                return m.group("version")
    return None


def describe(app: AppSpec) -> Optional[Tuple[str, Path, Optional[str]]]:
    """(method, folder, version) of the outside install, or None."""
    found = discovery.find_installed(app)
    env = tool_env(app, found) if found else None
    if env is None:
        return None
    return env[0], env[1], installed_version(app, *env)


def pip_spec(app: AppSpec, version: str, on_pypi: bool, tag: Optional[str]) -> str:
    extras = f"[{app.extras}]" if app.extras else ("[tui]" if app.tui else "")
    if on_pypi:
        return f"{app.id}{extras}=={version}"
    return f"{app.id}{extras} @ https://github.com/{app.repo}/archive/refs/tags/{tag or 'v' + version}.tar.gz"


def upgrade_argv(app: AppSpec, method: str, root: Path, spec: str) -> List[str]:
    if method == "venv":
        return [str(root / "Scripts" / "python.exe"), "-m", "pip", "install", "--disable-pip-version-check",
                "--upgrade", spec]
    tool = shutil.which(method)
    if tool is None:
        raise updater.UpdaterError(f"{app.name} was installed with {method}, which is no longer on PATH")
    return [tool, "tool", "install", "--force", spec] if method == "uv" else [tool, "install", "--force", spec]


def _run(argv: List[str]) -> None:
    try:
        res = subprocess.run(argv, capture_output=True, text=True, timeout=900, **NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise updater.UpdaterError(f"{Path(argv[0]).name} failed: {exc}") from exc
    if res.returncode != 0:
        tail = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        raise updater.UpdaterError(f"{Path(argv[0]).name} exited with code {res.returncode}: {' '.join(tail)}")


def update(app_id: str, fetcher: Optional[Callable] = None, pypi_fetcher: Optional[Callable] = None,
           run: Callable[[List[str]], None] = _run) -> dict:
    """Update an app installed outside the workspace to its newest release, the way it was installed."""
    app = get_app(app_id)
    if app is None:
        raise updater.UpdaterError(f"unknown app: {app_id}")
    found = describe(app)
    if found is None:
        raise updater.UpdaterError(f"{app.name}: could not tell how it was installed; update it with its own installer")
    method, root, current = found
    from . import runner
    if runner.status(app.id):
        raise updater.UpdaterError(f"{app.name} is running; stop it first")
    rel = (fetcher or updater.fetch_latest_release)(app.repo)
    pypi = (pypi_fetcher or updater.fetch_pypi_version)(app.id) if method in PIP_METHODS else None
    target = updater.newest(rel.version if rel else None, pypi)
    if target is None:
        raise updater.UpdaterError(f"{app.name} has no published release")
    if current and not updater.is_newer(target, current):
        raise updater.UpdaterError(f"{app.name} {current} is up to date")
    if method == "desktop":
        if rel is None or rel.version != target:
            raise updater.UpdaterError(f"{app.name} {target} has no Windows build to download")
        asset = updater.pick_asset(rel, prefer=("windows-x64.zip", "win64.zip", ".zip"))
        if asset is None or not asset.name.lower().endswith(".zip"):
            raise updater.UpdaterError(f"release {rel.tag} has no Windows zip for {app.name}")
        from . import selfupdate
        new_dir = selfupdate.stage_release(rel, asset, root, f"{app.name}.exe")
        selfupdate.swap_in(new_dir, root)
        _set_registry_version(app.name, target)
    else:
        on_pypi = pypi is not None and target == pypi
        run(upgrade_argv(app, method, root, pip_spec(app, target, on_pypi, rel.tag if rel else None)))
    return {"ok": True, "app": app.id, "action": "updated", "ref": f"v{target}", "commit": f"{method} install",
            "path": str(root)}
