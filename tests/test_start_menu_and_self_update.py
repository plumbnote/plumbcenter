"""Start Menu shortcuts, PlumbCenter's self-update and updates of apps installed outside the
workspace. No network, no real Start Menu, no real installs: everything runs in tmp_path."""
from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from plumbcenter import discovery, outside, selfupdate, shortcuts, updater
from plumbcenter.registry import get_app


def _touch(path: Path, data: bytes = b"") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _venv(root: Path, app_id: str, version: str) -> Path:
    _touch(root / "pyvenv.cfg")
    (root / "Lib" / "site-packages" / f"{app_id}-{version}.dist-info").mkdir(parents=True)
    return root


@pytest.fixture
def start_menu(tmp_path, monkeypatch):
    folder = tmp_path / "Start Menu" / "Programs"
    monkeypatch.setattr(shortcuts, "programs_dir", lambda: folder)
    monkeypatch.setattr(shortcuts, "supported", lambda: True)
    return folder


# -- shortcut paths -------------------------------------------------------------------------

def test_shortcut_lives_in_the_users_start_menu_named_after_the_app(start_menu):
    app = get_app("plumbscout")
    assert shortcuts.link_path(app) == start_menu / "PlumbScout.lnk"
    assert shortcuts.has_shortcut(app) is False
    _touch(start_menu / "PlumbScout.lnk")
    assert shortcuts.has_shortcut(app) is True


def test_programs_dir_follows_appdata(monkeypatch, tmp_path):
    monkeypatch.undo()   # the conftest pins programs_dir; check the real one
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert shortcuts.programs_dir() == tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def test_uv_tool_install_gets_its_gui_script_and_packaged_icon(start_menu, tmp_path, monkeypatch):
    app = get_app("plumbscout")
    gui = _touch(tmp_path / ".local" / "bin" / "plumbscout-gui.exe")
    env = _venv(tmp_path / "uv" / "tools" / "plumbscout", "plumbscout", "1.2.0")
    icon = _touch(env / "Lib" / "site-packages" / "plumbscout" / "assets" / "plumbscout.ico")
    monkeypatch.setattr(discovery, "find_installed", lambda a: gui if a.id == "plumbscout" else None)
    monkeypatch.setattr(outside, "_tool_roots", lambda a: [("uv", tmp_path / "uv" / "tools" / a.id)])
    sc = shortcuts.plan(app)
    assert (sc.link, sc.target, sc.arguments, sc.icon) == (start_menu / "PlumbScout.lnk", str(gui), "", str(icon))


def test_desktop_build_uses_its_own_exe_and_icon(start_menu, tmp_path, monkeypatch):
    exe = _touch(tmp_path / "Programs" / "PlumbStudio" / "PlumbStudio.exe")
    monkeypatch.setattr(discovery, "find_installed", lambda a: exe)
    sc = shortcuts.plan(get_app("plumbstudio"), checkout=tmp_path / "checkout")   # a desktop build wins
    assert sc.target == sc.icon == str(exe)


def test_terminal_app_opens_its_tui_and_only_once_it_has_one(start_menu, tmp_path, monkeypatch):
    app = get_app("plumbcode")
    cli = _touch(tmp_path / "bin" / "plumbcode.exe")
    monkeypatch.setattr(discovery, "find_installed", lambda a: cli)
    assert shortcuts.plan(app) is None                    # a release from before the full-screen app
    tui = _touch(tmp_path / "bin" / "plumbcode-tui.exe")
    assert shortcuts.plan(app).target == str(tui)


def test_checkout_needs_set_up_then_runs_its_venv(start_menu, tmp_path):
    app = get_app("plumbdoctor")
    checkout = tmp_path / "plumbdoctor"
    checkout.mkdir()
    assert shortcuts.plan(app, checkout) is None
    with pytest.raises(shortcuts.ShortcutError, match="Set it up first"):
        shortcuts.add(app, checkout, writer=lambda sc: None)
    pythonw = _touch(checkout / ".venv" / "Scripts" / "pythonw.exe")
    icon = _touch(checkout / "packaging" / "plumbdoctor.ico")
    written = []
    sc = shortcuts.add(app, checkout, writer=written.append)
    assert written == [sc]
    assert (sc.target, sc.arguments, sc.workdir, sc.icon) == (str(pythonw), "-m plumbdoctor.gui.app", str(checkout), str(icon))


