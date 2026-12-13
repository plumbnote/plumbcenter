"""Install PlumbScout into a throwaway folder, run its demo through `plumbcenter check`, write all four reports.

Run:  python examples/check-report/run.py [OUT_DIR]
Needs git, network access to github.com and PyPI, and PlumbCenter in this Python. Takes a minute or two.
Leaves your real ~/.plumbnote alone: apps and settings go to a temporary folder that is deleted afterwards.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def plumbcenter(*args, env):
    print("$ plumbcenter " + " ".join(args), flush=True)
    return subprocess.run([sys.executable, "-m", "plumbcenter", *args], env=env).returncode


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "check-report-out").resolve()
    with tempfile.TemporaryDirectory(prefix="plumbcenter-example-") as tmp:
        env = {**os.environ, "PLUMBCENTER_HOME": str(Path(tmp) / "apps"), "PLUMBNOTE_HOME": str(Path(tmp) / "home")}
        if plumbcenter("install", "plumbscout", env=env) or plumbcenter("setup", "plumbscout", env=env):
            return 3
        code = plumbcenter("check", "plumbscout", "--demo", "--out", str(out / "report.html"),
                           "--out", str(out / "report.json"), "--out", str(out / "junit.xml"),
                           "--out", str(out / "report.md"), env=env)
    print(f"reports in {out} (exit {code})")
    return code


if __name__ == "__main__":
    sys.exit(main())
