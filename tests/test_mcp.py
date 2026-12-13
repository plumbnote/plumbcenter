"""`plumbcenter mcp`: the stdio server, client setup and the packaged skill."""
import json
import os
import subprocess
import sys

import pytest

from plumbcenter import cli, mcp


def _rpc(lines, root):
    env = {**os.environ, "PLUMBCENTER_HOME": str(root)}
    out = subprocess.run([sys.executable, "-m", "plumbcenter", "mcp"], input="\n".join(lines) + "\n",
                         capture_output=True, text=True, timeout=60, env=env)
    assert out.returncode == 0, out.stderr
    return [json.loads(line) for line in out.stdout.splitlines()]


def test_server_round_trip(tmp_path):
    replies = _rpc([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_apps"}}),
        json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                    "params": {"name": "app_status", "arguments": {"app": "plumbdoctor"}}}),
        json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                    "params": {"name": "app_status", "arguments": {"app": "nope"}}}),
        "{not json",
        json.dumps({"jsonrpc": "2.0", "id": 6, "method": "sampling/createMessage"}),
        json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}),
    ], tmp_path)
    by_id = {r.get("id"): r for r in replies}
    assert len(replies) == 8  # the notification gets no reply
    init = by_id[1]["result"]
    assert init["protocolVersion"] == "2025-03-26" and init["capabilities"] == {"tools": {}, "resources": {}, "prompts": {}}
    assert "read-only" in init["instructions"]
    assert init["serverInfo"]["name"] == "plumbcenter"
    tools = by_id[2]["result"]["tools"]
    assert [t["name"] for t in tools] == ["list_apps", "app_status", "get_reference"]
    assert all(t["inputSchema"]["additionalProperties"] is False and "required" in t["inputSchema"] for t in tools)
    apps = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert len(apps) == 7 and all(a["purpose"] and a["installed"] is False for a in apps)
    status = json.loads(by_id[4]["result"]["content"][0]["text"])
    assert status == [{"app": "plumbdoctor", "installed": False, "running": False, "update": None,
                       "state": "not-installed", "reason": "not installed",
                       "command": "plumbcenter install plumbdoctor", "hint": "Click Install to download it."}]
    assert by_id[5]["result"]["isError"] is True and "app must be one of" in by_id[5]["result"]["content"][0]["text"]
    assert by_id[None]["error"]["code"] == -32700
    assert by_id[6]["error"]["code"] == -32601
    assert by_id[7]["result"] == {}


def test_unknown_protocol_version_gets_the_default():
    reply = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "1999"}})
    assert reply["result"]["protocolVersion"] == "2025-06-18"


def test_tool_failure_is_a_result_not_a_crash(monkeypatch):
    monkeypatch.setattr(mcp, "list_apps", lambda root=None: 1 / 0)
    result = mcp.call_tool("list_apps", {})
    assert result["isError"] is True and "list_apps failed" in result["content"][0]["text"]
    assert mcp.call_tool("list_apps", {"extra": 1})["isError"] is True


@pytest.fixture
def home(tmp_path, monkeypatch):
    for var in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    return tmp_path


PLUMBCENTER = {"command": sys.executable, "args": ["-m", "plumbcenter", "mcp"]}


@pytest.mark.parametrize("client", ["claude-desktop", "cursor", "gemini"])
def test_setup_writes_a_fresh_file_and_is_idempotent(home, client, capsys):
    path = mcp.config_path(client)
    assert str(path).startswith(str(home))
    assert cli.main(["mcp", "setup", "--client", client]) == 0
    first = path.read_text(encoding="utf-8")
    assert json.loads(first) == {"mcpServers": {"plumbcenter": PLUMBCENTER}}
    assert "Restart" in capsys.readouterr().out
    assert cli.main(["mcp", "setup", "--client", client]) == 0
    assert path.read_text(encoding="utf-8") == first


def test_setup_merge_keeps_other_keys_and_writes_a_backup(home):
    path = mcp.config_path("gemini")
    path.parent.mkdir(parents=True)
    before = json.dumps({"theme": "dark", "mcpServers": {"other": {"command": "x"}}})
    path.write_text(before, encoding="utf-8")
    assert cli.main(["mcp", "setup", "--client", "gemini"]) == 0
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"theme": "dark", "mcpServers": {"other": {"command": "x"}, "plumbcenter": PLUMBCENTER}}
    assert path.with_name("settings.json.bak").read_text(encoding="utf-8") == before


