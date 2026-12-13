"""Talk to `plumbcenter mcp` the way an AI client does: newline-delimited JSON-RPC over stdin/stdout.

Run:  python examples/mcp-client/client.py
Needs PlumbCenter installed in this Python (`pip install plumbcenter`). Read-only, no network.
"""
import json
import subprocess
import sys

REQUESTS = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "example", "version": "1"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
    {"jsonrpc": "2.0", "id": 4, "method": "prompts/list"},
    {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "app_status", "arguments": {"app": "plumbscout"}}},
    {"jsonrpc": "2.0", "id": 6, "method": "resources/read", "params": {"uri": "plumbcenter://guide"}},
]


def main() -> int:
    stdin = "".join(json.dumps(r) + "\n" for r in REQUESTS)
    out = subprocess.run([sys.executable, "-m", "plumbcenter", "mcp"], input=stdin, capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    if out.returncode != 0:
        print(out.stderr, file=sys.stderr)
        return out.returncode
    replies = {r["id"]: r for r in map(json.loads, out.stdout.splitlines())}
    init = replies[1]["result"]
    print(f"server:    {init['serverInfo']['name']} {init['serverInfo']['version']}")
    print(f"tools:     {', '.join(t['name'] for t in replies[2]['result']['tools'])}")
    print(f"resources: {len(replies[3]['result']['resources'])}, e.g. {replies[3]['result']['resources'][0]['uri']}")
    print(f"prompts:   {', '.join(p['name'] for p in replies[4]['result']['prompts'])}")
    status = json.loads(replies[5]["result"]["content"][0]["text"])[0]
    print(f"plumbscout: {status['state']}, next: {status['command'] or status['hint']}")
    print("guide, first lines:")
    print("  " + "\n  ".join(replies[6]["result"]["contents"][0]["text"].splitlines()[:3]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
