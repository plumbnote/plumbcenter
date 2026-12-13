"""Copy PlumbCenter's LICENSE and the licence files of every installed distribution into
``<dest>`` (the frozen build bundles PySide6/Qt under LGPLv3, keyring, PyInstaller's
bootloader and their dependencies, and redistribution needs their notices).

shortcut: copies the licences of everything in the build environment (a superset of what is
bundled); narrow it to the bundled packages if the folder ever gets too large.
"""
import importlib.metadata as md
import shutil
import sys
from pathlib import Path

KEYWORDS = ("licen", "copying", "notice", "authors")


def main(dest: str) -> int:
    out = Path(dest)
    out.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).resolve().parent
    shutil.copyfile(here.parent / "LICENSE", out / "PlumbCenter-LICENSE.txt")
    # The PySide6 wheel ships no LGPL text; LGPL-3.0 builds on GPL-3.0, so both go in.
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        shutil.copyfile(here / "licenses" / name, out / name)
    count = 3
    try:
        pyside = md.version("PySide6-Essentials")
    except md.PackageNotFoundError:
        pyside = "6"
    notices = [
        "PlumbCenter is MIT-licensed (PlumbCenter-LICENSE.txt). It bundles third-party software:",
        "",
        f"Qt and PySide6 {pyside} (The Qt Company Ltd.) are used under the GNU Lesser General Public",
        "License v3.0 (LGPL-3.0): LGPL-3.0.txt, which builds on GPL-3.0.txt in this folder.",
        f"PySide6 source: https://code.qt.io/cgit/pyside/pyside-setup.git/ (tag v{pyside})",
        "Qt source: https://download.qt.io/official_releases/qt/",
        "The Qt and PySide6 libraries are separate files in this bundle (_internal/PySide6); you may",
        "replace them with your own build of the same version.",
        "",
        "Every package in the build environment, with its declared licence:", ""]
    for dist in sorted(md.distributions(), key=lambda d: (d.metadata["Name"] or "").lower()):
        name = dist.metadata["Name"] or "unknown"
        declared = dist.metadata.get("License-Expression") or dist.metadata.get("License") or "not declared"
        notices.append(f"{name} {dist.version}: {declared.splitlines()[0] if declared.strip() else 'not declared'}")
        for f in dist.files or []:
            if any(k in f.name.lower() for k in KEYWORDS) and not f.name.endswith((".py", ".pyc")):
                src = Path(f.locate())
                if src.is_file():
                    shutil.copyfile(src, out / f"{name}-{f.name}")
                    count += 1
    (out / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(notices) + "\n", encoding="utf-8")
    print(f"copied {count} licence files to {out}")
    return 0 if count > 3 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
