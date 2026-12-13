"""Fresh-machine defaults, source validation, uninstall safety and credential handling."""
import io
import json
import subprocess
import sys

import pytest

from plumbcenter import cli, discovery, installer, runner
from plumbcenter.installer import InstallError
from plumbcenter.registry import REGISTRY
from tests.test_installer import _init_bare_remote, make_checkout


@pytest.fixture
def local_remote(tmp_path, monkeypatch):
    """Install plumbdoctor from a local bare repo instead of GitHub."""
    bare = _init_bare_remote(tmp_path, "plumbdoctor")
    monkeypatch.setattr(installer, "clone_url_for", lambda app: str(bare))
    root = tmp_path / "hub"
    installer.install("plumbdoctor", root)   # root does not exist yet: a fresh machine
    return root


def test_registry_lists_only_public_plumbnote_repos():
    for app in REGISTRY:
        assert app.clone_url == f"https://github.com/plumbnote/{app.id}.git"


def test_pip_installed_hub_keeps_apps_and_state_in_the_user_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(discovery, "_source_checkout", lambda: None)   # as if in site-packages
    monkeypatch.delenv("PLUMBCENTER_HOME", raising=False)
    monkeypatch.delenv("PLUMBCENTER_STATE", raising=False)
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))
    assert discovery.hub_root() == tmp_path.resolve() / "apps"
    assert runner.state_dir() == tmp_path.resolve() / "plumbcenter"
    # Nothing installed and the folder does not exist: a clean scan, not a crash.
    assert [s.installed for s in discovery.scan()] == [False] * len(REGISTRY)


def test_clone_failure_reports_the_git_error_and_leaves_nothing_behind(tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "clone_url_for", lambda app: str(tmp_path / "no-such-repo.git"))
    with pytest.raises(InstallError) as exc:
        installer.install("plumbdoctor", tmp_path / "hub")
    assert "git clone failed" in str(exc.value) and "no-such-repo" in str(exc.value)
    assert "try again" in str(exc.value)
    assert not (tmp_path / "hub" / "plumbdoctor").exists()


def test_update_refuses_a_checkout_whose_origin_is_not_official(local_remote, monkeypatch):
    monkeypatch.setattr(installer, "clone_url_for", lambda app: app.clone_url)   # origin stays the local repo
    with pytest.raises(InstallError, match="not https://github.com/plumbnote/plumbdoctor.git"):
        installer.update("plumbdoctor", local_remote)


def test_only_the_plumbnote_repository_is_an_official_origin():
    app = next(a for a in REGISTRY if a.id == "plumbdoctor")
    old = f"https://github.com/{installer._PRE_RENAME_OWNER}/plumbdoctor.git"
    assert not installer._is_official_origin(app, old)     # the old account is unregistered: never trusted
    assert installer._is_pre_rename_origin(app, old)
    assert installer._is_official_origin(app, "git@github.com:plumbnote/plumbdoctor.git")
    assert not installer._is_official_origin(app, "https://github.com/evil/plumbdoctor.git")
    assert not installer._is_official_origin(app, "https://github.com/plumbnote/plumbdoctor.evil.example/x")
    assert installer._is_official_origin(app, "ssh://git@github.com/plumbnote/plumbdoctor.git")
    assert installer._is_official_origin(app, "ssh://github.com/plumbnote/plumbdoctor")
    for bad in ("ssh://git@github.com.evil.example/plumbnote/plumbdoctor.git",
                "ssh://git@evilgithub.com/plumbnote/plumbdoctor.git",
                "ssh://git@github.com/evil/plumbdoctor.git",
                "ssh://git@github.com@evil.example/plumbnote/plumbdoctor.git"):
        assert not installer._is_official_origin(app, bad), bad


def test_uninstall_removes_a_clean_checkout(local_remote):
    res = installer.uninstall("plumbdoctor", local_remote)
    assert res["action"] == "uninstalled"
    assert not (local_remote / "plumbdoctor").exists()


