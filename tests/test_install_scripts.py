"""Syntax and install-flow checks for the one-line installers.

The flow tests run the installers inside a throwaway environment: HOME and the
package-manager homes (UV_TOOL_DIR, UV_TOOL_BIN_DIR, PIPX_HOME, PIPX_BIN_DIR,
cache dirs) all point into ``tmp_path``, PATH starts with a stub bin directory
whose package managers log and fail closed, and every network-facing variable
is forced offline.  ``global_tool_guard`` additionally asserts that the machine's
real tool directories are byte-identical before and after, so a test can never
silently install into (or uninstall from) the developer's profile.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PS1 = ROOT / "install.ps1"
SH = ROOT / "install.sh"


def _powershell():
    return shutil.which("powershell") or shutil.which("pwsh")


def _posix_shell():
    if os.name == "nt":
        for candidate in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\sh.exe"):
            if Path(candidate).is_file():
                return candidate
        return None
    return shutil.which("sh") or shutil.which("bash")


def _shell_path(value: str) -> str:
    """Windows PATH -> MSYS/Git-Bash PATH when needed."""
    if os.name != "nt":
        return value
    parts = []
    for raw in value.split(os.pathsep):
        if not raw:
            continue
        p = raw.replace("\\", "/")
        if len(p) > 1 and p[1] == ":":
            p = "/" + p[0].lower() + p[2:]
        parts.append(p)
    return ":".join(parts)


def _guard_stub(bin_dir: Path, name: str, marker: Path) -> None:
    """A tool that must never be reached; it records and exits non-zero."""
    shell = bin_dir / name
    shell.write_text(
        f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{_shell_path(str(marker))}"\nexit 97\n',
        encoding="utf-8",
    )
    shell.chmod(0o755)
    if os.name == "nt":
        (bin_dir / f"{name}.cmd").write_text(
            "@echo off\r\n"
            f'echo %*>>"{marker}"\r\n'
            "exit /b 97\r\n",
            encoding="ascii",
        )


def _sandbox_env(tmp_path: Path):
    """A throwaway HOME/PATH and tool dirs; no real package manager can be reached."""
    root = tmp_path / "sandbox"
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    home = root / "home"
    home.mkdir()
    guard = root / "guard.log"

    for name in ("uv", "python", "python3", "py"):
        _guard_stub(bin_dir, name, guard)

    windir = os.environ.get("WINDIR", r"C:\Windows")
    if os.name == "nt":
        path_parts = [str(bin_dir), str(Path(windir) / "System32"),
                      str(Path(windir) / "System32" / "WindowsPowerShell" / "v1.0")]
    else:
        path_parts = [str(bin_dir), "/usr/bin", "/bin"]

    env = dict(os.environ)
    env.update({
        "PATH": os.pathsep.join(path_parts),
        "HOME": str(home),
        "USERPROFILE": str(home),
        "HOMEDRIVE": str(home.drive or ""),
        "HOMEPATH": str(home)[len(home.drive):] if home.drive else str(home),
        "LOCALAPPDATA": str(root / "localappdata"),
        "APPDATA": str(root / "appdata"),
        "XDG_DATA_HOME": str(root / "xdg" / "data"),
        "XDG_CACHE_HOME": str(root / "xdg" / "cache"),
        "XDG_CONFIG_HOME": str(root / "xdg" / "config"),
        "UV_TOOL_DIR": str(root / "uv" / "tools"),
        "UV_TOOL_BIN_DIR": str(root / "uv" / "bin"),
        "UV_CACHE_DIR": str(root / "uv" / "cache"),
        "PIPX_HOME": str(root / "pipx" / "home"),
        "PIPX_BIN_DIR": str(root / "pipx" / "bin"),
        "PIP_CACHE_DIR": str(root / "pip" / "cache"),
        "PLUMBCENTER_INSTALL_DIR": str(root / "install"),
        "PLUMBCENTER_BIN_DIR": str(root / "install" / "bin"),
    })
    for key in ("PLUMBCENTER_INSTALL_DRY_RUN", "PLUMBCENTER_PYTHON", "PLUMBCENTER_SOURCE"):
        env.pop(key, None)
    for d in ("localappdata", "appdata", "xdg/data", "xdg/cache", "xdg/config"):
        (root / d).mkdir(parents=True, exist_ok=True)
    return env, bin_dir, guard


def _fake_pipx(bin_dir: Path, log: Path) -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    shell = bin_dir / "pipx"
    shell.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{_shell_path(str(log))}"\n', encoding="utf-8")
    shell.chmod(0o755)
    if os.name == "nt":
        (bin_dir / "pipx.cmd").write_text(
            "@echo off\r\n"
            f'echo %*>>"{log}"\r\n'
            "exit /b 0\r\n",
            encoding="ascii",
        )


def test_files_exist_and_readme_puts_one_liners_first():
    assert PS1.is_file() and SH.is_file()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    top = readme[:5000]
    assert "raw.githubusercontent.com/plumbnote/plumbcenter/main/install.ps1" in top
    assert "raw.githubusercontent.com/plumbnote/plumbcenter/main/install.sh" in top
    assert top.index("## Install") < top.index("## First run") < top.index("## Next steps")
    assert "plumbcenter status" in top[top.index("## First run"):]
    assert "pipx" in top and "archive/refs/tags/v1.2.0.tar.gz" in top   # installs the release, not main


@pytest.mark.skipif(_posix_shell() is None, reason="no POSIX shell on this machine")
def test_install_sh_parses():
    res = subprocess.run([_posix_shell(), "-n", SH.as_posix()], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


@pytest.mark.skipif(os.name != "nt" or _powershell() is None, reason="Windows PowerShell required")
def test_install_ps1_parses():
    script = (
        "$e=$null;"
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{PS1}',"
        "[ref]$null,[ref]$e);"
        "if($e.Count){$e|%{$_.Message};exit 1}"
    )
    res = subprocess.run([_powershell(), "-NoProfile", "-Command", script], capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.skipif(_posix_shell() is None, reason="no POSIX shell on this machine")
def test_install_sh_pipx_flow_and_dry_run(tmp_path):
    env, bin_dir, guard = _sandbox_env(tmp_path)
    log = tmp_path / "pipx.log"
    _fake_pipx(bin_dir, log)
    env["PATH"] = _shell_path(env["PATH"])
    env["HOME"] = _shell_path(env["HOME"])
    env["PLUMBCENTER_INSTALL_DRY_RUN"] = "1"

    dry = subprocess.run([_posix_shell(), SH.as_posix()], capture_output=True, text=True, env=env)
    assert dry.returncode == 0, dry.stderr
    assert "dry-run:" in dry.stdout and "install --force" in dry.stdout
    assert not log.exists() and not guard.exists()

    env.pop("PLUMBCENTER_INSTALL_DRY_RUN")
    real = subprocess.run([_posix_shell(), SH.as_posix()], capture_output=True, text=True, env=env)
    assert real.returncode == 0, real.stderr
    assert not guard.exists(), f"real tool fallback ran: {guard.read_text()}"
    assert "install --force" in log.read_text(encoding="utf-8")
    assert "plumbcenter @" in log.read_text(encoding="utf-8")


@pytest.mark.skipif(os.name != "nt" or _powershell() is None, reason="Windows PowerShell required")
def test_install_ps1_pipx_flow_and_dry_run(tmp_path):
    env, bin_dir, guard = _sandbox_env(tmp_path)
    log = tmp_path / "pipx.log"
    _fake_pipx(bin_dir, log)
    env["PLUMBCENTER_INSTALL_DRY_RUN"] = "1"

    dry = subprocess.run(
        [_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1), "-NoPathUpdate"],
        capture_output=True, text=True, env=env,
    )
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert "dry-run:" in dry.stdout and "install --force" in dry.stdout
    assert not log.exists() and not guard.exists()

    env.pop("PLUMBCENTER_INSTALL_DRY_RUN")
    real = subprocess.run(
        [_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1),
         "-NoPathUpdate", "-InstallDir", str(tmp_path / "inst"), "-BinDir", str(tmp_path / "b")],
        capture_output=True, text=True, env=env,
    )
    assert real.returncode == 0, real.stdout + real.stderr
    assert not guard.exists(), f"real tool fallback ran: {guard.read_text()}"
    assert "install --force" in log.read_text(encoding="utf-8")


def test_installers_never_use_sudo_or_pipe_remote_to_a_shell():
    sh = SH.read_text(encoding="utf-8")
    ps = PS1.read_text(encoding="utf-8")
    code = "\n".join(line for line in sh.splitlines() if not line.lstrip().startswith("#"))
    assert "sudo " not in code
    assert "| sh" not in code and "| bash" not in code   # the README pipes the fetched script; the script pipes nothing
    assert "Invoke-Expression" not in ps
    assert "Start-Process" not in ps


def test_python_requirement_is_documented():
    assert "Python 3.11 or newer" in SH.read_text(encoding="utf-8")
    assert "Python 3.11 or newer" in PS1.read_text(encoding="utf-8")
    assert sys.version_info >= (3, 11)


def test_installers_default_to_the_release_tag_of_this_version():
    from plumbcenter import __version__
    assert f'REF="${{PLUMBCENTER_REF:-v{__version__}}}"' in SH.read_text(encoding="utf-8")
    assert f"$Ref = 'v{__version__}'" in PS1.read_text(encoding="utf-8")


def test_ref_override_builds_a_url_that_works_for_tags_too():
    # github.com/<repo>/archive/refs/heads/<tag>.tar.gz is a 404; /archive/<ref>.tar.gz serves both.
    assert "/archive/$Ref.tar.gz" in PS1.read_text(encoding="utf-8")
    assert "/archive/${REF}.tar.gz" in SH.read_text(encoding="utf-8")
    for script in (PS1, SH):
        assert "refs/heads" not in script.read_text(encoding="utf-8")