def test_checkout_tui_runs_the_tui_subcommand(start_menu, tmp_path):
    checkout = tmp_path / "plumbbridge"
    python = _touch(checkout / ".venv" / "Scripts" / "python.exe")
    assert shortcuts.plan(get_app("plumbbridge"), checkout) is None   # no tui.py in this version
    _touch(checkout / "plumbbridge" / "tui.py")
    sc = shortcuts.plan(get_app("plumbbridge"), checkout)
    assert (sc.target, sc.arguments) == (str(python), "-m plumbbridge tui")


def test_uninstall_removes_only_a_shortcut_into_the_removed_checkout(start_menu, tmp_path):
    app = get_app("plumbdoctor")
    link = start_menu / "PlumbDoctor.lnk"
    checkout = tmp_path / "plumbdoctor"
    _touch(link, b"L\x00\x00\x00" + "C:\\Users\\x\\AppData\\Local\\Programs\\PlumbDoctor\\PlumbDoctor.exe".encode("utf-16-le"))
    assert not shortcuts.remove_if_inside(app, checkout) and link.exists()   # the app's own installer made it
    _touch(link, b"L\x00\x00\x00\x00" + f"{checkout}\\.venv\\Scripts\\pythonw.exe".encode("utf-16-le"))
    assert not shortcuts.remove_if_inside(app, tmp_path / "plumbdoc")      # a prefix is not "inside"
    assert shortcuts.remove_if_inside(app, checkout) and not link.exists()


def test_scan_reports_whether_the_shortcut_exists(start_menu, tmp_path):
    rows = {s.id: s for s in discovery.scan(tmp_path)}
    assert rows["plumbgate"].start_menu is False
    _touch(start_menu / "PlumbGate.lnk")
    assert discovery.get_status("plumbgate", tmp_path).start_menu is True


# -- version compare ------------------------------------------------------------------------

def test_newest_compares_numerically_across_sources():
    assert updater.newest("1.9.0", "1.10.0") == "1.10.0"
    assert updater.newest("v1.3.0", None, "garbage") == "v1.3.0"
    assert updater.newest(None, None) is None
    assert updater.is_newer("1.3.0", "1.2.0") and not updater.is_newer("1.2.0", "1.2.0")


# -- self-update ------------------------------------------------------------------------------

def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


class _Resp(io.BytesIO):
    headers: dict = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _hub_release(data: bytes, sha: str, version="9.0.0"):
    url = f"https://github.com/plumbnote/plumbcenter/releases/download/v{version}/PlumbCenter-{version}-win64.zip"
    asset = updater.ReleaseAsset(f"PlumbCenter-{version}-win64.zip", url, len(data), sha)
    rel = updater.ReleaseInfo("plumbnote/plumbcenter", f"v{version}", version, "", assets=(asset,))
    return rel, url


def _installed_hub(tmp_path) -> Path:
    inst = tmp_path / "Programs" / "PlumbCenter"
    _touch(inst / "PlumbCenter.exe", b"old")
    return inst


def test_checksum_mismatch_aborts_the_self_update(tmp_path, monkeypatch):
    inst = _installed_hub(tmp_path)
    data = _zip({"PlumbCenter/PlumbCenter.exe": b"evil"})
    rel, url = _hub_release(data, "0" * 64)
    monkeypatch.setattr(updater, "_open", lambda u, hosts, accept, timeout: _Resp(data))
    spawned = []
    with pytest.raises(updater.UpdaterError, match="checksum mismatch"):
        selfupdate.start_hub_update(fetcher=lambda repo: rel, install_dir=inst, spawn=lambda *a, **k: spawned.append(a),
                                    state=tmp_path / "state")
    assert spawned == []                                      # no helper, no restart
    assert (inst / "PlumbCenter.exe").read_bytes() == b"old"
    assert sorted(p.name for p in inst.parent.iterdir()) == ["PlumbCenter"]   # nothing staged


