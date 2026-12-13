"""`plumbcenter mcp`: a read-only MCP server (stdio), client setup and the packaged Claude skill.

Stdlib only: newline-delimited JSON-RPC 2.0 on stdin/stdout, logs on stderr.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

from . import __version__, discovery
from .registry import REGISTRY, get_app
from .proc import NO_WINDOW

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
APP_IDS = [a.id for a in REGISTRY]
WRITE_CLIENTS = ("claude-desktop", "cursor", "gemini")      # we merge into their JSON config file
PRINT_CLIENTS = ("claude-code", "codex", "opencode", "vscode")  # we print what to run or paste
CLIENTS = WRITE_CLIENTS + PRINT_CLIENTS
PROBE_TIMEOUT = 20

TOOLS = [
    {"name": "list_apps",
     "description": "List the 7 Plumbnote apps (installed or not) with a one-line purpose, stage and whether "
                    "each is installed. Use it to find out what the Plumb apps are.",
     "inputSchema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}},
    {"name": "app_status",
     "description": "For each Plumbnote app (or one, with `app`): installed, running, update state, and the "
                    "one plumbcenter command to run next, like `plumbcenter status`. Read-only, no network.",
     "inputSchema": {"type": "object",
                     "properties": {"app": {"type": "string", "enum": APP_IDS, "description": "one app id"}},
                     "required": [], "additionalProperties": False}},
]


class SetupError(Exception):
    def __init__(self, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.exit_code = exit_code


# ---- tools ---------------------------------------------------------------------------------

def list_apps(root=None) -> List[Dict[str, Any]]:
    return [{"id": s.id, "name": s.name, "purpose": s.tagline, "stage": s.stage, "installed": s.installed}
            for s in discovery.scan(discovery.hub_root(root))]


def status_rows(root=None, app_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """`plumbcenter status` rows: {"app", "state", "reason", "command", "hint"} plus installed/running/update."""
    from . import runner, updater
    from .nextstep import next_step

    root = discovery.hub_root(root)
    statuses = [s for s in discovery.scan(root) if app_id in (None, s.id)]
    cached = updater.cached_rows(statuses)
    running = {p["app"] for p in runner.status()}
    rows = []
    for s in statuses:
        health = runner.health(s.id, root=root) if s.installed else None
        update = cached.get(s.id)
        rows.append({"app": s.id, "installed": s.installed, "running": s.id in running,
                     "update": update.get("state") if update else None,
                     **next_step(s.id, s.installed, health, update)})
    return rows


def _check_args(name: str, arguments: Any) -> Optional[str]:
    if not isinstance(arguments, dict):
        return "arguments must be an object"
    allowed = TOOLS[[t["name"] for t in TOOLS].index(name)]["inputSchema"]["properties"]
    for key, value in arguments.items():
        if key not in allowed:
            return f"unknown argument {key!r}"
        if key == "app" and value not in APP_IDS:
            return f"app must be one of: {', '.join(APP_IDS)}"
    return None


def call_tool(name: str, arguments: Dict[str, Any], root=None) -> Dict[str, Any]:
    problem = _check_args(name, arguments)
    if problem:
        return _result(f"Rejected: {problem}", True)
    try:
        data = list_apps(root) if name == "list_apps" else status_rows(root, arguments.get("app"))
    except Exception as exc:  # noqa: BLE001 - a failing tool must not end the client's session
        return _result(f"{name} failed: {exc}", True)
    return _result(json.dumps(data, indent=2), False)


# ---- JSON-RPC ------------------------------------------------------------------------------

def handle(message: Any, root=None) -> Optional[Dict[str, Any]]:
    """Answer one JSON-RPC message; notifications and client responses get None."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        if isinstance(message, dict) and "method" not in message and ("result" in message or "error" in message):
            return None
        return _error(None, -32600, "Invalid request")
    if "id" not in message:
        return None  # notifications/initialized and friends
    ident, method, params = message["id"], message["method"], message.get("params") or {}
    if not isinstance(params, dict):
        return _error(ident, -32602, "params must be an object")
    if method == "initialize":
        wanted = params.get("protocolVersion")
        return _ok(ident, {"protocolVersion": wanted if wanted in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                           "capabilities": {"tools": {}},
                           "serverInfo": {"name": "plumbcenter", "version": __version__}})
    if method == "ping":
        return _ok(ident, {})
    if method == "tools/list":
        return _ok(ident, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if name not in [t["name"] for t in TOOLS]:
            return _error(ident, -32602, f"Unknown tool: {name!r}")
        return _ok(ident, call_tool(name, params.get("arguments") or {}, root))
    return _error(ident, -32601, f"Method not found: {method}")


def serve(stdin: BinaryIO, stdout: BinaryIO, root=None) -> int:
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line.decode("utf-8"))
            response = handle(message, root)
        except (ValueError, RecursionError):
            response = _error(None, -32700, "Parse error")
        except Exception as exc:  # noqa: BLE001 - one bad message must not end the session
            print(f"plumbcenter: internal error: {exc!r}", file=sys.stderr)
            response = _error(message.get("id") if isinstance(message, dict) else None, -32603, "Internal error")
        if response is not None:
            stdout.write(json.dumps(response).encode("utf-8") + b"\n")
            stdout.flush()
    return 0


