"""Regression tests for the strict-review findings (PCE-xx). No network: remotes are local."""
import subprocess
import sys
import threading
import time

import pytest

from plumbcenter import cli, discovery, installer, runner, updater
from plumbcenter.diagnostics_bundle import Redactor
from plumbcenter.installer import InstallError
from plumbcenter.registry import Action, AppSpec, get_app
from tests.test_installer import _git, _init_bare_remote, make_checkout

GATE = get_app("plumbgate")


def _demo_writes(marker):
    return f"open({str(marker)!r}, 'w').write('ran')\n"


# -- PCE-01: only official checkouts are run, started or set up ---------------------------

@pytest.mark.parametrize("origin", ["https://example.invalid/evil.git", ""])
def test_foreign_checkout_is_never_executed(tmp_path, origin):
    root = tmp_path / "hub"
    checkout = root / "plumbgate"
    checkout.mkdir(parents=True)
    _git(checkout, "init", "-q")
    if origin:
        _git(checkout, "remote", "add", "origin", origin)
    marker = tmp_path / "ran.txt"
    (checkout / "demo").mkdir()
    (checkout / "demo" / "run.py").write_text(_demo_writes(marker))
    for call in (lambda: runner.run_action("plumbgate", "demo", root=root),
                 lambda: runner.start("plumbgate", "app", root=root),
                 lambda: runner.setup_venv("plumbgate", root=root)):
        with pytest.raises(runner.RunnerError, match="official repository"):
            call()
    assert not marker.exists() and not (checkout / ".venv").exists()


def test_a_folder_inside_an_official_repo_does_not_borrow_its_origin(tmp_path):
    outer = make_checkout(tmp_path / "outer", "plumbgate")     # official origin, one level up
    checkout = outer / "hub" / "plumbgate"
    (checkout / ".git").mkdir(parents=True)                   # not a real repo
    marker = tmp_path / "ran.txt"
    (checkout / "demo").mkdir()
    (checkout / "demo" / "run.py").write_text(_demo_writes(marker))
    with pytest.raises(runner.RunnerError):
        runner.run_action("plumbgate", "demo", root=outer / "hub")
    assert not marker.exists()


def test_official_checkout_runs(tmp_path):
    checkout = make_checkout(tmp_path / "hub" / "plumbgate", "plumbgate")
    (checkout / "demo").mkdir()
    (checkout / "demo" / "run.py").write_text("print('official ran')\n")
    assert "official ran" in runner.run_action("plumbgate", "demo", root=tmp_path / "hub")["output"]


# -- PCE-02: credentials in an origin URL are never shown and do not break the check ------

def test_origin_credentials_are_stripped_from_errors_and_comparison(tmp_path):
    token = "ghp_FAKEtoken1234567890abcdef"
    evil = make_checkout(tmp_path / "a" / "plumbgate", "plumbgate", f"https://me:{token}@evil.example/x.git")
    problem = installer.origin_problem(GATE, evil)
    assert problem and token not in problem and "me:" not in problem and "evil.example" in problem
    with pytest.raises(InstallError) as exc:
        installer.update("plumbgate", tmp_path / "a")
    assert token not in str(exc.value)
    ok = make_checkout(tmp_path / "b" / "plumbgate", "plumbgate",
                       f"https://me:{token}@github.com/plumbnote/plumbgate.git")
    assert installer.origin_problem(GATE, ok) is None


def test_diagnostics_redactor_scrubs_url_userinfo(tmp_path):
    out = Redactor(home=tmp_path).text("origin https://me:hunter2token@github.com/plumbnote/x.git")
    assert "hunter2token" not in out and "https://***@github.com" in out


# -- PCE-04: user data under a folder called dist/build/.cache is not a cache -------------

