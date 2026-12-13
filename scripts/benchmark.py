"""Time PlumbCenter's CLI and MCP server from a cold process, and print a Markdown table (docs/BENCHMARK.md).

Run:  python scripts/benchmark.py [--runs 10]
Each case starts a new `python -m plumbcenter ...` process, as a user or an AI client does, and measures
wall-clock time until it exits (or, for MCP, until the reply to `tools/list` arrives). The first run of
each case is a warm-up and is not counted. Apps and settings go to a temporary folder unless
PLUMBCENTER_HOME is set; `check` cases run only when plumbscout is installed there. No network.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MCP_INPUT = "".join(json.dumps(m) + "\n" for m in (
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
))


def timed(argv, env, stdin=None) -> float:
    start = time.perf_counter()
    out = subprocess.run(argv, env=env, input=stdin, capture_output=True, text=True, timeout=600)
    took = time.perf_counter() - start
    if out.returncode not in (0, 1):
        raise SystemExit(f"{argv} exited {out.returncode}: {out.stderr.strip()}")
    return took


def machine() -> str:
    cpu = platform.processor() or "unknown CPU"
    if os.name == "nt":
        try:
            cpu = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "(Get-CimInstance Win32_Processor).Name"], capture_output=True, text=True,
                                 timeout=30).stdout.strip() or cpu
        except OSError:
            pass
    return f"{platform.system()} {platform.release()} ({platform.version()}), {cpu}, Python {platform.python_version()}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=10, help="counted runs per case (default 10)")
    args = ap.parse_args()
    from plumbcenter import __version__
    from plumbcenter.discovery import find_checkout
    from plumbcenter.registry import get_app

    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "PLUMBNOTE_HOME": str(Path(tmp) / "home"), "PLUMBNOTE_NO_UPDATE_CHECK": "1"}
        env.setdefault("PLUMBCENTER_HOME", str(Path(tmp) / "apps"))
        py = [sys.executable, "-m", "plumbcenter"]
        cases = [("plumbcenter --version", py + ["--version"], None, args.runs),
                 ("plumbcenter status", py + ["status"], None, args.runs),
                 ("plumbcenter guide", py + ["guide"], None, args.runs),
                 ("MCP: start, initialize, tools/list, resources/list", py + ["mcp"], MCP_INPUT, args.runs)]
        if find_checkout(get_app("plumbscout"), Path(env["PLUMBCENTER_HOME"])):
            cases += [("plumbcenter check plumbscout", py + ["check", "plumbscout"], None, args.runs),
                      ("plumbcenter check plumbscout --demo (runs the app)", py + ["check", "plumbscout", "--demo"],
                       None, max(3, args.runs // 3))]
        print(f"PlumbCenter {__version__} on {machine()}. {time.strftime('%Y-%m-%d')}.\n")
        print("| Case | Runs | Median | Min | Max |\n|---|---:|---:|---:|---:|")
        for name, argv, stdin, runs in cases:
            timed(argv, env, stdin)   # warm-up: disk cache, .pyc files
            samples = [timed(argv, env, stdin) for _ in range(runs)]
            print(f"| `{name}` | {runs} | {statistics.median(samples) * 1000:.0f} ms | "
                  f"{min(samples) * 1000:.0f} ms | {max(samples) * 1000:.0f} ms |", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