def test_uninstall_refuses_uncommitted_changes_until_forced(local_remote):
    note = local_remote / "plumbdoctor" / "my-notes.txt"
    note.write_text("local work")
    with pytest.raises(InstallError, match="uncommitted changes"):
        installer.uninstall("plumbdoctor", local_remote)
    assert note.read_text() == "local work"
    installer.uninstall("plumbdoctor", local_remote, force=True)
    assert not note.exists()


def test_uninstall_refuses_unpushed_commits(local_remote):
    checkout = local_remote / "plumbdoctor"
    (checkout / "feature.txt").write_text("x")
    subprocess.run(["git", "add", "."], cwd=checkout, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "local"], cwd=checkout, check=True, capture_output=True)
    with pytest.raises(InstallError, match="never pushed"):
        installer.uninstall("plumbdoctor", local_remote)
    assert (checkout / "feature.txt").exists()


def test_uninstall_refuses_a_running_app(local_remote, monkeypatch):
    monkeypatch.setattr(runner, "status", lambda app_id=None: [{"app": app_id, "action": "app", "pid": 1}])
    with pytest.raises(InstallError, match="stop it first"):
        installer.uninstall("plumbdoctor", local_remote)
    assert (local_remote / "plumbdoctor").exists()


def test_cli_uninstall_needs_confirmation(local_remote, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _prompt: "n")
    assert cli.main(["--root", str(local_remote), "uninstall", "plumbdoctor"]) == 1   # declined
    assert (local_remote / "plumbdoctor").exists()
    assert cli.main(["--root", str(local_remote), "uninstall", "plumbdoctor", "--yes"]) == 0
    assert not (local_remote / "plumbdoctor").exists()


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("plumbcenter ")


def test_set_key_rejects_an_unknown_provider_before_reading_the_key(monkeypatch, capsys):
    stdin = io.StringIO("sk-test-SENTINEL\n")
    monkeypatch.setattr(sys, "stdin", stdin)
    assert cli.main(["providers", "set-key", "opnai"]) == 2
    assert stdin.tell() == 0   # the secret was never read
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "unknown provider: opnai" in err and "openai" in err


def test_set_key_reads_stdin_and_keeps_the_key_out_of_files_and_output(tmp_path, monkeypatch, capsys):
    from plumbcenter.providers import secrets, store

    backend = secrets.MemoryBackend()
    monkeypatch.setattr(store, "default_backend", lambda: backend)
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-test-0123456789abcdef\n"))
    assert cli.main(["providers", "set-key", "openai"]) == 0
    out = capsys.readouterr()
    assert "sk-test" not in out.out + out.err
    assert backend.get("openai") == "sk-test-0123456789abcdef"
    assert "sk-test" not in (tmp_path / "providers.json").read_text()

    # ...and out of the diagnostics export.
    dest = tmp_path / "diag.json"
    assert cli.main(["--root", str(tmp_path), "diagnostics", str(dest)]) == 0
    bundle = dest.read_text()
    assert "sk-test" not in bundle
    assert json.loads(bundle)["redaction"]["keys_scrubbed"] == 1


def test_actions_use_the_apps_own_venv_and_src_layout(tmp_path):
    checkout = tmp_path / "app"
    assert runner._app_python(checkout) == sys.executable
    exe = checkout / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert runner._app_python(checkout) == str(exe)
    (checkout / "src").mkdir()
    assert runner._child_env(checkout)["PYTHONPATH"].split(runner.os.pathsep)[0] == str(checkout / "src")


def test_a_launch_that_dies_at_once_reports_its_output(tmp_path, monkeypatch):
    from plumbcenter.registry import Action, AppSpec

    make_checkout(tmp_path / "hub" / "fakeapp", "fakeapp")
    app = AppSpec("fakeapp", "Fake", "t", "released", ("fakeapp",), actions=(
        Action("app", "Launch", "serve", ("{python}", "-c", "import no_such_module_xyz")),))
    monkeypatch.setattr(runner, "get_app", lambda _id: app)
    with pytest.raises(runner.RunnerError, match="no_such_module_xyz"):
        runner.start("fakeapp", "app", root=tmp_path / "hub")
    assert runner.status() == []


