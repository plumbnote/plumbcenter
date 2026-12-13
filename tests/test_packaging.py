"""Release packaging: the MSIX manifest, the licence bundle and the exe's CLI entry points."""
import json
import runpy
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))
import collect_licenses  # noqa: E402
import make_msix  # noqa: E402

NS = {"m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
      "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
      "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"}


def test_msix_manifest_defaults_version_and_full_trust():
    from plumbcenter import __version__
    root = ET.fromstring(make_msix.render_manifest(make_msix.package_version(), env={}))
    ident = root.find("m:Identity", NS)
    assert (ident.get("Name"), ident.get("Publisher")) == ("Plumbnote.PlumbCenter", "CN=Plumbnote")
    assert ident.get("Version") == f"{__version__}.0"
    assert root.find("m:Properties/m:PublisherDisplayName", NS).text == "Plumbnote"
    app = root.find("m:Applications/m:Application", NS)
    assert (app.get("Executable"), app.get("EntryPoint")) == ("PlumbCenter.exe", "Windows.FullTrustApplication")
    assert root.find("m:Capabilities/rescap:Capability", NS).get("Name") == "runFullTrust"
    for logo in (root.find("m:Properties/m:Logo", NS).text,
                 app.find("uap:VisualElements", NS).get("Square150x150Logo"),
                 app.find("uap:VisualElements", NS).get("Square44x44Logo")):
        assert (make_msix.MSIX / logo.replace("\\", "/")).is_file(), logo


def test_msix_manifest_takes_partner_center_values_escaped():
    env = {"MSIX_IDENTITY_NAME": "12345Plumbnote.PlumbCenter",
           "MSIX_PUBLISHER": 'CN=ABCD-1234, O="Plumb & Co"', "MSIX_PUBLISHER_DISPLAY_NAME": "Plumb & Co"}
    root = ET.fromstring(make_msix.render_manifest("1.2.0", env=env))
    assert root.find("m:Identity", NS).get("Publisher") == env["MSIX_PUBLISHER"]
    assert root.find("m:Identity", NS).get("Name") == "12345Plumbnote.PlumbCenter"
    assert root.find("m:Properties/m:PublisherDisplayName", NS).text == "Plumb & Co"


@pytest.mark.parametrize("name,size", [("StoreLogo", 50), ("Square44x44Logo", 44), ("Square150x150Logo", 150)])
def test_msix_logos_have_the_store_sizes(name, size):
    head = (make_msix.MSIX / "Assets" / f"{name}.png").read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", head[16:24]) == (size, size)


def test_msix_needs_the_built_exe(tmp_path, monkeypatch):
    monkeypatch.setattr(make_msix, "ROOT", tmp_path)
    monkeypatch.setattr(make_msix, "package_version", lambda: "1.2.0")
    with pytest.raises(SystemExit, match="run packaging/build.ps1 first"):
        make_msix.main()


def test_bundle_ships_the_lgpl_text_and_third_party_notices(tmp_path):
    assert collect_licenses.main(str(tmp_path)) == 0
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in (tmp_path / "LGPL-3.0.txt").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in (tmp_path / "GPL-3.0.txt").read_text(encoding="utf-8")
    notices = (tmp_path / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    assert "PySide6" in notices and "LGPL-3.0" in notices and "https://code.qt.io/" in notices


def test_exe_entry_runs_cli_commands_instead_of_the_window(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["PlumbCenter.exe", "skill", "path"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(ROOT / "packaging" / "launch_gui.py"), run_name="__main__")
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip().endswith("SKILL.md")


def test_frozen_exe_registers_itself_as_the_mcp_server(monkeypatch, capsys):
    from plumbcenter import mcp
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\PlumbCenter\PlumbCenter.exe")
    assert mcp.setup("vscode", True, False) == 0
    servers = json.loads(capsys.readouterr().out)["servers"]
    assert servers["plumbcenter"]["command"].endswith("PlumbCenter.exe")
    assert servers["plumbcenter"]["args"] == ["mcp"]