def test_nested_generic_names_are_user_data_but_real_caches_are_not(tmp_path):
    repo = make_checkout(tmp_path / "plumbgate", "plumbgate")
    (repo / ".gitignore").write_text("*.db\ndist/\n__pycache__/\n")
    (repo / "exports" / "dist").mkdir(parents=True)
    (repo / "exports" / "dist" / "customers.db").write_text("data")
    (repo / "dist").mkdir()
    (repo / "dist" / "pkg.whl").write_text("x")
    (repo / "pkg" / "__pycache__").mkdir(parents=True)
    (repo / "pkg" / "__pycache__" / "m.pyc").write_text("x")
    found = installer._ignored_user_files(repo)
    assert any(p.startswith("exports/") for p in found)
    assert not any(p.startswith(("dist", "pkg/")) for p in found)


# -- PCE-03 / PCE-13: release tags and a failed fetch -------------------------------------

@pytest.fixture
def tagged_remote(tmp_path, monkeypatch):
    """plumbdoctor remote: v1.0.0, v1.1.0, then one unreleased commit on master."""
    bare = _init_bare_remote(tmp_path, "plumbdoctor")
    work = tmp_path / "plumbdoctor-work"
    _git(work, "tag", "v1.0.0")
    for name in ("released.txt", "unreleased.txt"):
        (work / name).write_text(name)
        _git(work, "add", name)
        _git(work, "commit", "-q", "-m", name)
        if name == "released.txt":
            _git(work, "tag", "v1.1.0")
    _git(work, "push", "-q", "origin", "master", "--tags")
    monkeypatch.setattr(installer, "clone_url_for", lambda app: str(bare))
    return tmp_path / "hub"


def test_install_and_update_follow_the_release_tag_not_main(tagged_remote):
    res = installer.install("plumbdoctor", tagged_remote, tag="v1.0.0")
    checkout = tagged_remote / "plumbdoctor"
    assert res["ref"] == "v1.0.0" and res["commit"]
    assert not (checkout / "released.txt").exists()
    res = installer.update("plumbdoctor", tagged_remote, tag="v1.1.0")
    assert res["action"] == "updated" and res["ref"] == "v1.1.0"
    assert (checkout / "released.txt").exists() and not (checkout / "unreleased.txt").exists()
    with pytest.raises(InstallError, match="v9.9.9"):
        installer.update("plumbdoctor", tagged_remote, tag="v9.9.9")


def test_install_of_a_missing_tag_leaves_nothing(tagged_remote):
    with pytest.raises(InstallError, match="v9.9.9"):
        installer.install("plumbdoctor", tagged_remote, tag="v9.9.9")
    assert not (tagged_remote / "plumbdoctor").exists()


def test_failed_fetch_never_merges(tagged_remote, monkeypatch):
    installer.install("plumbdoctor", tagged_remote)
    real, seen = installer._run_git, []

    def fake(path, args, timeout=30):
        seen.append(args[0])
        if args[0] == "fetch":
            return subprocess.CompletedProcess(args, 1, "", "fatal: unable to access")
        return real(path, args, timeout)

    monkeypatch.setattr(installer, "_run_git", fake)
    with pytest.raises(InstallError, match="git fetch failed"):
        installer.update("plumbdoctor", tagged_remote)
    assert "merge" not in seen


# -- PCE-27: files created after the uninstall prompt are not deleted unseen --------------

def test_uninstall_refuses_files_the_user_was_not_shown(tagged_remote):
    installer.install("plumbdoctor", tagged_remote)
    checkout = tagged_remote / "plumbdoctor"
    (checkout / ".git" / "info" / "exclude").write_text("*.db\n")
    (checkout / "a.db").write_text("shown")
    shown = installer.ignored_user_files("plumbdoctor", tagged_remote)
    (checkout / "b.db").write_text("created later")
    with pytest.raises(InstallError, match="b.db"):
        installer.uninstall("plumbdoctor", tagged_remote, delete_ignored=True, confirmed_ignored=shown)
    assert (checkout / "b.db").exists()


# -- PCE-09: the frozen exe has no Python of its own --------------------------------------

