"""Per-user Start Menu shortcuts for the Plumbnote apps (Windows), so Windows search finds them.

A shortcut opens the app's own launcher, never PlumbCenter: a desktop build's exe, the
``<id>-gui`` script, or for a terminal app (``AppSpec.tui``) a console running ``<id>-tui``.
For a workspace checkout it runs the checkout's ``.venv`` (made by "Set up"). No admin rights:
everything lives under ``%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs``.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import discovery
from .proc import NO_WINDOW
from .registry import AppSpec

__all__ = ["ShortcutError", "Shortcut", "programs_dir", "link_path", "has_shortcut", "plan",
           "add", "remove_if_inside", "supported"]


class ShortcutError(Exception):
    pass


@dataclass(frozen=True)
class Shortcut:
    link: Path
    target: str
    arguments: str = ""
    workdir: str = ""
    icon: str = ""
    description: str = ""


def supported() -> bool:
    return os.name == "nt"


def programs_dir() -> Optional[Path]:
    """The current user's Start Menu programs folder (from APPDATA, so tests can move it)."""
    appdata = os.environ.get("APPDATA")
    return Path(appdata, "Microsoft", "Windows", "Start Menu", "Programs") if appdata else None


def link_path(app: AppSpec) -> Optional[Path]:
    folder = programs_dir()
    return folder / f"{app.name}.lnk" if folder else None


def has_shortcut(app: AppSpec) -> Optional[bool]:
    """True/False on Windows, None where Start Menu shortcuts do not apply."""
    if not supported():
        return None
    link = link_path(app)
    return bool(link and link.is_file())


# Where each app keeps its .ico: in the installed package (assets/), or in its repository.
def _icon_candidates(app: AppSpec):
    return (f"{app.id}/assets/{app.id}.ico", f"src/{app.id}/assets/{app.id}.ico", f"assets/{app.id}.ico",
            f"packaging/{app.id}.ico", f"{app.id}/gui/resources/icon.ico")


def find_icon(app: AppSpec, base: Optional[Path]) -> str:
    """An .ico under a checkout or a venv's site-packages, else "" (the target's own icon)."""
    if base is None:
        return ""
    roots = [base, base / "Lib" / "site-packages"]
    for root in roots:
        for rel in _icon_candidates(app):
            if (root / rel).is_file():
                return str(root / rel)
    return ""


def _checkout_tui(checkout: Path, app: AppSpec) -> bool:
    return any((checkout / d / app.id / "tui.py").is_file() for d in (".", "src"))


def plan(app: AppSpec, checkout: Optional[Path] = None) -> Optional[Shortcut]:
    """What the app's shortcut should open, or None when nothing launchable is installed.

    An install outside the workspace wins when it is a desktop build or there is no
    checkout (the same rule as Launch). A checkout needs its .venv ("Set up").
    """
    link = link_path(app)
    if link is None:
        return None
    desc = f"{app.name} - {app.tagline}"
    found = discovery.find_installed(app)
    kind = discovery.launcher_kind(app, found) if found else None
    if found and (kind == "desktop" or checkout is None):
        from .outside import tool_env   # late: outside imports updater, which imports discovery
        env = tool_env(app, found)
        icon = str(found) if kind == "desktop" else find_icon(app, env[1] if env else None)
        if app.tui:
            tui = found.with_name(f"{app.id}-tui{found.suffix}")
            if tui.is_file():   # a console script: Windows opens a console for it
                return Shortcut(link, str(tui), "", str(Path.home()), icon, desc)
            return None   # a release from before the full-screen app: nothing to open
        if kind == "cli":
            return None   # a GUI app installed without its desktop window
        return Shortcut(link, str(found), "", str(Path.home()), icon, desc)
    if checkout is None:
        return None
    scripts = checkout / ".venv" / "Scripts"
    if app.tui:
        if not (scripts / "python.exe").is_file() or not _checkout_tui(checkout, app):
            return None
        return Shortcut(link, str(scripts / "python.exe"), f"-m {app.id} tui", str(checkout),
                        find_icon(app, checkout), desc)
    gui = app.action("app")
    if gui is None or not (scripts / "pythonw.exe").is_file():
        return None
    args = " ".join(tok for tok in gui.argv if tok != "{python}")   # e.g. "-m plumbdoctor.gui.app"
    return Shortcut(link, str(scripts / "pythonw.exe"), args, str(checkout), find_icon(app, checkout), desc)


# Values go in through the environment, so no path is ever parsed as PowerShell code.
_CREATE = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:PC_LINK); "
           "$s.TargetPath = $env:PC_TARGET; $s.Arguments = $env:PC_ARGS; "
           "$s.WorkingDirectory = $env:PC_WORKDIR; $s.Description = $env:PC_DESC; "
           "if ($env:PC_ICON) { $s.IconLocation = $env:PC_ICON + ',0' }; $s.Save()")


def _write(sc: Shortcut) -> None:
    sc.link.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PC_LINK": str(sc.link), "PC_TARGET": sc.target, "PC_ARGS": sc.arguments,
           "PC_WORKDIR": sc.workdir, "PC_ICON": sc.icon, "PC_DESC": sc.description}
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _CREATE],
                             capture_output=True, text=True, timeout=60, env=env, **NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ShortcutError(f"could not create the Start Menu shortcut: {exc}") from exc
    if res.returncode != 0 or not sc.link.is_file():
        raise ShortcutError(f"could not create the Start Menu shortcut: {(res.stderr or res.stdout).strip()}")


def add(app: AppSpec, checkout: Optional[Path] = None, writer=_write) -> Shortcut:
    """Create (or replace) the app's Start Menu shortcut. Raises ShortcutError when it cannot."""
    if not supported():
        raise ShortcutError("Start Menu shortcuts are a Windows feature")
    sc = plan(app, checkout)
    if sc is None:
        hint = " Set it up first." if checkout is not None else ""
        raise ShortcutError(f"{app.name} has nothing to open from the Start Menu yet.{hint}")
    writer(sc)
    return sc


def _mentions(link: Path, folder: Path) -> bool:
    """Whether the .lnk names a path inside ``folder`` (a .lnk keeps paths as ANSI and UTF-16)."""
    data = link.read_bytes()
    text = data.decode("latin-1") + data.decode("utf-16-le", "ignore") + data[1:].decode("utf-16-le", "ignore")
    return str(folder).rstrip("\\/").lower() + "\\" in text.lower()


def remove_if_inside(app: AppSpec, folder: Path) -> bool:
    """Delete the app's shortcut only when it opens something inside ``folder`` (the checkout
    being uninstalled), so a shortcut made by the app's own installer is never removed."""
    link = link_path(app)
    if link is None or not link.is_file() or not _mentions(link, Path(folder)):
        return False
    link.unlink()
    return True
