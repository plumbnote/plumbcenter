"""Fresh-machine defaults, source validation, uninstall safety and credential handling."""
import io
import json
import subprocess
import sys

import pytest

from plumbcenter import cli, discovery, installer, runner
from plumbcenter.installer import InstallError
from plumbcenter.registry import REGISTRY
from tests.test_installer import _init_bare_remote


@pytest.fixture
def local_remote(tmp_path, monkeypatch):
    """Install plumbdoctor from a local bare repo instead of GitHub."""
    bare = _init_bare_remote(tmp_path, "plumbdoctor")
    monkeypatch.setattr(installer, "clone_url_for", lambda app: str(bare))
    root = tmp_path / "hub"
    installer.install("plumbdoctor", root)   # root does not exist yet: a fresh machine
    return root


def test_registry_lists_only_public_plumbnote_repos():
    assert "plumbbridge" not in [a.id for a in REGISTRY]          # private: must not be advertised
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


def test_update_accepts_the_pre_rename_origin():
    app = next(a for a in REGISTRY if a.id == "plumbdoctor")
    assert installer._is_official_origin(app, "https://github.com/stepan4002/plumbdoctor.git")
    assert installer._is_official_origin(app, "git@github.com:plumbnote/plumbdoctor.git")
    assert not installer._is_official_origin(app, "https://github.com/evil/plumbdoctor.git")
    assert not installer._is_official_origin(app, "https://github.com/plumbnote/plumbdoctor.evil.example/x")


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
    assert cli.main(["--root", str(local_remote), "uninstall", "plumbdoctor"]) == 1
    assert (local_remote / "plumbdoctor").exists()
    assert cli.main(["--root", str(local_remote), "uninstall", "plumbdoctor", "--yes"]) == 0
    assert not (local_remote / "plumbdoctor").exists()


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("plumbcenter ")


def test_set_key_reads_stdin_and_keeps_the_key_out_of_files_and_output(tmp_path, monkeypatch, capsys):
    from plumbcenter.providers import secrets, store

    backend = secrets.MemoryBackend()
    monkeypatch.setattr(store, "default_backend", lambda: backend)
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-test-0123456789abcdef\n"))
    assert cli.main(["providers", "set-key", "openai"]) == 0
    out = capsys.readouterr()
    assert "sk-test" not in out.out + out.err
    assert backend.get("provider.openai") == "sk-test-0123456789abcdef"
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

    (tmp_path / "hub" / "fakeapp" / ".git").mkdir(parents=True)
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

    checkout = tmp_path / "hub" / "fakeapp"
    (checkout / ".git").mkdir(parents=True)
    (checkout / marker).write_text("")
    monkeypatch.setattr(runner, "get_app", lambda _id: AppSpec("fakeapp", "Fake", "t", "released", ("fakeapp",), extras=extras))
    monkeypatch.setattr(runner.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []
    monkeypatch.setattr(runner.subprocess, "run", lambda argv, **kw: calls.append(argv) or subprocess.CompletedProcess(argv, 0, "", ""))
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
    assert cli.main(["providers", "set-key", "openai"]) == 1
    err = capsys.readouterr().err
    assert "did not keep the key" in err and "sk-test" not in err


def test_null_keyring_is_not_treated_as_a_working_store(monkeypatch):
    import keyring
    from keyring.backends import null
    from plumbcenter.providers import secrets

    monkeypatch.setattr(keyring, "get_keyring", lambda: null.Keyring())
    assert secrets._keyring_usable() is False
