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
    shutil.copyfile(Path(__file__).resolve().parent.parent / "LICENSE", out / "PlumbCenter-LICENSE.txt")
    count = 1
    notices = ["Third-party packages in the PlumbCenter build environment, with their declared licences.",
               "PySide6/Qt are used under LGPL-3.0; the PySide6 wheel does not ship the LGPL text itself,",
               "see https://www.gnu.org/licenses/lgpl-3.0.txt and https://www.qt.io/licensing/.", ""]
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
    (out / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(notices) + "\n", encoding="utf-8")
    print(f"copied {count} licence files to {out}")
    return 0 if count > 1 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
