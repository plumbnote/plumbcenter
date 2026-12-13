"""Wrap the PyInstaller folder dist/PlumbCenter (packaging/build.ps1) into an unsigned
dist/PlumbCenter-<version>.msix for Microsoft Store submission (docs/MICROSOFT_STORE.md).

An unsigned MSIX cannot be installed directly: the Store signs it. Identity values come from the
MSIX_IDENTITY_NAME, MSIX_PUBLISHER and MSIX_PUBLISHER_DISPLAY_NAME environment variables (the
Partner Center values), with placeholders as defaults.
"""
import glob
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
MSIX = ROOT / "packaging" / "msix"
DEFAULTS = {"MSIX_IDENTITY_NAME": "Plumbnote.PlumbCenter", "MSIX_PUBLISHER": "CN=Plumbnote",
            "MSIX_PUBLISHER_DISPLAY_NAME": "Plumbnote"}


def package_version() -> str:
    text = (ROOT / "plumbcenter" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"(\d+\.\d+\.\d+)"', text).group(1)


def render_manifest(version: str, env=os.environ) -> str:
    """The manifest with identity values (XML-escaped) and the four-part MSIX version filled in."""
    text = (MSIX / "AppxManifest.xml").read_text(encoding="utf-8").replace("{VERSION}", f"{version}.0")
    for key, default in DEFAULTS.items():
        text = text.replace("{" + key + "}", escape(env.get(key) or default, {'"': "&quot;"}))
    return text


def find_makeappx() -> str:
    found = shutil.which("makeappx")
    hits = sorted(glob.glob(r"C:\Program Files (x86)\Windows Kits\10\bin\10.*\x64\makeappx.exe"))
    if not (found or hits):
        raise SystemExit("makeappx.exe not found: install the Windows SDK")
    return found or hits[-1]


def main() -> int:
    version = package_version()
    app = ROOT / "dist" / "PlumbCenter"
    if not (app / "PlumbCenter.exe").is_file():
        raise SystemExit(f"{app / 'PlumbCenter.exe'} not found: run packaging/build.ps1 first")
    stage = ROOT / "dist" / "msix"
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(app, stage)
    shutil.copytree(MSIX / "Assets", stage / "Assets")
    (stage / "AppxManifest.xml").write_text(render_manifest(version), encoding="utf-8")
    out = ROOT / "dist" / f"PlumbCenter-{version}.msix"
    subprocess.run([find_makeappx(), "pack", "/o", "/d", str(stage), "/p", str(out)], check=True)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