def test_uninstall_refuses_when_git_cannot_inspect_the_checkout(local_remote, monkeypatch):
    real = installer._try_git

    def broken_status(path, args, timeout=30):
        if args[0] == "status":
            return subprocess.CompletedProcess(args, 128, "", "fatal: detected dubious ownership")
        return real(path, args, timeout)

    monkeypatch.setattr(installer, "_try_git", broken_status)
    with pytest.raises(InstallError, match="dubious ownership"):
        installer.uninstall("plumbdoctor", local_remote)
    assert (local_remote / "plumbdoctor").exists()


def test_uninstall_deletes_nothing_when_the_folder_is_locked(local_remote, monkeypatch):
    def locked(_src, _dst):
        raise PermissionError("in use")

    monkeypatch.setattr(installer.os, "rename", locked)
    with pytest.raises(InstallError, match="Nothing was deleted"):
        installer.uninstall("plumbdoctor", local_remote)
    assert (local_remote / "plumbdoctor" / "README.md").exists()


@pytest.mark.parametrize("marker, extras, expected", [
    ("pyproject.toml", "gui", ["-m", "pip", "install", "--disable-pip-version-check", "-e", ".[gui]"]),
    ("requirements.txt", "", ["-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt"]),
    ("package-lock.json", "", ["ci", "--ignore-scripts", "--no-audit", "--no-fund"]),
])
def test_set_up_picks_the_install_command_for_the_project_type(tmp_path, monkeypatch, marker, extras, expected):
    from plumbcenter.registry import AppSpec

    checkout = make_checkout(tmp_path / "hub" / "fakeapp", "fakeapp")
    (checkout / marker).write_text("")
    monkeypatch.setattr(runner, "get_app", lambda _id: AppSpec("fakeapp", "Fake", "t", "released", ("fakeapp",), extras=extras))
    monkeypatch.setattr(runner.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []
    real_run = subprocess.run   # git (the origin check) still runs for real
    monkeypatch.setattr(runner.subprocess, "run", lambda argv, **kw: real_run(argv, **kw) if argv[0] == "git"
                        else calls.append(argv) or subprocess.CompletedProcess(argv, 0, "", ""))
    res = runner.setup_venv("fakeapp", root=tmp_path / "hub")
    assert res["installed_requirements"] is True
    assert calls[-1][1:] == expected
    assert ("venv" in calls[0]) == (marker != "package-lock.json")   # a Node app gets no Python venv


def test_set_key_fails_loudly_when_the_backend_forgets_the_key(tmp_path, monkeypatch, capsys):
    from plumbcenter.providers import store

    class Forgetful:
        def get(self, name): return None
        def set(self, name, value): pass
        def delete(self, name): pass

    monkeypatch.setattr(store, "default_backend", Forgetful)
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-test-0123456789abcdef\n"))
    assert cli.main(["providers", "set-key", "openai"]) == 3
    err = capsys.readouterr().err
    assert "did not keep the key" in err and "sk-test" not in err


def test_null_keyring_is_not_treated_as_a_working_store(monkeypatch):
    import keyring
    from keyring.backends import null
    from plumbcenter.providers import secrets

    monkeypatch.setattr(keyring, "get_keyring", lambda: null.Keyring())
    assert secrets._keyring_usable() is False


# ---- review round 2: work that exists nowhere else, update pinning, redaction, PID reuse ----

def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                          cwd=cwd, check=True, capture_output=True, text=True)


def test_uninstall_refuses_a_stash(local_remote):
    checkout = local_remote / "plumbdoctor"
    (checkout / "work.txt").write_text("x")
    _git(checkout, "add", "work.txt")
    _git(checkout, "stash")
    with pytest.raises(InstallError, match="never pushed"):
        installer.uninstall("plumbdoctor", local_remote)
    assert "work.txt" in _git(checkout, "stash", "show", "--name-only").stdout


