"""install.ps1: the Windows desktop installer, run against a local release folder.

APPDATA (Start Menu) and the uninstall registry key point at throwaway places, so the
machine's real Start Menu and Apps & features list are never touched.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PS1 = ROOT / "install.ps1"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")

pytestmark = pytest.mark.skipif(os.name != "nt" or POWERSHELL is None, reason="Windows PowerShell required")


def _release(folder: Path, version: str, sha: str | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"PlumbCenter-{version}-win64.zip"
    with zipfile.ZipFile(folder / name, "w") as zf:   # the build zips the PlumbCenter folder itself
        zf.writestr("PlumbCenter/PlumbCenter.exe", f"fake exe {version}")
        zf.writestr("PlumbCenter/_internal/x.txt", "x")
    digest = sha or hashlib.sha256((folder / name).read_bytes()).hexdigest()
    (folder / f"{name}.sha256").write_text(f"{digest}  {name}\n", encoding="ascii")


@pytest.fixture
def sandbox(tmp_path):
    key = f"HKCU:\\Software\\PlumbCenterInstallTest-{uuid.uuid4().hex}"
    env = {**os.environ, "APPDATA": str(tmp_path / "appdata"), "PLUMBCENTER_UNINSTALL_KEY": key,
           "PLUMBCENTER_RELEASE_BASE": str(tmp_path / "rel")}
    for k in ("PLUMBCENTER_UNINSTALL", "PLUMBCENTER_NO_SHORTCUT", "PLUMBCENTER_VERSION"):
        env.pop(k, None)
    yield tmp_path, env, key
    subprocess.run([POWERSHELL, "-NoProfile", "-Command", f"Remove-Item -Recurse -Force '{key}' -ErrorAction SilentlyContinue"])


def _run(env, *args):
    return subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1), *args],
                          capture_output=True, text=True, env=env, timeout=180)


def _reg(key: str, name: str) -> str:
    res = subprocess.run([POWERSHELL, "-NoProfile", "-Command", f"(Get-ItemProperty '{key}').{name}"],
                         capture_output=True, text=True)
    return res.stdout.strip()


def test_install_update_and_uninstall(sandbox):
    tmp, env, key = sandbox
    inst = tmp / "Programs" / "PlumbCenter"
    link = tmp / "appdata" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "PlumbCenter.lnk"
    _release(tmp / "rel", "9.0.0")
    res = _run(env, "-Version", "v9.0.0", "-InstallDir", str(inst))
    assert res.returncode == 0, res.stdout + res.stderr
    assert (inst / "PlumbCenter.exe").read_text() == "fake exe 9.0.0"
    assert link.is_file() and b"PlumbCenter.exe" in link.read_bytes()
    assert (inst / "uninstall.ps1").is_file()
    assert _reg(key, "DisplayVersion") == "9.0.0"
    assert str(inst) in _reg(key, "UninstallString")

    _release(tmp / "rel", "9.1.0")
    res = _run(env, "-Version", "9.1.0", "-InstallDir", str(inst))
    assert res.returncode == 0, res.stdout + res.stderr
    assert (inst / "PlumbCenter.exe").read_text() == "fake exe 9.1.0"
    assert _reg(key, "DisplayVersion") == "9.1.0"

    res = _run(env, "-Uninstall", "-InstallDir", str(inst))
    assert res.returncode == 0, res.stdout + res.stderr
    assert not inst.exists() and not link.exists()
    assert _reg(key, "DisplayName") == ""


def test_checksum_mismatch_installs_nothing(sandbox):
    tmp, env, key = sandbox
    inst = tmp / "Programs" / "PlumbCenter"
    _release(tmp / "rel", "9.0.0", sha="0" * 64)
    res = _run(env, "-Version", "9.0.0", "-InstallDir", str(inst))
    assert res.returncode != 0
    assert "Checksum mismatch" in res.stdout + res.stderr
    assert not inst.exists()
    assert not (tmp / "appdata").exists()


def test_refuses_to_replace_a_folder_it_did_not_create(sandbox):
    tmp, env, key = sandbox
    inst = tmp / "Documents"
    inst.mkdir()
    (inst / "thesis.docx").write_text("precious")
    _release(tmp / "rel", "9.0.0")
    res = _run(env, "-Version", "9.0.0", "-InstallDir", str(inst))
    assert res.returncode != 0
    assert (inst / "thesis.docx").read_text() == "precious"


def test_release_workflow_publishes_the_installer():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "dist/install.ps1" in wf
    assert '"$zip.sha256"' in wf
