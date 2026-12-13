---
name: plumbcenter
description: Use when the user asks which Plumbnote (Plumb) apps exist, which are installed, running or out of date, or what to do next with one of them (PlumbCheck, PlumbCode, PlumbDoctor, PlumbGate, PlumbScout, PlumbStudio, PlumbBridge).
---

# PlumbCenter

PlumbCenter is the hub for the Plumbnote open-source apps: it installs, updates, sets up and
launches them, and keeps the user's AI provider keys in the OS credential store.

## MCP tools (read-only, local, no network)

- `list_apps`: the 7 Plumb apps, installed or not, with a one-line purpose and stage. Use it when
  the user asks what the Plumb apps are or which one fits a job.
- `app_status`: for every app, or one with `{"app": "<id>"}`: installed, running, update state
  (from the last update check) and the one `plumbcenter` command to run next. Use it before
  suggesting a command, so the suggestion matches the user's machine.
- `get_reference`: the PlumbCenter guides (`plumbcenter://docs/quickstart`, `.../troubleshooting`, ...),
  the guided tours and the `check` report schema. Call it with no arguments for the list. Clients with
  MCP resources can read the same `plumbcenter://` URIs directly.

## Equivalent CLI commands

- What each app is: `plumbcenter list`
- State and next step: `plumbcenter status` (exits 1 when an installed app is broken)
- Install an app: `plumbcenter install plumbdoctor`
- Run its demo: `plumbcenter run plumbdoctor demo`
- Check for updates: `plumbcenter updates --refresh`
- Check that installed apps work, with a report: `plumbcenter check --demo --out report.html`
- Step-by-step tours: `plumbcenter guide` (or `?` in the desktop hub)
- Connect every installed Plumb app to a client: `plumbcenter mcp setup --client cursor --all`

## Never

- Never run install, update, uninstall, setup, run, start or set-key for the user without asking:
  they download code, delete folders or store secrets. Suggest the command and let the user run it.
- Never ask for, print or pass an API key. Keys are entered by the user with
  `plumbcenter providers set-key <provider>` in their own terminal.
- Never edit files under the apps folder or the user's client config files by hand; use
  `plumbcenter mcp setup` instead.