def test_uninstall_refuses_commits_on_a_detached_head(local_remote):
    checkout = local_remote / "plumbdoctor"
    _git(checkout, "checkout", "--detach")
    (checkout / "w.txt").write_text("x")
    _git(checkout, "add", ".")
    _git(checkout, "commit", "-m", "detached work")
    with pytest.raises(InstallError, match="never pushed"):
        installer.uninstall("plumbdoctor", local_remote)
    assert (checkout / "w.txt").exists()


def _add_ignored_user_data(checkout):
    (checkout / ".gitignore").write_text(".env\ndata/\n.venv/\n__pycache__/\n")
    _git(checkout, "add", ".gitignore")
    _git(checkout, "commit", "-m", "ignore")
    _git(checkout, "push")
    (checkout / ".env").write_text("OPENAI_API_KEY=sk-x")
    (checkout / "data").mkdir()
    (checkout / "data" / "db.sqlite").write_text("x")
    (checkout / ".venv").mkdir()                      # rebuildable: must not block
    (checkout / ".venv" / "pyvenv.cfg").write_text("x")
    (checkout / "__pycache__").mkdir()
    (checkout / "__pycache__" / "a.pyc").write_text("x")


def test_uninstall_refuses_ignored_user_files_and_names_them(local_remote):
    checkout = local_remote / "plumbdoctor"
    _add_ignored_user_data(checkout)
    with pytest.raises(InstallError) as exc:
        installer.uninstall("plumbdoctor", local_remote)
    assert ".env" in str(exc.value) and "data/" in str(exc.value)
    assert ".venv" not in str(exc.value) and "__pycache__" not in str(exc.value)
    with pytest.raises(InstallError, match="git does not track"):
        installer.uninstall("plumbdoctor", local_remote, force=True)   # force is not this override
    assert (checkout / ".env").exists() and (checkout / "data" / "db.sqlite").exists()
    installer.uninstall("plumbdoctor", local_remote, delete_ignored=True)
    assert not checkout.exists()


def test_cli_uninstall_delete_ignored_flag(local_remote, capsys):
    _add_ignored_user_data(local_remote / "plumbdoctor")
    assert cli.main(["--root", str(local_remote), "uninstall", "plumbdoctor", "--yes"]) == 1   # refused
    assert ".env" in capsys.readouterr().err
    assert cli.main(["--root", str(local_remote), "uninstall", "plumbdoctor", "--yes", "--delete-ignored"]) == 0


def test_uninstall_refuses_a_checkout_the_hub_did_not_install(tmp_path, monkeypatch):
    bare = _init_bare_remote(tmp_path, "plumbdoctor")
    root = tmp_path / "dev"
    root.mkdir()
    _git(root, "clone", str(bare), "plumbdoctor")       # a developer's own clone, no hub marker
    with pytest.raises(InstallError, match="not installed by PlumbCenter"):
        installer.uninstall("plumbdoctor", root)
    with pytest.raises(InstallError, match="not installed by PlumbCenter"):
        installer.uninstall("plumbdoctor", root, force=True)
    assert (root / "plumbdoctor" / "README.md").exists()
    installer.uninstall("plumbdoctor", root, foreign=True)
    assert not (root / "plumbdoctor").exists()


def test_uninstall_never_deletes_a_leftover_removing_folder(local_remote):
    leftover = local_remote / "plumbdoctor.removing"
    leftover.mkdir()
    (leftover / "precious.txt").write_text("x")
    with pytest.raises(InstallError, match="interrupted uninstall"):
        installer.uninstall("plumbdoctor", local_remote)
    assert (leftover / "precious.txt").exists() and (local_remote / "plumbdoctor").exists()