def test_self_update_stages_the_verified_build_and_starts_a_hidden_helper(tmp_path, monkeypatch):
    inst = _installed_hub(tmp_path)
    data = _zip({"PlumbCenter/PlumbCenter.exe": b"new", "PlumbCenter/_internal/x.txt": b"x"})
    rel, url = _hub_release(data, hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(updater, "_open", lambda u, hosts, accept, timeout: _Resp(data))
    spawned = []
    res = selfupdate.start_hub_update(fetcher=lambda repo: rel, install_dir=inst, pid=4242,
                                      spawn=lambda argv, **kw: spawned.append((argv, kw)), state=tmp_path / "state")
    assert res["action"] == "restarting" and res["tag"] == "v9.0.0"
    argv, kw = spawned[0]
    new_dir = Path(argv[argv.index("-NewDir") + 1])
    assert (new_dir / "PlumbCenter.exe").read_bytes() == b"new"
    assert (inst / "PlumbCenter.exe").read_bytes() == b"old"   # swapped only after this process exits
    assert argv[argv.index("-WaitPid") + 1] == "4242"
    assert argv[argv.index("-InstallDir") + 1] == str(inst)
    # The helper must not work inside the folder it renames (1.3.1: it inherited the shortcut's cwd).
    assert Path(kw["cwd"]) == inst.parent and not Path(kw["cwd"]).is_relative_to(inst)
    assert argv[argv.index("-ResultFile") + 1] == str(tmp_path / "state" / selfupdate.RESULT_FILE)
    assert (tmp_path / "state" / "plumbcenter-update.ps1").read_text(encoding="utf-8") == selfupdate.HELPER_PS1
    if selfupdate.NO_WINDOW:   # Windows: the helper must never flash a console
        assert kw["creationflags"] & 0x08000000


@pytest.mark.skipif(not selfupdate.NO_WINDOW or not shutil.which("powershell"), reason="Windows PowerShell")
def test_helper_swaps_the_folders_after_the_process_exits(tmp_path):
    inst = _installed_hub(tmp_path)
    _touch(inst / "uninstall.ps1", b"keep me")
    new_dir = _touch(tmp_path / "Programs" / "PlumbCenter.new" / "PlumbCenter" / "PlumbCenter.exe", b"new").parent
    helper = _touch(tmp_path / "helper.ps1", selfupdate.HELPER_PS1.encode("utf-8"))
    gone = subprocess.Popen([sys.executable, "-c", "pass"])   # stands in for PlumbCenter, already exited
    gone.wait()
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(helper),
                           "-WaitPid", str(gone.pid), "-NewDir", str(new_dir),
                           "-StagingRoot", str(new_dir.parent), "-InstallDir", str(inst), "-Version", "9.0.0",
                           "-UninstallKey", "HKCU:\\Software\\PlumbCenterHelperTest-none",
                           "-ResultFile", str(tmp_path / selfupdate.RESULT_FILE)],
                          capture_output=True, text=True, timeout=120, cwd=str(inst))   # the 1.3.1 trap
    assert done.returncode == 0, done.stdout + done.stderr
    assert (inst / "PlumbCenter.exe").read_bytes() == b"new"
    assert (inst / "uninstall.ps1").read_bytes() == b"keep me"
    assert sorted(p.name for p in inst.parent.iterdir()) == ["PlumbCenter"]
    assert selfupdate.take_update_result(tmp_path) == {"ok": True, "version": "9.0.0", "reason": ""}


@pytest.mark.skipif(not selfupdate.NO_WINDOW or not shutil.which("powershell"), reason="Windows PowerShell")
def test_helper_reports_a_folder_kept_in_use_and_changes_nothing(tmp_path):
    inst = _installed_hub(tmp_path)
    new_dir = _touch(tmp_path / "Programs" / "PlumbCenter.new" / "PlumbCenter" / "PlumbCenter.exe", b"new").parent
    helper = _touch(tmp_path / "helper.ps1", selfupdate.HELPER_PS1.encode("utf-8"))
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    blocker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], cwd=str(inst))
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(helper),
                        "-WaitPid", str(gone.pid), "-NewDir", str(new_dir), "-StagingRoot", str(new_dir.parent),
                        "-InstallDir", str(inst), "-Version", "9.0.0",
                        "-UninstallKey", "HKCU:\\Software\\PlumbCenterHelperTest-none",
                        "-ResultFile", str(tmp_path / selfupdate.RESULT_FILE)],
                       capture_output=True, text=True, timeout=120)
    finally:
        blocker.kill()
        blocker.wait()
    res = selfupdate.take_update_result(tmp_path)
    assert res["ok"] is False and "stayed in use" in res["reason"]
    assert (inst / "PlumbCenter.exe").read_bytes() == b"old"
    assert selfupdate.take_update_result(tmp_path) is None   # shown once


