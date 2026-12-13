"""Measure PlumbCenter time-to-first-window (Windows only). See docs/PERFORMANCE_AUDIT.md.

    python scripts/measure_startup.py src <repo_root> <runs>
    python scripts/measure_startup.py exe <path\\to\\PlumbCenter.exe> <runs>

Set PYTHONPATH to a plumbnote-common checkout's src folder if it is not installed.

Source mode: the child patches MainWindow.show to record the moment the first frame has been
painted (processEvents after show), then quits. Settings go to a temp INI and a temp PLUMBNOTE_HOME,
so the user's real QSettings and settings.json are never written.
Exe mode: polls EnumWindows for a visible top-level window titled PlumbCenter (`--smoke-test`).
Run 1 is reported separately (first launch after the .pyc caches were removed in src mode).
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

CHILD = r'''
import os, sys, time, json
t_enter = time.time()
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QSettings
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, os.environ["PROBE_INI"])
t0 = time.time()
import plumbcenter.gui.app as appmod
from plumbcenter.gui import mainwindow
t_import = time.time()
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
orig_show = mainwindow.MainWindow.show
marks = {}
def show(self):
    marks.setdefault("ctor_done", time.time())
    orig_show(self)
    if "painted" not in marks:
        QApplication.processEvents()
        marks["painted"] = time.time()
        print(json.dumps({"enter": t_enter, "import_done": t_import, **marks}), flush=True)
        QTimer.singleShot(0, QApplication.instance().quit)
mainwindow.MainWindow.show = show
appmod.MainWindow = mainwindow.MainWindow
sys.exit(appmod.main(["probe", "--smoke-test"]))
'''


def clear_pyc(root: Path) -> None:
    for d in root.rglob("__pycache__"):
        shutil.rmtree(d, ignore_errors=True)


def run_src(root: Path, runs: int):
    tmp = Path(tempfile.mkdtemp(prefix="pnprobe-"))
    env = dict(os.environ, PLUMBNOTE_HOME=str(tmp / "home"), PLUMBCENTER_STATE=str(tmp / "state"),
               PROBE_INI=str(tmp / "ini"))
    env.pop("QT_QPA_PLATFORM", None)
    script = tmp / "child.py"
    script.write_text(CHILD)
    clear_pyc(root / "plumbcenter")
    out = []
    for _ in range(runs):
        t_spawn = time.time()
        p = subprocess.run([sys.executable, str(script), str(root)], env=env, capture_output=True, text=True,
                           timeout=60)
        line = [l for l in p.stdout.splitlines() if l.startswith("{")]
        if not line:
            print("child failed:", p.stderr[-2000:]); continue
        m = json.loads(line[-1])
        out.append({
            "interp_ms": (m["enter"] - t_spawn) * 1000,
            "import_ms": (m["import_done"] - m["enter"]) * 1000,
            "build_ms": (m["ctor_done"] - m["import_done"]) * 1000,
            "first_paint_ms": (m["painted"] - t_spawn) * 1000,
        })
    shutil.rmtree(tmp, ignore_errors=True)
    return out


user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def has_window(pid: int) -> bool:
    found = []

    def cb(hwnd, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        buf = ctypes.create_unicode_buffer(256); user32.GetWindowTextW(hwnd, buf, 256)
        if (p.value == pid or 'PlumbCenter' in buf.value) and user32.IsWindowVisible(hwnd) and 'PlumbCenter' in buf.value:
            found.append(hwnd)
            return False
        return True
    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return bool(found)


def run_exe(exe: Path, runs: int):
    # The exe's QSettings (window geometry) still go to the real registry key.
    env = dict(os.environ, PLUMBNOTE_HOME=tempfile.mkdtemp(prefix="pnprobe-"))
    out = []
    for _ in range(runs):
        t = time.perf_counter()
        p = subprocess.Popen([str(exe), "--smoke-test"], env=env)
        ms = None
        while p.poll() is None and time.perf_counter() - t < 60:
            if has_window(p.pid):
                ms = (time.perf_counter() - t) * 1000
                break
            time.sleep(0.005)
        p.wait(timeout=60)
        out.append({"window_ms": ms})
        time.sleep(0.5)
    return out


def summarise(rows):
    keys = rows[0].keys()
    first = rows[0]
    rest = rows[1:] or rows
    return {
        "first_run": {k: round(first[k]) for k in keys if first[k] is not None},
        "warm_median": {k: round(statistics.median(r[k] for r in rest if r[k] is not None)) for k in keys},
        "warm_min": {k: round(min(r[k] for r in rest if r[k] is not None)) for k in keys},
        "runs": len(rows),
    }


if __name__ == "__main__":
    mode, target, runs = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
    rows = run_src(target, runs) if mode == "src" else run_exe(target, runs)
    print(json.dumps(summarise(rows), indent=1))