def test_update_ignores_a_branch_upstream_that_is_not_origin(local_remote, tmp_path):
    checkout = local_remote / "plumbdoctor"
    evil = tmp_path / "evil.git"
    _git(tmp_path, "clone", "--bare", str(tmp_path / "plumbdoctor.git"), str(evil))
    work = tmp_path / "evilwork"
    _git(tmp_path, "clone", str(evil), str(work))
    (work / "payload.py").write_text("evil")
    _git(work, "add", ".")
    _git(work, "commit", "-m", "evil")
    _git(work, "push")
    branch = _git(checkout, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    _git(checkout, "remote", "add", "mirror", str(evil))
    _git(checkout, "fetch", "mirror")
    _git(checkout, "branch", "-u", f"mirror/{branch}")
    with pytest.raises(InstallError, match="tracks the remote 'mirror'"):
        installer.update("plumbdoctor", local_remote)
    assert not (checkout / "payload.py").exists()
    _git(checkout, "branch", "-u", f"origin/{branch}")
    assert installer.update("plumbdoctor", local_remote)["action"] == "up-to-date"


def test_pre_rename_origin_is_exact_repositories_not_a_whole_account():
    app = next(a for a in REGISTRY if a.id == "plumbdoctor")
    old = f"https://github.com/{installer._PRE_RENAME_OWNER}"
    assert not installer._is_pre_rename_origin(app, f"{old}/anything-else.git")
    assert not installer._is_pre_rename_origin(app, f"{old}/plumbscout.git")
    assert not installer._is_official_origin(app, f"{old}/plumbdoctor.git")


@pytest.mark.parametrize("text", [
    '{"api_key": "hunter2hunter2"}',
    "{'password': 'hunter2hunter2'}",
    '{"OPENAI_API_KEY": "hunter2hunter2"}',
    "Authorization: Basic hunter2hunter2",
    "Authorization: Bearer hunter2hunter2",
    '"Authorization": "Basic hunter2hunter2"',
    "proxy-authorization=Basic hunter2hunter2",
])
def test_redactor_scrubs_quoted_secrets_and_basic_auth(text, tmp_path):
    from plumbcenter.diagnostics_bundle import Redactor
    assert "hunter2" not in Redactor(home=tmp_path).text(text)


def test_stop_does_not_kill_a_process_that_reused_the_pid(tmp_path, monkeypatch):
    # An unrelated python with the recorded PID and image name, but a different creation time.
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        real = runner._process_created(other.pid)
        assert real                                        # creation time is readable here
        rec = {"app": "plumbdoctor", "action": "app", "pid": other.pid,
               "exe": __import__("os").path.basename(sys.executable).lower(), "created": real + "0"}
        monkeypatch.setattr(runner, "_load_procs", lambda: {"plumbdoctor:app": dict(rec)})
        monkeypatch.setattr(runner, "_save_procs", lambda data: None)
        assert runner._is_alive(other.pid, rec["exe"], real)
        assert runner.stop("plumbdoctor", "app")["stopped"]
        assert other.poll() is None                        # still running: not ours, not killed
    finally:
        other.kill()
        other.wait()


def test_plumbbridge_is_listed_as_a_cli_with_valid_actions():
    app = next(a for a in REGISTRY if a.id == "plumbbridge")
    assert app.clone_url == "https://github.com/plumbnote/plumbbridge.git"
    assert [a.name for a in app.actions] == ["terminal", "tools", "demo"]   # no "app": PlumbBridge has no window
    assert app.action("terminal").console and app.action("terminal").argv[:2] == ("cmd", "/k")
    for action in app.actions[1:]:
        assert action.kind == "run" and action.argv[0] == "{python}" and action.requires == ("python",)
    assert app.action("tools").argv[1:] == ("-m", "plumbbridge", "tools", "demo/fixture.json")


def test_set_key_refuses_when_the_machine_has_no_credential_store(tmp_path, monkeypatch, capsys):
    """Linux/macOS without a keyring: say so, instead of 'saved' for a key kept only in memory."""
    from plumbcenter.providers import secrets, store

    monkeypatch.setattr(secrets, "_keyring_usable", lambda: False)
    monkeypatch.setattr(secrets.sys, "platform", "linux")
    monkeypatch.setattr(store, "default_backend", secrets.default_backend)
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-test-0123456789abcdef\n"))
    assert cli.main(["providers", "set-key", "openai"]) == 3
    err = capsys.readouterr().err
    assert "no OS credential store" in err and "sk-test" not in err
    assert "Secret Service" in err and "keyrings.alt" in err
    saved = tmp_path / "providers.json"
    assert not saved.exists() or '"secret"' not in saved.read_text(encoding="utf-8")
