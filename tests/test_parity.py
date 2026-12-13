"""The PlumbCheck-parity pieces: check reports, guide, update-check opt-out, MCP resources/prompts,
packaging of docs and examples, and the files the Action, plugin and registry rely on."""
import json
import os
import re
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from plumbcenter import __version__, check, cli, discovery, guide, mcp, shared_settings, updater

ROOT = Path(__file__).resolve().parents[1]


# ---- check + reports --------------------------------------------------------------------------

def _rows(*states):
    return [{"app": app, "installed": state != "not-installed", "running": False, "update": None,
             "state": state, "reason": state, "command": f"plumbcenter fix {app}", "hint": None}
            for app, state in states]


@pytest.fixture
def fake_status(monkeypatch):
    def install(*states, demo_ok=True):
        monkeypatch.setattr(mcp, "status_rows", lambda root=None, app_id=None: _rows(*states))
        from plumbcenter import runner
        monkeypatch.setattr(runner, "run_action", lambda app, action, root=None: {
            "ok": demo_ok, "exit_code": 0 if demo_ok else 4, "output": "demo <output> & more"})
    return install


def test_check_states_and_exit_codes(fake_status, capsys):
    fake_status(("plumbscout", "ready"), ("plumbgate", "needs-setup"), ("plumbcode", "not-installed"))
    report = check.run_check()
    assert [c["app"] for c in report["cases"]] == ["plumbscout", "plumbgate"]   # default: installed only
    assert report["summary"] == {"total": 2, "passed": 1, "failed": 1, "skipped": 0}
    assert cli.main(["check", "plumbscout"]) == 0
    assert cli.main(["check", "plumbcode"]) == 1
    assert cli.main(["check", "nope"]) == 2
    assert "unknown app: nope" in capsys.readouterr().err


def test_check_demo_runs_the_demo_and_fails_on_a_bad_exit(fake_status):
    fake_status(("plumbscout", "ready"), demo_ok=False)
    case = check.run_check(["plumbscout"], demo=True)["cases"][0]
    assert case["status"] == "failed" and case["action"] == "demo" and case["exit_code"] == 4
    assert case["fix"] == "plumbcenter run plumbscout demo" and "demo <output>" in case["output"]


def test_nothing_installed_is_a_usage_error(fake_status):
    fake_status(("plumbscout", "not-installed"))
    with pytest.raises(check.CheckError):
        check.run_check()


def test_every_report_format(fake_status, tmp_path):
    fake_status(("plumbscout", "ready"), ("plumbgate", "broken"))
    outs = [str(tmp_path / n) for n in ("r.json", "r.md", "r.html", "r.xml", "r.txt")]
    assert cli.main(["check", "plumbscout", "plumbgate", "--demo", "--format", "md"] +
                    [a for o in outs for a in ("--out", o)]) == 1
    data = json.loads(Path(outs[0]).read_text(encoding="utf-8"))
    schema = json.loads(mcp.schema_path().read_text(encoding="utf-8"))
    assert set(data) == set(schema["required"]) and set(data["cases"][0]) == set(schema["properties"]["cases"]["items"]["required"])
    assert data["summary"] == {"total": 2, "passed": 1, "failed": 1, "skipped": 0}
    assert "| plumbgate | **failed** |" in Path(outs[1]).read_text(encoding="utf-8")
    html = Path(outs[2]).read_text(encoding="utf-8")
    assert "demo &lt;output&gt; &amp; more" in html and "<output>" not in html   # escaped
    suite = ET.parse(outs[3]).getroot()
    assert suite.get("tests") == "2" and suite.get("failures") == "1"
    assert suite.find("testcase[@name='plumbgate']/failure") is not None
    assert "PlumbCenter check FAILED" in Path(outs[4]).read_text(encoding="utf-8")


def test_bad_out_extension_is_refused_before_anything_runs(fake_status, capsys):
    fake_status(("plumbscout", "ready"))
    assert cli.main(["check", "--out", "report.pdf"]) == 2
    assert "report format" in capsys.readouterr().err


# ---- guide ------------------------------------------------------------------------------------

