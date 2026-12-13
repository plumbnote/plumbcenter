"""Cards keep their full size at 150% display scale from the first frame (1.3.1 and 1.3.2 squashed them).

Qt reads QT_SCALE_FACTOR once per QApplication, so the check runs in its own process.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

_CHECK = textwrap.dedent("""
    import os, sys, tempfile, time
    from pathlib import Path
    from PySide6.QtCore import QSettings, QThreadPool
    from PySide6.QtWidgets import QPushButton
    from plumbcenter import discovery, runner
    from plumbcenter.discovery import AppStatus
    from plumbcenter.registry import REGISTRY

    ws = Path(tempfile.mkdtemp())
    # Every app installed; Scout and Bridge still offer "Add to Start menu" (the most buttons), and
    # Scout is running (Stop as well): the 1.3.2 re-test at the default window size.
    discovery.scan = lambda root=None: [
        AppStatus(s.id, s.name, s.tagline, s.stage, s.repo, s.web_url, True, str(ws / s.id), "1.3.1", "main",
                  "abc1234", False, [], start_menu=s.id not in ("plumbscout", "plumbbridge"))
        for s in REGISTRY]
    runner.status = lambda: [{"app": "plumbscout", "action": "app", "pid": 4242, "url": None}]

    from plumbcenter.gui.app import create_application
    from plumbcenter.gui.mainwindow import MainWindow
    app = create_application(["layout-check"])
    settings = QSettings(str(ws / "s.ini"), QSettings.Format.IniFormat)
    settings.setValue("workspace/root", str(ws))
    win = MainWindow(settings=settings)
    win.resize(int(os.environ["CHECK_WIDTH"]), 797)
    win.show()   # the startup path only: no extra relayout, no Refresh, no maximise

    def pump(seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            QThreadPool.globalInstance().waitForDone(20)

    page = win.apps_page
    end = time.time() + 30   # the startup refresh (scan, then every card restyled) must have landed
    while (page._refresh_in_flight or len(page._statuses) < len(REGISTRY)) and time.time() < end:
        pump(0.1)
    pump(1)   # and the layout passes after it, with no resize
    problems = []
    if page._refresh_in_flight or len(page._statuses) < len(REGISTRY):
        problems.append("the startup refresh never finished")
    if page._cards["plumbscout"].running_badge.isHidden():
        problems.append("Scout is not shown as running")
    for card in page._cards.values():
        if card.height() < card.minimumSizeHint().height():
            problems.append(f"{card.spec.id}: card height {card.height()} < {card.minimumSizeHint().height()}")
        if card.name_label.height() < card.name_label.sizeHint().height():
            problems.append(f"{card.spec.id}: title {card.name_label.height()} < {card.name_label.sizeHint().height()}")
        for btn in card.findChildren(QPushButton):
            if btn.isVisibleTo(card) and btn.width() < btn.sizeHint().width():
                problems.append(f"{card.spec.id}: button {btn.text()!r} {btn.width()} < {btn.sizeHint().width()}")
    if page.grid_layout.count() < len(REGISTRY):
        problems.append(f"only {page.grid_layout.count()} cards in the grid")
    print("\\n".join(problems) or "OK")
    sys.exit(1 if problems else 0)
""")


@pytest.mark.parametrize("width", [1195, 1422, 1900])   # 1195: the default window on the founder's PC
def test_cards_are_not_squashed_at_150_percent(tmp_path, width):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": "1.5", "CHECK_WIDTH": str(width),
           "PLUMBNOTE_HOME": str(tmp_path / "home"), "PLUMBNOTE_NO_UPDATE_CHECK": "1",
           "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    res = subprocess.run([sys.executable, "-c", _CHECK], cwd=str(tmp_path), env=env,
                         capture_output=True, text=True, timeout=180)
    assert res.returncode == 0, res.stdout + res.stderr
