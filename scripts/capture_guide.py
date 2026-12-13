"""Screenshots of the `?` guide (dialog + the window behind it), offscreen, no personal data.

    QT_QPA_PLATFORM=offscreen python scripts/capture_guide.py OUT_DIR [--root CHECKOUT]

--root imports PlumbCenter from another checkout (used for the "before" shots in docs/design/before).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PLUMBNOTE_NO_UPDATE_CHECK"] = "1"   # the Updates tour step must not hit the network


def _pump(app, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()
    sys.path.insert(0, args.root)

    home = Path(tempfile.mkdtemp(prefix="pn-"))
    # Neutral path: the status bar shows the workspace, and no user name may appear in an image.
    workspace = Path("C:/plumbnote-demo/guide-workspace" if os.name == "nt" else "/tmp/plumbnote-demo/guide-workspace")
    workspace.mkdir(parents=True, exist_ok=True)
    os.environ["PLUMBNOTE_HOME"] = str(home)
    os.environ["PLUMBCENTER_STATE"] = str(home / "state")

    from PySide6.QtCore import QSettings
    from plumbcenter.gui.app import create_application
    from plumbcenter.gui.guide_dialog import open_guide
    from plumbcenter.gui.mainwindow import MainWindow
    from plumbcenter.providers.secrets import MemoryBackend
    from plumbcenter.providers.store import ProviderStore

    app = create_application(["capture"])
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for theme in ("dark", "light"):
        settings = QSettings(str(home / f"{theme}.ini"), QSettings.Format.IniFormat)
        settings.setValue("workspace/root", str(workspace))
        settings.setValue("ui/theme", theme)
        win = MainWindow(settings=settings, provider_store=ProviderStore(home=home, secrets=MemoryBackend()))
        win.resize(1280, 800)
        win.show()
        _pump(app, 1.5)
        dlg = open_guide(win)
        dlg.show_step(1)   # a step with a terminal command
        _pump(app, 1.0)
        dlg.grab().save(str(out / f"guide-{theme}.png"))
        win.grab().save(str(out / f"guide-window-{theme}.png"))
        dlg.close()
        win.close()
    shutil.rmtree(home, ignore_errors=True)
    shutil.rmtree(workspace, ignore_errors=True)
    print("wrote guide screenshots to", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