@pytest.mark.parametrize("text", ["{broken", '{"mcpServers": []}', "[]"])
def test_setup_refuses_a_file_it_cannot_parse(home, text, capsys):
    path = mcp.config_path("cursor")
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    assert cli.main(["mcp", "setup", "--client", "cursor"]) == 2
    assert path.read_text(encoding="utf-8") == text
    assert not path.with_name("mcp.json.bak").exists()
    err = capsys.readouterr().err
    assert err.startswith("plumbcenter: error: ") and "nothing was changed" in err


def test_print_and_overview_write_nothing(home, capsys):
    assert cli.main(["mcp", "setup", "--client", "cursor", "--print"]) == 0
    assert json.loads(capsys.readouterr().out) == {"mcpServers": {"plumbcenter": PLUMBCENTER}}
    assert cli.main(["mcp", "setup"]) == 0
    out = capsys.readouterr().out
    for name in ("Claude Desktop", "Cursor", "Gemini CLI", "Claude Code", "Codex", "OpenCode", "VS Code"):
        assert name in out
    assert "Nothing was changed" in out
    assert not (home / "home").exists() and not (home / "appdata").exists()


@pytest.mark.parametrize("client,head", [("claude-code", "claude mcp add --scope user plumbcenter -- "),
                                         ("codex", "codex mcp add plumbcenter -- "),
                                         ("opencode", "opencode mcp add plumbcenter -- ")])
def test_cli_clients_get_a_command(home, client, head, capsys):
    assert cli.main(["mcp", "setup", "--client", client]) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith(head) and line.endswith(" -m plumbcenter mcp")
    assert not (home / "home").exists()


def test_vscode_gets_a_snippet(home, capsys):
    assert cli.main(["mcp", "setup", "--client", "vscode", "--print"]) == 0
    assert json.loads(capsys.readouterr().out) == {"servers": {"plumbcenter": {"type": "stdio", **PLUMBCENTER}}}


def test_all_adds_installed_apps_that_answer_and_lists_the_rest(home, monkeypatch, capsys):
    root = home / "apps"
    for name in ("plumbdoctor", "plumbgate", "plumbcheck"):
        (root / name / ".git").mkdir(parents=True)
    monkeypatch.setattr(mcp, "_answers_initialize", lambda python, module: module == "plumbdoctor")
    assert cli.main(["--root", str(root), "mcp", "setup", "--client", "cursor", "--all"]) == 0
    servers = json.loads(mcp.config_path("cursor").read_text(encoding="utf-8"))["mcpServers"]
    # the same entry PlumbDoctor's own `mcp setup` writes: its Python, -m <module> mcp, named by app id
    assert servers == {"plumbcenter": PLUMBCENTER,
                       "plumbdoctor": {"command": sys.executable, "args": ["-m", "plumbdoctor", "mcp"]}}
    err = capsys.readouterr().err
    assert "skipped plumbgate" in err and "skipped plumbcheck: not a Python app" in err


def test_answers_initialize_runs_the_real_server():
    assert mcp._answers_initialize(sys.executable, "plumbcenter") is True
    assert mcp._answers_initialize(sys.executable, "json") is False  # no `mcp` command: refused


def test_packaged_skill_has_frontmatter_and_installs(home, capsys):
    text = mcp.skill_source().read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "---"
    end = lines.index("---", 1)
    front = dict(line.split(": ", 1) for line in lines[1:end])
    assert front["name"] == "plumbcenter" and len(front["description"]) > 40
    assert len(lines) - end - 1 <= 80
    assert cli.main(["skill", "path"]) == 0
    assert capsys.readouterr().out.strip() == str(mcp.skill_source())
    assert cli.main(["skill", "install"]) == 0
    target = home / "home" / ".claude" / "skills" / "plumbcenter" / "SKILL.md"
    assert target.read_text(encoding="utf-8") == text
    assert cli.main(["skill", "install"]) == 0
    assert target.with_name("SKILL.md.bak").read_text(encoding="utf-8") == text