def test_update_result_is_read_once_and_tolerates_junk(tmp_path):
    assert selfupdate.take_update_result(tmp_path) is None
    (tmp_path / selfupdate.RESULT_FILE).write_bytes(b"\xef\xbb\xbf" + b'{"ok": false, "version": "1.3.2", "reason": "x"}')
    assert selfupdate.take_update_result(tmp_path)["version"] == "1.3.2"
    assert not (tmp_path / selfupdate.RESULT_FILE).exists()
    (tmp_path / selfupdate.RESULT_FILE).write_text("not json")
    assert selfupdate.take_update_result(tmp_path) is None


def test_installer_shortcut_does_not_start_inside_the_install_folder():
    ps1 = (Path(__file__).resolve().parent.parent / "install.ps1").read_text(encoding="utf-8")
    assert "$shortcut.WorkingDirectory = $InstallDir" not in ps1
    assert "$shortcut.WorkingDirectory = $env:USERPROFILE" in ps1


def test_self_update_needs_a_newer_release(tmp_path):
    from plumbcenter import __version__
    rel, _ = _hub_release(b"", "0" * 64, version=__version__)
    with pytest.raises(updater.UpdaterError, match="up to date"):
        selfupdate.start_hub_update(fetcher=lambda repo: rel, install_dir=_installed_hub(tmp_path),
                                    spawn=lambda *a, **k: None, state=tmp_path)


def test_pip_installed_hub_is_told_how_to_update(monkeypatch):
    monkeypatch.setattr(selfupdate, "hub_install_dir", lambda: None)
    with pytest.raises(updater.UpdaterError, match="uv tool upgrade plumbcenter"):
        selfupdate.start_hub_update(fetcher=lambda repo: None)


def test_swap_in_keeps_the_uninstaller_and_rolls_back_on_failure(tmp_path, monkeypatch):
    inst = _touch(tmp_path / "App" / "App.exe", b"old").parent
    _touch(inst / "uninstall.ps1", b"bye")
    new = _touch(tmp_path / "App.new" / "App" / "App.exe", b"new").parent
    selfupdate.swap_in(new, inst)
    assert (inst / "App.exe").read_bytes() == b"new" and (inst / "uninstall.ps1").read_bytes() == b"bye"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["App"]

    new = _touch(tmp_path / "App.new" / "App" / "App.exe", b"newer").parent
    real_rename = selfupdate.os.rename

    def locked(src, dst):
        if Path(src) == new:
            raise PermissionError("in use")
        real_rename(src, dst)
    monkeypatch.setattr(selfupdate.os, "rename", locked)
    with pytest.raises(updater.UpdaterError, match="nothing was changed"):
        selfupdate.swap_in(new, inst)
    assert (inst / "App.exe").read_bytes() == b"new"


# -- apps installed outside the workspace -----------------------------------------------------

def test_tool_env_and_version_of_each_install_kind(tmp_path, monkeypatch):
    app = get_app("plumbgate")
    venv = _venv(tmp_path / "PlumbGate" / "venv", "plumbgate", "1.2.0")
    assert outside.tool_env(app, venv / "Scripts" / "plumbgate-gui.exe") == ("venv", venv)
    assert outside.tool_env(app, tmp_path / "PlumbGate" / "bin" / "plumbgate-gui.exe") == ("venv", venv)
    uv = _venv(tmp_path / "uv" / "plumbgate", "plumbgate", "1.2.1")
    monkeypatch.setattr(outside, "_tool_roots", lambda a: [("uv", uv)])
    assert outside.tool_env(app, tmp_path / ".local" / "bin" / "plumbgate-gui.exe") == ("uv", uv)
    assert outside.installed_version(app, "uv", uv) == "1.2.1"
    desktop = tmp_path / "Programs" / "PlumbGate" / "PlumbGate.exe"
    assert outside.tool_env(app, desktop) == ("desktop", desktop.parent)


