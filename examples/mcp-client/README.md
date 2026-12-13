# MCP client

Starts `plumbcenter mcp` and asks it what an AI client would: `initialize`, the tools, resources and
prompts it offers, PlumbScout's status, and the first lines of the guided tours. It shows the exact
messages a client sends, with no client to install.

## Run it

```sh
pip install plumbcenter
python examples/mcp-client/client.py
```

From a source clone, `pip install -e .` instead of the first line.

## What you see

```text
server:    plumbcenter 1.3.1
tools:     list_apps, app_status, get_reference
resources: 15, e.g. plumbcenter://guide
prompts:   get-started, fix-app, connect-agent
plumbscout: not-installed, next: plumbcenter install plumbscout
guide, first lines:
  Install and run your first app (first-app)
  From nothing installed to a running Plumb app in four steps.
```

The numbers depend on your machine (which apps are installed) and on the PlumbCenter version.
Read-only and offline: the server never installs or runs anything.