def test_guide_cli_and_tour_ids(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "300")   # no wrapping inside a tour id
    assert cli.main(["guide"]) == 0
    out = capsys.readouterr().out
    assert all(t.title in out for t in guide.TOURS) and "press ?" in out
    assert cli.main(["guide", "providers", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == "providers"
    assert cli.main(["guide", "nope"]) == 2
    with pytest.raises(SystemExit):
        cli.main(["guide", "--help"])
    help_text = capsys.readouterr().out
    assert all(t.id in help_text for t in guide.TOURS)   # the help names every tour


def test_guide_steps_name_real_pages_and_commands():
    from plumbcenter.gui.mainwindow import NAV_ITEMS
    pages = {key for key, _label, _tip in NAV_ITEMS}
    for tour in guide.TOURS:
        for step in tour.steps:
            assert step.page in pages
            assert step.cli.startswith("plumbcenter ")
            words = step.cli.split()
            assert words[1] in {"status", "install", "setup", "run", "start", "stop", "ps", "logs", "providers",
                                "updates", "update", "check", "diagnostics"}


def test_guide_names_the_card_buttons_and_states_that_exist():
    """The tours name the card's main-button labels and the outside-install state: each must still exist,
    so a registry or card change that drops one fails here instead of leaving a stale tour."""
    from plumbcenter.registry import REGISTRY
    text = guide.as_text()
    serve_labels = {a.label for app in REGISTRY for a in app.actions if a.kind == "serve"}
    for label in ("Launch", "Open in terminal"):
        assert label in text and label in serve_labels, label
    card = (ROOT / "plumbcenter" / "gui" / "widgets" / "app_card.py").read_text(encoding="utf-8")
    assert "Installed outside PlumbCenter" in text and '"Installed outside PlumbCenter"' in card
    assert "Click Run" not in text and "or Run to" not in text   # the old button name


# ---- update-check opt-out -------------------------------------------------------------------

def test_update_checks_off_by_env_or_setting(monkeypatch, capsys):
    called = []
    fetch = lambda repo: called.append(repo)   # noqa: E731
    monkeypatch.setenv(updater.NO_UPDATE_CHECK_ENV, "1")
    with pytest.raises(updater.UpdaterError, match=updater.NO_UPDATE_CHECK_ENV):
        updater.check_updates(fetcher=fetch, statuses=[])
    assert "PLUMBNOTE_NO_UPDATE_CHECK" in discovery.self_status()["error"]
    monkeypatch.setenv(updater.NO_UPDATE_CHECK_ENV, "0")
    assert updater.checks_disabled() is None
    assert cli.main(["updates", "--disable"]) == 0
    assert shared_settings.read_settings()["update_check"] is False
    assert cli.main(["updates", "--refresh"]) == 2
    with pytest.raises(updater.UpdaterError, match="update_check"):
        updater.check_updates(fetcher=fetch, statuses=[])
    assert called == []                                 # no request was made
    assert cli.main(["updates", "--enable"]) == 0
    assert updater.checks_disabled() is None
    assert len(updater.check_updates(fetcher=lambda repo: None, statuses=[])) == 8


def test_save_setting_keeps_other_keys():
    shared_settings.settings_path().parent.mkdir(parents=True, exist_ok=True)
    shared_settings.settings_path().write_text('{"version": 1, "plumbscout": {"x": 1}}', encoding="utf-8")
    assert shared_settings.save_setting("update_check", False)
    assert shared_settings.save_theme("light")
    assert shared_settings.read_settings() == {"version": 1, "plumbscout": {"x": 1}, "update_check": False,
                                               "theme": "light"}


# ---- MCP: resources, prompts, get_reference (over stdio) ------------------------------------

def test_mcp_resources_prompts_and_reference_over_stdio(tmp_path):
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "resources/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "plumbcenter://docs/quickstart"}},
            {"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": "plumbcenter://nope"}},
            {"jsonrpc": "2.0", "id": 5, "method": "prompts/list"},
            {"jsonrpc": "2.0", "id": 6, "method": "prompts/get", "params": {"name": "fix-app",
                                                                           "arguments": {"app": "plumbscout"}}},
            {"jsonrpc": "2.0", "id": 7, "method": "prompts/get", "params": {"name": "fix-app",
                                                                           "arguments": {"app": "nope"}}},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "get_reference"}},
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
             "params": {"name": "get_reference", "arguments": {"uri": "plumbcenter://schema/check-report"}}},
            {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
             "params": {"name": "get_reference", "arguments": {"uri": 5}}},
            {"jsonrpc": "2.0", "id": 11, "method": "resources/templates/list"}]
    env = {**os.environ, "PLUMBCENTER_HOME": str(tmp_path), "PYTHONPATH": str(ROOT)}
    out = subprocess.run([sys.executable, "-m", "plumbcenter", "mcp"], input="\n".join(map(json.dumps, msgs)) + "\n",
                         capture_output=True, text=True, timeout=60, env=env, cwd=str(tmp_path))
    by_id = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
    uris = {r["uri"] for r in by_id[2]["result"]["resources"]}
    assert {"plumbcenter://guide", "plumbcenter://skill", "plumbcenter://schema/check-report",
            "plumbcenter://docs/connect-your-agent", "plumbcenter://docs/privacy",
            "plumbcenter://examples/mcp-client"} <= uris
    assert all("load" not in r for r in by_id[2]["result"]["resources"])
    assert by_id[3]["result"]["contents"][0]["text"].startswith("# ")
    assert by_id[4]["error"]["code"] == -32002
    assert [p["name"] for p in by_id[5]["result"]["prompts"]] == ["get-started", "fix-app", "connect-agent"]
    assert "app='plumbscout'" in by_id[6]["result"]["messages"][0]["content"]["text"]
    assert by_id[7]["error"]["code"] == -32602
    assert "plumbcenter://guide" in by_id[8]["result"]["content"][0]["text"]
    assert json.loads(by_id[9]["result"]["content"][0]["text"])["title"] == "plumbcenter check report"
    assert by_id[10]["result"]["isError"] is True
    assert by_id[11]["result"] == {"resourceTemplates": []}


