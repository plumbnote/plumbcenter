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
