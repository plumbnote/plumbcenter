"""Replace a desktop build (PlumbCenter itself, or an app's packaged exe) with a newer release.

The release zip is downloaded and checked against its published SHA-256 (updater.download_asset);
a mismatch aborts before anything is unpacked. The new files are unpacked next to the install
folder, then swapped in by renaming, so a failure leaves the old install as it was.

PlumbCenter cannot rename its own folder while it runs: a small hidden PowerShell helper
(CREATE_NO_WINDOW) waits for it to exit, swaps the folders, and starts the new exe.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, Optional

from . import updater
from .proc import NO_WINDOW

HUB_EXE = "PlumbCenter.exe"
_UNINSTALL_KEY = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall"


def hub_install_dir() -> Optional[Path]:
    """The folder of the running packaged PlumbCenter.exe, or None (pip/uv install, source checkout)."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable)
    return exe.parent if exe.name.lower() == HUB_EXE.lower() else None


def stage_release(release: "updater.ReleaseInfo", asset: "updater.ReleaseAsset", install_dir: Path,
                  exe_name: str, download=None) -> Path:
    """Download + verify ``asset``, unpack it next to ``install_dir``; returns the folder that
    holds ``exe_name``. Raises UpdaterError (checksum mismatch, bad zip) with nothing staged."""
    download = download or updater.download_asset
    install_dir = Path(install_dir)
    with tempfile.TemporaryDirectory(prefix="plumbcenter-update-") as tmp:
        zip_path = Path(download(release, asset, tmp)["path"])   # raises on a checksum mismatch
        staging = install_dir.with_name(install_dir.name + ".new")
        if staging.exists():
            shutil.rmtree(staging)
        try:
            with zipfile.ZipFile(zip_path) as zf:
                zf.extractall(staging)   # drops absolute and ".." members
        except (zipfile.BadZipFile, OSError) as exc:
            shutil.rmtree(staging, ignore_errors=True)
            raise updater.UpdaterError(f"could not unpack {asset.name}: {exc}") from exc
    # The builds zip their folder (PlumbCenter/PlumbCenter.exe); a flat zip works too.
    found = next((p.parent for p in [staging / exe_name, *staging.glob(f"*/{exe_name}")] if p.is_file()), None)
    if found is None:
        shutil.rmtree(staging, ignore_errors=True)
        raise updater.UpdaterError(f"{asset.name} does not contain {exe_name}; nothing was changed")
    return found


def _staging_root(new_dir: Path, install_dir: Path) -> Path:
    return install_dir.with_name(install_dir.name + ".new")


