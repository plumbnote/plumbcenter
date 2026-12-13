"""Cards keep their full size at 150% display scale, also after a refresh (1.3.1 squashed every card).

Qt reads QT_SCALE_FACTOR once per QApplication, so the check runs in its own process.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

_CHECK = textwrap.dedent("""
    import os, sys, tempfile, time
    from pathlib import Path
    from PySide6.QtCore import QSettings, QThreadPool
    from PySide6.QtWidgets import QPushButton
    from plumbcenter.discovery import AppStatus
    from plumbcenter.gui.app import create_application
    from plumbcenter.gui.mainwindow import MainWindow
    from plumbcenter.registry import REGISTRY

    app = create_application(["layout-check"])
    ws = Path(tempfile.mkdtemp())
    settings = QSettings(str(ws / "s.ini"), QSettings.Format.IniFormat)
    settings.setValue("workspace/root", str(ws))
    win = MainWindow(settings=settings)
    win.resize(1422, 880)   # a 2133 px wide screen at 150%
    win.show()

    def pump(seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            QThreadPool.globalInstance().waitForDone(20)

    pump(2)
    page = win.apps_page
    page._proc_timer.stop()
    # Every card in its fullest state: installed, version badge, Add to Start menu, Next hint.
    for spec in REGISTRY:
        st = AppStatus(spec.id, spec.name, spec.tagline, spec.stage, spec.repo, spec.web_url, True,
                       str(ws / spec.id), "1.3.1", "main", "abc1234", False, [], start_menu=False)
        page._statuses[spec.id] = st
        page._cards[spec.id].update_state(st, next_hint="1.3.2 is available. Click Update.")
    for _ in range(3):   # a refresh relays out with the same cards: the 1.3.1 bug
        page._relayout_cards()
        pump(0.3)
    win.resize(1900, 1000)   # maximised: cards must follow
    pump(0.5)
    page._relayout_cards()
    pump(0.5)

    problems = []
    for card in page._cards.values():
        if card.width() < card.minimumSizeHint().width() or card.height() < card.minimumSizeHint().height():
            problems.append(f"{card.spec.id}: card {card.size().toTuple()} < min {card.minimumSizeHint().toTuple()}")
        if card.name_label.height() < card.name_label.sizeHint().height():
            problems.append(f"{card.spec.id}: title {card.name_label.height()} < {card.name_label.sizeHint().height()}")
        for btn in card.findChildren(QPushButton):
            if btn.isVisibleTo(card) and btn.width() < btn.sizeHint().width():
                problems.append(f"{card.spec.id}: button {btn.text()!r} {btn.width()} < {btn.sizeHint().width()}")
    if page.grid_layout.count() < len(REGISTRY):
        problems.append(f"only {page.grid_layout.count()} cards in the grid")
    if page._cards[REGISTRY[0].id].width() < 700:
        problems.append(f"cards did not widen: {page._cards[REGISTRY[0].id].width()}")
    print("\\n".join(problems) or "OK")
    sys.exit(1 if problems else 0)
""")


def test_cards_are_not_squashed_at_150_percent(tmp_path):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": "1.5",
           "PLUMBNOTE_HOME": str(tmp_path / "home"), "PLUMBNOTE_NO_UPDATE_CHECK": "1",
           "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    res = subprocess.run([sys.executable, "-c", _CHECK], cwd=str(tmp_path), env=env,
                         capture_output=True, text=True, timeout=180)
    assert res.returncode == 0, res.stdout + res.stderr