def test_health_reports_missing_python_in_the_frozen_exe(tmp_path, monkeypatch):
    make_checkout(tmp_path / "hub" / "plumbgate", "plumbgate")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)
    health = runner.health("plumbgate", root=tmp_path / "hub")
    assert health["state"] == "error" and "missing executable: python" in health["reasons"]


# -- PCE-12: stopping something that is not running says so ------------------------------

def test_stop_of_a_not_running_app_says_so(tmp_path, capsys):
    assert runner.stop("plumbgate", "app")["was_running"] is False
    assert cli.main(["--root", str(tmp_path), "stop", "plumbgate"]) == 0
    assert "was not running" in capsys.readouterr().out


# -- PCE-14: concurrent writers never drop a process record -------------------------------

def test_process_table_lock_serialises_writers():
    def add(i):
        with runner._procs_lock():
            data = runner._load_procs()
            time.sleep(0.01)                       # widen the race window
            data[f"app{i}:x"] = {"pid": i}
            runner._save_procs(data)

    threads = [threading.Thread(target=add, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(runner._load_procs()) == 12


# -- PCE-15: a timed-out action does not leave its children running -----------------------

def test_timeout_kills_the_whole_process_tree(tmp_path, monkeypatch):
    checkout = make_checkout(tmp_path / "hub" / "fakeapp", "fakeapp")
    pidfile = checkout / "child.pid"
    code = ("import subprocess, sys, time\n"
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"open({str(pidfile)!r}, 'w').write(str(p.pid))\n"
            "time.sleep(60)\n")
    app = AppSpec("fakeapp", "Fake", "t", "released", ("fakeapp",),
                  actions=(Action("slow", "Slow", "run", ("{python}", "-c", code)),))
    monkeypatch.setattr(runner, "get_app", lambda _id: app)
    res = runner.run_action("fakeapp", "slow", root=tmp_path / "hub", timeout=5)
    assert res["exit_code"] == -1 and "timed out" in res["output"]
    child = int(pidfile.read_text())
    deadline = time.time() + 10
    while time.time() < deadline and runner._is_alive(child):
        time.sleep(0.2)
    assert not runner._is_alive(child)


# -- PCE-10: updates --refresh honours --root ---------------------------------------------

def test_updates_refresh_uses_the_given_root(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(updater, "check_updates", lambda **kw: seen.update(kw) or [])
    cli.main(["--root", str(tmp_path), "updates", "--refresh", "--no-cache", "--json"])
    assert seen["root"] == tmp_path.resolve()


# -- PCE-25: failures are not cached, and a failure costs one request --------------------

def test_github_metadata_does_not_cache_errors(monkeypatch):
    calls = []

    def offline(req, timeout=None):
        calls.append(req.full_url)
        raise OSError("offline")

    monkeypatch.setattr(discovery.urllib.request, "urlopen", offline)
    discovery._github_cache.clear()
    assert discovery.github_metadata(GATE)["error"]
    assert discovery.github_metadata(GATE)["error"]
    assert len(calls) == 2          # one per call: no release request after a failure, no cache


# -- PCE-22: a pip-installed hub never reports an enclosing repo as itself ---------------

def test_hub_repo_is_none_outside_a_source_checkout(tmp_path, monkeypatch):
    fake_pkg = make_checkout(tmp_path / "project", "x") / "venv" / "site-packages" / "plumbcenter"
    fake_pkg.mkdir(parents=True)
    monkeypatch.setattr(discovery, "__file__", str(fake_pkg / "discovery.py"))
    assert discovery._hub_repo() is None


# -- SU-01 / SU-12: keys under the contract name, legacy names migrated -------------------

def test_keys_use_the_contract_name_and_legacy_names_are_migrated(tmp_path):
    from plumbcenter.providers.secrets import MemoryBackend
    from plumbcenter.providers.store import ProviderStore

    backend = MemoryBackend()
    store = ProviderStore(home=tmp_path, secrets=backend)
    store.configure("openai", api_key="sk-new-0123456789abcdef", enabled=True)
    assert backend.get("openai") == "sk-new-0123456789abcdef" and backend.get("provider.openai") is None

    backend.set("provider.groq", "gsk-legacy-0123456789abcdef")       # saved by PlumbCenter <= 1.1
    assert store.get_key("groq") == "gsk-legacy-0123456789abcdef"
    assert backend.get("groq") == "gsk-legacy-0123456789abcdef" and backend.get("provider.groq") is None
    store.remove("groq")
    assert backend.get("groq") is None


def test_saving_a_new_key_removes_the_legacy_copy(tmp_path):
    from plumbcenter.providers.secrets import MemoryBackend
    from plumbcenter.providers.store import ProviderStore

    backend = MemoryBackend()
    store = ProviderStore(home=tmp_path, secrets=backend)
    backend.set("provider.groq", "gsk-old-0123456789abcdef")
    store.configure("groq", api_key="gsk-rotated-0123456789abcdef", enabled=True)
    assert backend.get("groq") == "gsk-rotated-0123456789abcdef" and backend.get("provider.groq") is None
    assert store.get_key("groq") == "gsk-rotated-0123456789abcdef"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_dpapi_fallback_writes_the_file_siblings_read_and_migrates_old_files(tmp_path):
    import json

    from plumbcenter.providers import secrets
    from plumbcenter.providers.store import ProviderStore

    backend = secrets.DpapiFileBackend(home=tmp_path)
    store = ProviderStore(home=tmp_path, secrets=backend)
    store.configure("openai", api_key="sk-dpapi-0123456789abcdef", enabled=True)
    assert (tmp_path / "secrets" / "openai.bin").is_file()             # PlumbDoctor/PlumbStudio read this
    assert json.loads((tmp_path / "providers.json").read_text())["providers"]["openai"]["secret"] == "dpapi"

    old = tmp_path / "secrets" / "provider.groq.dpapi"                   # PlumbCenter <= 1.1 layout
    old.write_bytes(secrets._dpapi_protect(b"gsk-old-0123456789abcdef"))
    assert store.get_key("groq") == "gsk-old-0123456789abcdef"
    assert (tmp_path / "secrets" / "groq.bin").is_file() and not old.exists()


# -- SU-03: a checkout past the release tag is not reported "up to date" ------------------

def test_a_checkout_past_the_release_is_not_up_to_date():
    from tests.test_updater import _rel, _statuses

    out = {s.app_id: s for s in updater.check_updates(
        fetcher=lambda repo: _rel(repo, "v1.1.0"),
        statuses=_statuses({"plumbdoctor": "v1.1.0-10-g517311f", "plumbgate": "v1.1.0"}))}
    assert out["plumbdoctor"].state == "ahead" and "10 commits past v1.1.0" in out["plumbdoctor"].message
    assert not out["plumbdoctor"].update_available
    assert out["plumbgate"].state == "up-to-date"


# -- SU-11: an app that needs a newer Python says so up front -----------------------------

def test_app_needing_a_newer_python_is_refused_with_a_clear_message(tmp_path):
    checkout = make_checkout(tmp_path / "hub" / "plumbgate", "plumbgate")
    (checkout / "demo").mkdir()
    (checkout / "demo" / "run.py").write_text("print('ran')\n")
    (checkout / "pyproject.toml").write_text('[project]\nname = "x"\nrequires-python = ">=99.1"\n')
    with pytest.raises(runner.RunnerError, match=r"needs Python 99\.1 or newer"):
        runner.run_action("plumbgate", "demo", root=tmp_path / "hub")
    with pytest.raises(runner.RunnerError, match=r"needs Python 99\.1"):
        runner.setup_venv("plumbgate", root=tmp_path / "hub")
    (checkout / "pyproject.toml").write_text('[project]\nname = "x"\nrequires-python = ">=3.0"\n')
    assert runner.run_action("plumbgate", "demo", root=tmp_path / "hub")["ok"]


# -- SU-03 (CLI): install defaults to the latest release tag ------------------------------

def test_cli_install_pins_the_latest_release(tagged_remote, monkeypatch, capsys):
    from tests.test_updater import _rel

    asked = []
    monkeypatch.setattr(updater, "fetch_latest_release", lambda repo: asked.append(repo) or _rel(repo, "v1.0.0"))
    assert cli.main(["--root", str(tagged_remote), "install", "plumbdoctor"]) == 0
    assert asked == ["plumbnote/plumbdoctor"] and "v1.0.0 at" in capsys.readouterr().out
    assert not (tagged_remote / "plumbdoctor" / "released.txt").exists()
    # Already installed: refused before any GitHub request.
    assert cli.main(["--root", str(tagged_remote), "install", "plumbdoctor"]) == 2 and len(asked) == 1


def test_update_all_exits_with_the_worst_failure(tmp_path, monkeypatch, capsys):
    root = tmp_path / "hub"
    make_checkout(root / "plumbdoctor", "plumbdoctor")

    def boom(*_a, **_k):
        raise InstallError("cannot reach the remote")

    monkeypatch.setattr(cli, "_update", boom)
    assert cli.main(["--root", str(root), "update", "--all", "--main"]) == 3   # runtime error
    assert "cannot reach the remote" in capsys.readouterr().err


# -- Pass 1 (overnight) hostile re-review --------------------------------------------------

def test_update_moves_a_pre_rename_origin_to_the_official_repo_before_fetching(tmp_path, monkeypatch):
    # The pre-rename account is no longer registered: a fetch must never go there.
    bare = _init_bare_remote(tmp_path, "plumbdoctor")
    monkeypatch.setattr(installer, "clone_url_for", lambda app: str(bare))
    root = tmp_path / "hub"
    installer.install("plumbdoctor", root)
    checkout = root / "plumbdoctor"
    _git(checkout, "remote", "set-url", "origin", f"https://github.com/{installer._PRE_RENAME_OWNER}/plumbdoctor.git")
    fetched_from = []
    real_run_git = installer._run_git

    def spy(path, args, timeout=30):
        if args[:1] == ["fetch"]:
            fetched_from.append(installer._try_git(path, ["remote", "get-url", "origin"]).stdout.strip())
        return real_run_git(path, args, timeout)

    monkeypatch.setattr(installer, "_run_git", spy)
    assert installer.update("plumbdoctor", root)["action"] == "up-to-date"   # fetched from `bare`, no network
    assert fetched_from == [str(bare)]
    url = subprocess.run(["git", "-C", str(checkout), "remote", "get-url", "origin"],
                         capture_output=True, text=True).stdout.strip()
    assert url == str(bare)


def test_health_flags_a_foreign_checkout_that_launch_would_refuse(tmp_path):
    make_checkout(tmp_path / "hub" / "plumbgate", "plumbgate", origin="https://example.invalid/x.git")
    health = runner.health("plumbgate", root=tmp_path / "hub")
    assert health["state"] == "error" and "not a checkout of the official repository" in health["reasons"]


def test_a_pre_rename_checkout_is_not_run_and_status_says_to_update(tmp_path):
    from plumbcenter.nextstep import next_step
    old = f"https://github.com/{installer._PRE_RENAME_OWNER}/plumbgate.git"
    make_checkout(tmp_path / "hub" / "plumbgate", "plumbgate", origin=old)
    health = runner.health("plumbgate", root=tmp_path / "hub")
    assert health["state"] == "error" and health["reasons"] == ["origin is the address from before the rename"]
    assert "plumbcenter update plumbgate" in next_step("plumbgate", True, health)["hint"]
    with pytest.raises(runner.RunnerError, match="plumbcenter update plumbgate"):
        runner.run_action("plumbgate", "demo", root=tmp_path / "hub")


def test_health_flags_a_python_older_than_the_app_needs(tmp_path):
    checkout = make_checkout(tmp_path / "hub" / "plumbgate", "plumbgate")
    (checkout / "pyproject.toml").write_text('[project]\nrequires-python = ">=9.99"\n')
    health = runner.health("plumbgate", root=tmp_path / "hub")
    assert health["state"] == "error" and any("needs Python 9.99" in r for r in health["reasons"])


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_dpapi_bare_id_dpapi_file_is_renamed_to_bin_and_a_rotated_key_leaves_no_old_file(tmp_path):
    from plumbcenter.providers import secrets

    backend = secrets.DpapiFileBackend(home=tmp_path)
    (tmp_path / "secrets").mkdir()
    old = tmp_path / "secrets" / "openai.dpapi"
    old.write_bytes(secrets._dpapi_protect(b"sk-old-0123456789abcdef"))
    assert backend.get("openai") == "sk-old-0123456789abcdef"
    assert (tmp_path / "secrets" / "openai.bin").is_file() and not old.exists()   # PlumbDoctor reads .bin only

    old.write_bytes(secrets._dpapi_protect(b"sk-stale-0123456789abcdef"))       # PlumbStudio reads .dpapi first
    backend.set("openai", "sk-rotated-0123456789abcdef")
    assert not old.exists() and backend.get("openai") == "sk-rotated-0123456789abcdef"


def test_a_newer_key_is_never_overwritten_by_a_legacy_one():
    from plumbcenter.providers.secrets import MemoryBackend
    from plumbcenter.providers.store import ProviderStore
    import tempfile

    backend = MemoryBackend()
    store = ProviderStore(home=tempfile.mkdtemp(), secrets=backend)
    backend.set("openai", "sk-new-0123456789abcdef")
    backend.set("provider.openai", "sk-old-0123456789abcdef")
    assert store.get_key("openai") == "sk-new-0123456789abcdef"
    assert backend.get("openai") == "sk-new-0123456789abcdef"


def test_stored_names_match_the_providers_contract_doc(tmp_path, monkeypatch):
    """What sibling apps read (docs/PROVIDERS-CONTRACT.md) is what PlumbCenter writes, before and
    after migrating a pre-1.2.0 entry. A fake keyring module: the real OS keyring is never touched."""
    import types
    from pathlib import Path

    from plumbcenter.providers import secrets
    from plumbcenter.providers.store import ProviderStore

    doc = (Path(__file__).resolve().parents[1] / "docs" / "PROVIDERS-CONTRACT.md").read_text(encoding="utf-8")
    doc = " ".join(doc.split())
    for phrase in ("service `plumbnote`", "username = the provider id", "`secrets/<id>.bin`",
                   "`provider.<id>` (keyring)", "`secrets/provider.<id>.dpapi`"):
        assert phrase in doc

    vault = {}
    fake = types.SimpleNamespace(
        get_password=lambda s, u: vault.get((s, u)),
        set_password=lambda s, u, p: vault.__setitem__((s, u), p),
        delete_password=lambda s, u: vault.pop((s, u), None))
    monkeypatch.setitem(sys.modules, "keyring", fake)
    store = ProviderStore(home=tmp_path, secrets=secrets.KeyringBackend())
    store.configure("openai", api_key="sk-contract-0123456789abcdef", enabled=True)
    vault[("plumbnote", "provider.groq")] = "gsk-legacy-0123456789abcdef"
    assert store.get_key("groq") == "gsk-legacy-0123456789abcdef"
    assert set(vault) == {("plumbnote", "openai"), ("plumbnote", "groq")}

    if sys.platform == "win32":
        store = ProviderStore(home=tmp_path, secrets=secrets.DpapiFileBackend(home=tmp_path))
        store.configure("openai", api_key="sk-contract-0123456789abcdef", enabled=True)
        (tmp_path / "secrets" / "provider.groq.dpapi").write_bytes(secrets._dpapi_protect(b"gsk-legacy-01234567"))
        assert store.get_key("groq") == "gsk-legacy-01234567"
        assert sorted(p.name for p in (tmp_path / "secrets").iterdir()) == ["groq.bin", "openai.bin"]
