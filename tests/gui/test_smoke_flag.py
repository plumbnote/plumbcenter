from plumbcenter.gui import app as gui_app
from plumbcenter.providers.secrets import MemoryBackend
from plumbcenter.providers.store import ProviderStore


def test_smoke_flag_shows_window_and_exits_zero(qapp):
    assert gui_app.main(["plumbcenter", "--smoke-test"]) == 0


class _NoLoopApp:
    """Stands in for QApplication so main() wires the window without an event loop."""

    def exec(self) -> int:
        return 0

    def processEvents(self) -> None:
        pass

    def quit(self) -> None:
        pass


def test_main_passes_the_initialized_provider_store_to_the_window(qapp, tmp_path, monkeypatch):
    """Diagnostics must get the same store the pages use, or it cannot scrub keys."""
    store = ProviderStore(home=tmp_path / "home", secrets=MemoryBackend())
    captured = {}

    monkeypatch.setattr(gui_app, "_default_provider_store", lambda: store)
    monkeypatch.setattr(gui_app, "create_application", lambda argv=None: _NoLoopApp())

    real_window = gui_app.MainWindow

    class _SpyWindow(real_window):
        def __init__(self, *args, **kwargs):
            captured.update(kwargs)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(gui_app, "MainWindow", _SpyWindow)

    assert gui_app.main(["plumbcenter", "--smoke-test"]) == 0
    assert captured.get("provider_store") is store


def test_minimized_and_check_updates_flags(qapp, monkeypatch):
    calls = []
    checked = []

    class _FakeWindow:
        """No real MainWindow: this test only checks how flags are wired."""

        def __init__(self, *args, **kwargs):
            self.updates_page = type("_Page", (), {"check": staticmethod(lambda: checked.append(True))})()

        def showMinimized(self):  # noqa: N802
            calls.append("minimized")

        def show(self):
            calls.append("show")

        def enable_tray(self):
            calls.append("tray")
            return True

        def close(self):
            calls.append("close")

        def deleteLater(self):
            calls.append("delete")

    class _FakeTimer:
        @staticmethod
        def singleShot(ms, fn):
            calls.append(("timer", ms, fn))

    monkeypatch.setattr(gui_app, "create_application", lambda argv=None: _NoLoopApp())
    monkeypatch.setattr(gui_app, "_default_provider_store", lambda: None)
    monkeypatch.setattr(gui_app, "MainWindow", _FakeWindow)
    monkeypatch.setattr(gui_app, "QTimer", _FakeTimer)

    assert gui_app.main(["plumbcenter", "--minimized", "--check-updates"]) == 0
    assert "minimized" in calls and "tray" in calls and "show" not in calls
    scheduled = [c for c in calls if c[0] == "timer" and c[1] == 0]
    assert scheduled and callable(scheduled[0][2])
    scheduled[0][2]()
    assert checked == [True]
