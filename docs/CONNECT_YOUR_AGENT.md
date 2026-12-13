# Connect your agent

PlumbCenter is a local MCP server (stdio). Your AI client starts it as `plumbcenter mcp`; there is
no account, no listener and no network. It is **read-only**: it cannot install, run, update or
remove anything and never sees an API key. It tells your agent what is installed and which command
you should run next.

## One command per client

```sh
plumbcenter mcp setup --client claude-desktop   # merges into Claude Desktop's config (keeps a .bak)
plumbcenter mcp setup --client cursor           # merges into ~/.cursor/mcp.json
plumbcenter mcp setup --client gemini           # merges into ~/.gemini/settings.json
plumbcenter mcp setup --client claude-code      # prints the `claude mcp add` command to run
plumbcenter mcp setup --client codex            # prints the `codex mcp add` command
plumbcenter mcp setup --client opencode         # prints the `opencode mcp add` command
plumbcenter mcp setup --client vscode           # prints the .vscode/mcp.json snippet
```

Add `--all` to also connect every installed Plumb app that has its own `mcp` command (PlumbCenter
starts each once to check it answers). `--print` shows the JSON or command and writes nothing.
`plumbcenter mcp setup` with no flags shows what each client needs and changes nothing.

Restart the client afterwards.

## Claude Code plugin (one step)

In Claude Code (2.1.275 or later):

```text
/plugin install plumbcenter --marketplace plumbnote/plumbcenter
```

On older versions, add the marketplace first: `/plugin marketplace add plumbnote/plumbcenter`, then
`/plugin install plumbcenter@plumbnote`.

The plugin bundles the MCP server and the PlumbCenter skill. Its server runs
`uvx plumbcenter mcp`, so it needs [uv](https://docs.astral.sh/uv/); without uv, use
`plumbcenter mcp setup --client claude-code` instead.

To install only the skill: `plumbcenter skill install` (copies it to `~/.claude/skills/plumbcenter/`).

## MCP Registry

PlumbCenter is published to the official MCP Registry as `io.github.plumbnote/plumbcenter`
(package `plumbcenter` on PyPI, stdio). Clients that browse the registry can add it from there.

## What the server offers

**Tools**

| Tool | What it returns |
|---|---|
| `list_apps` | The 7 Plumb apps, installed or not, with a one-line purpose and stage |
| `app_status` | For each app (or one, `{"app": "plumbscout"}`): installed, running, update state and the next command |
| `get_reference` | Any resource below as text, for clients that only support tools. No `uri` lists them |

**Resources**

| URI | Content |
|---|---|
| `plumbcenter://guide` | The guided tours (the same as `plumbcenter guide` and `?` in the desktop hub) |
| `plumbcenter://docs/<name>` | These guides: `quickstart`, `connect-your-agent`, `installing-apps`, `providers-and-keys`, `processes`, `reports`, `github-action`, `troubleshooting`, `privacy` |
| `plumbcenter://examples/<name>` | Each example's README |
| `plumbcenter://schema/check-report` | JSON Schema of `plumbcenter check --format json` |
| `plumbcenter://skill` | The PlumbCenter skill |

**Prompts**

| Prompt | Arguments |
|---|---|
| `get-started` | `goal` (optional): pick the right app and walk through installing it |
| `fix-app` | `app`: find out why an app is not working and what to run |
| `connect-agent` | `client` (optional): connect a client |

The server also sends `instructions` in its `initialize` reply, telling the agent to suggest
commands rather than expect to run them.

## Try it by hand

[examples/mcp-client](https://github.com/plumbnote/plumbcenter/tree/main/examples/mcp-client) starts
`plumbcenter mcp` and prints what it offers.

## Not supported

ChatGPT and Grok only connect to MCP servers on the internet, which PlumbCenter does not offer.