def _result(text: str, is_error: bool) -> Dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _ok(ident: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


# ---- setup ---------------------------------------------------------------------------------

def entry(python: str, module: str) -> Dict[str, Any]:
    """The server entry every Plumb app's own `mcp setup` writes."""
    return {"command": python, "args": ["-m", module, "mcp"]}


def family_entries(root=None) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Entries for installed Plumb apps whose `<python> -m <module> mcp` answers initialize; and why others were skipped."""
    from .runner import _app_python

    root = discovery.hub_root(root)
    servers, skipped = {}, []
    for app in REGISTRY:
        checkout = discovery.find_checkout(app, root)
        if checkout is None:
            continue
        if not any("{python}" in a.argv for a in app.actions):
            skipped.append(f"{app.id}: not a Python app, no `mcp` command")
            continue
        python = _app_python(checkout)
        if _answers_initialize(python, app.id):
            servers[app.id] = entry(python, app.id)
        else:
            skipped.append(f"{app.id}: `{app.id} mcp` did not answer (update it, then `plumbcenter setup {app.id}`)")
    return servers, skipped


def _answers_initialize(python: str, module: str) -> bool:
    """Start `<python> -m <module> mcp` as a client would (outside the checkout, no PYTHONPATH help) and
    check it answers `initialize`. `mcp --help` is not enough: an app without the command may print its
    general help and exit 0."""
    request = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"protocolVersion": PROTOCOL_VERSIONS[0], "capabilities": {},
                          "clientInfo": {"name": "plumbcenter", "version": __version__}}}
    try:
        out = subprocess.run([python, "-m", module, "mcp"], input=json.dumps(request).encode() + b"\n",
                             cwd=str(Path.home()), capture_output=True, timeout=PROBE_TIMEOUT, **NO_WINDOW).stdout
        reply = json.loads(out.splitlines()[0])
        return reply.get("id") == 1 and "protocolVersion" in reply.get("result", {})
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, AttributeError, TypeError):
        return False


def config_path(client: str) -> Path:
    home = Path.home()
    if client == "cursor":
        return home / ".cursor" / "mcp.json"
    if client == "gemini":
        return home / ".gemini" / "settings.json"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "Claude" / "claude_desktop_config.json"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return home / ".config" / "Claude" / "claude_desktop_config.json"


def _cmdline(argv: List[str]) -> str:
    return subprocess.list2cmdline(argv) if os.name == "nt" else " ".join(shlex.quote(a) for a in argv)


def instructions(client: str, servers: Dict[str, Dict[str, Any]]) -> str:
    """What `client` needs, as text to print (commands, a snippet, or the JSON to merge)."""
    if client in ("claude-code", "codex", "opencode"):
        head = {"claude-code": ["claude", "mcp", "add", "--scope", "user"],
                "codex": ["codex", "mcp", "add"], "opencode": ["opencode", "mcp", "add"]}[client]
        return "\n".join(_cmdline(head + [name, "--"] + [e["command"]] + e["args"]) for name, e in servers.items())
    if client == "vscode":
        return json.dumps({"servers": {n: {"type": "stdio", **e} for n, e in servers.items()}}, indent=2)
    return json.dumps({"mcpServers": servers}, indent=2)


def write_atomic(path: Path, text: str) -> None:
    """Write text, keeping a .bak of what was there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.with_name(path.name + ".bak").write_bytes(path.read_bytes())
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def merge_servers(path: Path, servers: Dict[str, Dict[str, Any]]) -> None:
    """Add servers to the file's `mcpServers`, keeping every other key; refuse (exit 2) a file we cannot parse."""
    data: Dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SetupError(f"{path} is not valid JSON; fix or remove it, then run this again (nothing was changed)")
        if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
            raise SetupError(f"{path}: `mcpServers` is not a JSON object; fix it, then run this again "
                             "(nothing was changed)")
    data.setdefault("mcpServers", {}).update(servers)
    write_atomic(path, json.dumps(data, indent=2) + "\n")


CLIENT_NAMES = {"claude-desktop": "Claude Desktop", "cursor": "Cursor", "gemini": "Gemini CLI",
                "claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "vscode": "VS Code"}


def setup(client: Optional[str], print_only: bool, include_family: bool, root=None) -> int:
    servers = {"plumbcenter": ({"command": sys.executable, "args": ["mcp"]} if getattr(sys, "frozen", False)
                               else entry(sys.executable, "plumbcenter"))}   # frozen: PlumbCenter.exe mcp
    if include_family:
        found, skipped = family_entries(root)
        servers.update(found)
        for line in skipped:
            print(f"skipped {line}", file=sys.stderr)
    if client is None:  # overview: change nothing
        for c in CLIENTS:
            how = (f"merges into {config_path(c)}" if c in WRITE_CLIENTS else
                   "paste into .vscode/mcp.json" if c == "vscode" else "run")
            print(f"{CLIENT_NAMES[c]} (plumbcenter mcp setup --client {c}): {how}")
            print("  " + instructions(c, servers).replace("\n", "\n  "))
        print("Nothing was changed. Pick one: plumbcenter mcp setup --client <client>")
        return 0
    if print_only or client in PRINT_CLIENTS:
        print(instructions(client, servers))
        if client == "vscode" and not print_only:
            print("Paste this into .vscode/mcp.json in your workspace (merge with any servers already there).")
        return 0
    path = config_path(client)
    merge_servers(path, servers)
    print(f"wrote {', '.join(servers)} to {path}")
    print(f"Restart {CLIENT_NAMES[client]} to load it.")
    return 0


# ---- skill ---------------------------------------------------------------------------------

def skill_source() -> Path:
    return Path(__file__).resolve().parent / "skill" / "SKILL.md"


def skill_install() -> Path:
    target = Path.home() / ".claude" / "skills" / "plumbcenter" / "SKILL.md"
    write_atomic(target, skill_source().read_text(encoding="utf-8"))
    return target