def test_pip_spec_prefers_pypi_and_falls_back_to_the_release_archive():
    doctor, code = get_app("plumbdoctor"), get_app("plumbcode")
    assert outside.pip_spec(doctor, "1.3.0", True, "v1.3.0") == "plumbdoctor[gui,ai]==1.3.0"
    assert outside.pip_spec(code, "1.3.0", False, "v1.3.0") == \
        "plumbcode[tui] @ https://github.com/plumbnote/plumbcode/archive/refs/tags/v1.3.0.tar.gz"


def _uv_scout(tmp_path, monkeypatch, version="1.2.0"):
    gui = _touch(tmp_path / ".local" / "bin" / "plumbscout-gui.exe")
    env = _venv(tmp_path / "uv" / "plumbscout", "plumbscout", version)
    monkeypatch.setattr(discovery, "find_installed", lambda a: gui if a.id == "plumbscout" else None)
    monkeypatch.setattr(outside, "_tool_roots", lambda a: [("uv", env)])
    monkeypatch.setattr(outside.shutil, "which", lambda name: f"C:\\tools\\{name}.exe")
    return env


def test_update_check_sees_a_uv_install_and_a_newer_pypi_release(tmp_path, monkeypatch):
    _uv_scout(tmp_path, monkeypatch)
    rel = lambda repo: updater.ReleaseInfo(repo, "v1.2.0", "1.2.0", "")   # GitHub still on 1.2.0
    rows = {r.app_id: r for r in updater.check_updates(tmp_path, fetcher=rel,
                                                       pypi_fetcher=lambda p: "1.3.0" if p == "plumbscout" else None)}
    scout = rows["plumbscout"]
    assert (scout.installed, scout.current, scout.source, scout.latest, scout.state) == (True, "1.2.0", "uv", "1.3.0", "update")
    assert rows["plumbgate"].installed is False                # not installed anywhere


def test_update_reinstalls_with_the_same_tool(tmp_path, monkeypatch):
    _uv_scout(tmp_path, monkeypatch)
    ran = []
    res = outside.update("plumbscout", fetcher=lambda repo: updater.ReleaseInfo(repo, "v1.3.0", "1.3.0", ""),
                         pypi_fetcher=lambda p: "1.3.0", run=ran.append)
    assert ran == [["C:\\tools\\uv.exe", "tool", "install", "--force", "plumbscout==1.3.0"]]
    assert res["ref"] == "v1.3.0"
    with pytest.raises(updater.UpdaterError, match="up to date"):
        outside.update("plumbscout", fetcher=lambda repo: updater.ReleaseInfo(repo, "v1.2.0", "1.2.0", ""),
                       pypi_fetcher=lambda p: None, run=ran.append)


def test_apply_update_routes_an_outside_install_to_it(tmp_path, monkeypatch):
    _uv_scout(tmp_path, monkeypatch)
    monkeypatch.setattr(outside, "update", lambda app_id, fetcher=None: {"app": app_id, "action": "updated"})
    assert updater.apply_update("plumbscout", root=tmp_path, fetcher=lambda r: None)["action"] == "updated"


def test_sha256sums_list_verifies_a_download(tmp_path, monkeypatch):
    data = b"studio zip"
    base = "https://github.com/plumbnote/plumbstudio/releases/download/v1.3.0/"
    sums = f"{'1' * 64}  other.zip\n{hashlib.sha256(data).hexdigest()} *PlumbStudio-v1.3.0-windows-x64.zip\n"
    payloads = {base + "PlumbStudio-v1.3.0-windows-x64.zip": data, base + "SHA256SUMS.txt": sums.encode()}
    monkeypatch.setattr(updater, "_open", lambda u, hosts, accept, timeout: _Resp(payloads[u]))
    asset = updater.ReleaseAsset("PlumbStudio-v1.3.0-windows-x64.zip", base + "PlumbStudio-v1.3.0-windows-x64.zip")
    rel = updater.ReleaseInfo("plumbnote/plumbstudio", "v1.3.0", "1.3.0", "",
                              assets=(asset, updater.ReleaseAsset("SHA256SUMS.txt", base + "SHA256SUMS.txt")))
    assert updater.download_asset(rel, asset, tmp_path)["verified"]
