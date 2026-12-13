"""Application entrypoint for PlumbCenter native PySide6 desktop hub."""

from __future__ import annotations

import gc
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from plumbnote_common.qt import load_fonts

from .icons import make_brand_icon
from .mainwindow import MainWindow


def _ensure_offscreen_fonts() -> None:
    """Register system TTF fonts when running under Qt offscreen platform on Windows."""
    if os.name != "nt" or os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
        return
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if not fonts_dir.is_dir():
        return
    for name in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "consola.ttf"):
        p = fonts_dir / name
        if p.is_file():
            QFontDatabase.addApplicationFont(str(p))


def create_application(argv: Optional[Sequence[str]] = None) -> QApplication:
    """Create or reuse the QApplication with HiDPI and Plumbnote org metadata."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv) if argv is not None else sys.argv)
    _ensure_offscreen_fonts()
    load_fonts()   # bundled Inter + JetBrains Mono (OFL), so every OS renders the same type
    app.setOrganizationName("Plumbnote")
    app.setApplicationName("PlumbCenter")
    app.setApplicationDisplayName("PlumbCenter")
    app.setWindowIcon(make_brand_icon())
    return app


def _default_provider_store():
    """The one store the whole window shares; diagnostics needs it to scrub keys."""
    try:
        from ..providers.store import ProviderStore

        return ProviderStore()
    except Exception:  # noqa: BLE001 - a broken keyring must not block startup
        return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Launch the PlumbCenter desktop hub."""
    args = list(argv) if argv is not None else list(sys.argv)
    smoke = "--smoke-test" in args
    minimized = "--minimized" in args
    check_updates = "--check-updates" in args
    qt_args = [a for a in args if a not in ("--smoke-test", "--minimized", "--check-updates")]
    app = create_application(qt_args)
    settings = QSettings("Plumbnote", "PlumbCenter")
    store = _default_provider_store()
    window = MainWindow(settings=settings, provider_store=store)
    if minimized:
        window.showMinimized()
    else:
        window.show()
    if not smoke:
        window.enable_tray()   # no-op where the OS has no system tray
        if check_updates:
            QTimer.singleShot(0, window.updates_page.check)
        from .. import selfupdate
        from .pages.updates import report_hub_update
        QTimer.singleShot(0, lambda: report_hub_update(window.toast, selfupdate.take_update_result()))
        if not minimized:
            from .guide_dialog import show_guide_on_first_run
            QTimer.singleShot(300, lambda: show_guide_on_first_run(window, settings))
    if store is not None:
        # Pick the key backend off the UI thread once the window is up (keyring's probe is slow).
        from .tasks import run_in_background
        QTimer.singleShot(0, lambda: run_in_background(lambda: store.secrets))
    if smoke:  # launch check used by packaging/smoke_exe.ps1: show, then exit 0
        window.show()
        QTimer.singleShot(1500, app.quit)
    code = app.exec()
    # Tear Qt down while the interpreter is fully alive. Widgets and actions
    # form Python reference cycles; if those survive to interpreter
    # finalization, PySide6 can abort on exit (exit code 134) instead of
    # shutting down cleanly.
    window.close()
    window.deleteLater()
    app.processEvents()
    gc.collect()
    return code


if __name__ == "__main__":
    sys.exit(main())