def test_every_listed_resource_reads_and_every_prompt_renders():
    for res in mcp.resources():
        assert mcp.read_resource(res["uri"])["text"].strip()
    assert {f"plumbcenter://docs/{d.lower().replace('_', '-')}" for d in mcp.DOCS} <= {r["uri"] for r in mcp.resources()}
    for prompt in mcp.PROMPTS:
        assert mcp.get_prompt(prompt["name"], {"app": "plumbscout"})["messages"]


# ---- packaging, registry, plugin, Action ------------------------------------------------------

def test_pyproject_lists_every_package_and_ships_docs_and_examples():
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]
    on_disk = {".".join(p.parent.relative_to(ROOT).parts) for p in (ROOT / "plumbcenter").rglob("__init__.py")}
    assert on_disk | {"plumbcenter._docs", "plumbcenter._examples"} == set(cfg["packages"])
    assert cfg["package-dir"] == {"plumbcenter._docs": "docs", "plumbcenter._examples": "examples"}


def test_server_json_matches_the_release():
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert server["name"] == "io.github.plumbnote/plumbcenter"
    assert server["version"] == __version__
    pkg = server["packages"][0]
    assert (pkg["registryType"], pkg["identifier"], pkg["version"]) == ("pypi", "plumbcenter", __version__)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "mcp-name: io.github.plumbnote/plumbcenter" in readme


def test_plugin_files_point_at_the_real_server_and_skill():
    plugin = json.loads((ROOT / "plugins/plumbcenter/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert plugin["name"] == "plumbcenter" and plugin["version"] == __version__
    servers = json.loads((ROOT / "plugins/plumbcenter/.mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert servers["plumbcenter"]["args"][-1] == "mcp"
    skill = (ROOT / "plugins/plumbcenter/skills/plumbcenter/SKILL.md").read_text(encoding="utf-8")
    assert skill == mcp.skill_source().read_text(encoding="utf-8")
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert market["plugins"][0]["source"] == "./plugins/plumbcenter"


def test_action_runs_real_commands():
    action = (ROOT / "action.yml").read_text(encoding="utf-8")
    for cmd in re.findall(r"plumbcenter (install|setup|check)\b", action):
        assert cmd in {"install", "setup", "check"}
    assert "pip install" in action and "GITHUB_STEP_SUMMARY" in action


def test_no_old_owner_anywhere():
    old = "stepan" + "4002"
    skip = {".git", ".venv", "node_modules", "__pycache__", "dist", "build"}
    for path in ROOT.rglob("*"):
        if path.is_file() and not skip & set(path.parts) and path.suffix in {".md", ".py", ".json", ".yml", ".toml",
                                                                             ".html", ".mjs", ".ps1", ".sh"}:
            assert old not in path.read_text(encoding="utf-8", errors="replace"), path


# ---- the Action's pull request comment ----------------------------------------------------------

def _comment_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("action_comment", ROOT / "scripts" / "action_comment.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_action_comment_posts_then_updates_its_own_comment():
    mod = _comment_module()
    comments, calls = [{"id": 1, "body": "someone else"}], []

    def request(method, url, body):
        calls.append((method, url.split("/repos/")[1], body))
        if method == "GET":
            return 200, list(comments)
        if method == "POST":
            comments.append({"id": 2, "body": body["body"]})
            return 201, comments[-1]
        comments[-1]["body"] = body["body"]
        return 200, comments[-1]

    first = mod.upsert_comment(request, "plumbnote/plumbcenter", 7, "| table |", key="my report")
    second = mod.upsert_comment(request, "plumbnote/plumbcenter", 7, "| new |", key="my report")
    assert first == {"ok": True, "status": 201, "updated": False}
    assert second == {"ok": True, "status": 200, "updated": True}
    assert calls[-1][0] == "PATCH" and calls[-1][1] == "plumbnote/plumbcenter/issues/comments/2"
    assert comments[-1]["body"] == "<!-- plumbcenter-report:my_report -->\n| new |" and len(comments) == 2


def test_action_comment_never_fails_the_job(tmp_path, monkeypatch, capsys):
    mod = _comment_module()
    monkeypatch.setattr(mod, "upsert_comment", lambda *a, **k: {"ok": False, "status": 403})
    event = tmp_path / "event.json"
    event.write_text('{"pull_request": {"number": 3}}', encoding="utf-8")
    report = tmp_path / "report.md"
    report.write_text("x", encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "plumbnote/plumbcenter")
    assert mod.main(["x", str(report)]) == 0
    assert "HTTP 403" in capsys.readouterr().out
    event.write_text("{}", encoding="utf-8")
    assert mod.main(["x", str(report)]) == 0
    assert "not a pull request" in capsys.readouterr().out