def swap_in(new_dir: Path, install_dir: Path) -> None:
    """Rename ``install_dir`` aside and ``new_dir`` into its place; roll back on failure.
    Used for apps that are not running (a running exe keeps its folder locked: rename fails)."""
    install_dir = Path(install_dir)
    root = _staging_root(new_dir, install_dir)
    old = install_dir.with_name(install_dir.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    keep = install_dir / "uninstall.ps1"   # the installer's copy, kept for Apps & features
    if keep.is_file():
        shutil.copy2(keep, Path(new_dir) / "uninstall.ps1")
    try:
        os.rename(install_dir, old)
    except OSError as exc:
        shutil.rmtree(root, ignore_errors=True)
        raise updater.UpdaterError(f"{install_dir} is in use; close the app and update again ({exc})") from exc
    try:
        os.rename(new_dir, install_dir)
    except OSError as exc:
        os.rename(old, install_dir)
        shutil.rmtree(root, ignore_errors=True)
        raise updater.UpdaterError(f"could not move the new version into place ({exc}); nothing was changed") from exc
    shutil.rmtree(old, ignore_errors=True)
    shutil.rmtree(root, ignore_errors=True)


# Runs hidden after PlumbCenter exits. Arguments arrive as -File parameters, never as code.
HELPER_PS1 = r"""param([int]$WaitPid, [string]$NewDir, [string]$StagingRoot, [string]$InstallDir, [string]$Version, [string]$UninstallKey)
$ErrorActionPreference = 'Stop'
try { Wait-Process -Id $WaitPid -Timeout 120 -ErrorAction SilentlyContinue } catch { }
$exe = Join-Path $InstallDir 'PlumbCenter.exe'
if (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) { exit 1 }   # still running: change nothing
$old = "$InstallDir.old"
if (Test-Path $old) { Remove-Item -Recurse -Force $old }
$keep = Join-Path $InstallDir 'uninstall.ps1'
if (Test-Path $keep) { Copy-Item -Force $keep $NewDir }
$moved = $false
for ($i = 0; $i -lt 20 -and -not $moved; $i++) {   # files can stay locked for a moment after exit
    try { Rename-Item $InstallDir (Split-Path $old -Leaf); $moved = $true } catch { Start-Sleep -Milliseconds 500 }
}
if ($moved) {
    try {
        Move-Item -LiteralPath $NewDir -Destination $InstallDir   # same volume: a rename
        Remove-Item -Recurse -Force $old -ErrorAction SilentlyContinue
        if (Test-Path $UninstallKey) { Set-ItemProperty -Path $UninstallKey -Name DisplayVersion -Value $Version }
    } catch {
        Rename-Item $old (Split-Path $InstallDir -Leaf)
    }
}
Remove-Item -Recurse -Force $StagingRoot -ErrorAction SilentlyContinue
try { Start-Process -FilePath $exe } catch { }
"""

CREATE_NEW_PROCESS_GROUP = 0x00000200


def start_hub_update(fetcher=None, install_dir: Optional[Path] = None, pid: Optional[int] = None,
                     spawn: Callable = subprocess.Popen, download=None, state: Optional[Path] = None) -> dict:
    """Stage the latest PlumbCenter release and start the helper that swaps it in once this
    process exits. The caller must then quit. Raises UpdaterError when there is nothing to do."""
    install_dir = install_dir or hub_install_dir()
    if install_dir is None:
        raise updater.UpdaterError("This PlumbCenter was installed with pip, pipx or uv; update it with "
                                   "`uv tool upgrade plumbcenter` or `pipx upgrade plumbcenter`")
    fetch = fetcher or updater.fetch_latest_release
    rel = fetch(f"{updater.GITHUB_OWNER}/{updater.HUB_ID}")
    if rel is None:
        raise updater.UpdaterError("PlumbCenter has no published release yet")
    from . import __version__
    if not updater.is_newer(rel.version, __version__):
        raise updater.UpdaterError(f"PlumbCenter {__version__} is up to date (latest release {rel.tag})")
    asset = updater.pick_asset(rel, prefer=("win64.zip", ".zip"))
    if asset is None or not asset.name.lower().endswith(".zip"):
        raise updater.UpdaterError(f"release {rel.tag} has no Windows zip")
    new_dir = stage_release(rel, asset, Path(install_dir), HUB_EXE, download=download)
    if state is None:
        from .runner import state_dir
        state = state_dir()
    state.mkdir(parents=True, exist_ok=True)
    helper = state / "plumbcenter-update.ps1"
    helper.write_text(HELPER_PS1, encoding="utf-8")
    spawn(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(helper),
           "-WaitPid", str(pid or os.getpid()), "-NewDir", str(new_dir),
           "-StagingRoot", str(_staging_root(new_dir, Path(install_dir))), "-InstallDir", str(install_dir),
           "-Version", rel.version, "-UninstallKey", f"{_UNINSTALL_KEY}\\PlumbCenter"],
          close_fds=True,
          **({"creationflags": NO_WINDOW["creationflags"] | CREATE_NEW_PROCESS_GROUP} if NO_WINDOW else {}))
    return {"ok": True, "app": updater.HUB_ID, "action": "restarting", "tag": rel.tag, "path": str(install_dir)}
