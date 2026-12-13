"""Shared pytest setup: give git a committer identity so tests that build
throwaway repos work on CI runners that have no global git config."""
import gc
import os
import sys

for _k, _v in (
    ("GIT_AUTHOR_NAME", "PlumbCenter Tests"),
    ("GIT_AUTHOR_EMAIL", "tests@example.invalid"),
    ("GIT_COMMITTER_NAME", "PlumbCenter Tests"),
    ("GIT_COMMITTER_EMAIL", "tests@example.invalid"),
    ("GIT_CONFIG_NOSYSTEM", "1"),
):
    os.environ.setdefault(_k, _v)


import pytest


@pytest.fixture(autouse=True)
def _isolated_plumbnote_home(tmp_path_factory, monkeypatch):
    """Never let a test touch the developer's real ~/.plumbnote, hub root or OS keyring."""
    home = tmp_path_factory.mktemp("plumbnote_home_default")   # outside the test's own tmp_path
    state = tmp_path_factory.mktemp("plumbcenter_state_default")
    monkeypatch.setenv("PLUMBNOTE_HOME", str(home))
    monkeypatch.setenv("PLUMBCENTER_STATE", str(state))
    monkeypatch.delenv("PLUMBCENTER_HOME", raising=False)   # a developer's hub root must not leak in
    # ...nor the real OS keyring (Windows Credential Manager): a bare ProviderStore() gets memory.
    from plumbcenter.providers import secrets, store
    monkeypatch.setattr(store, "default_backend", secrets.MemoryBackend)
    # ...nor apps installed on the developer's machine (a test must never launch the real PlumbGate).
    from plumbcenter import discovery
    monkeypatch.setattr(discovery, "find_installed", lambda app: None)
    # ...nor the real Start Menu, uv/pipx tool folders or Apps & features entries.
    from plumbcenter import outside, shortcuts
    start_menu = tmp_path_factory.mktemp("start_menu")
    monkeypatch.setattr(shortcuts, "programs_dir", lambda: start_menu)
    monkeypatch.setattr(outside, "_tool_roots", lambda app: [])
    monkeypatch.setattr(outside, "_registry_version", lambda name: None)
    # ...nor open real Explorer or browser windows on the developer's desktop ("Open folder", downloads).
    import os
    import webbrowser
    if hasattr(os, "startfile"):
        monkeypatch.setattr(os, "startfile", lambda *a, **k: None)
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: True)
    # ...nor read the developer's GitHub token (`gh auth token`) or reuse cached release answers.
    from plumbcenter import updater
    monkeypatch.setattr(updater, "_TOKEN", None)
    monkeypatch.setattr(updater, "RELEASE_CACHE_TTL", 0)


_EXIT_STATUS = 0


def pytest_sessionfinish(session, exitstatus):
    global _EXIT_STATUS
    _EXIT_STATUS = int(exitstatus)
    gc.collect()


def pytest_unconfigure(config):
    """Skip Python's finalizer on POSIX, where PySide6 aborts on exit.

    PySide6 6.12 on Linux can abort the process with
    ``Fatal Python error: bool_dealloc`` while Python tears down Qt objects
    that sit in reference cycles, turning a fully green run into exit 134.
    The report is already written here, so exit with pytest's own status.
    Windows finalizes cleanly, so it keeps the normal path.
    """
    if os.name == "nt":
        return
    try:
        from PySide6.QtCore import QThreadPool

        QThreadPool.globalInstance().waitForDone(10000)
    except Exception:  # noqa: BLE001 - teardown must never turn a green run red
        pass
    gc.collect()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (AttributeError, ValueError):
            pass
    os._exit(_EXIT_STATUS)
