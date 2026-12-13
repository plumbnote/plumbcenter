# PlumbCenter

One window and one CLI to install, launch, update and remove the Plumbnote open-source apps
(PlumbCheck, PlumbCode, PlumbDoctor, PlumbGate, PlumbScout, PlumbStudio, PlumbBridge), with your AI
provider keys entered once for all of them. Open source (MIT), local, no account, no telemetry.

```sh
pipx install plumbcenter
plumbcenter status
```

![The Apps page](screenshots/apps-dark.png)

## Guides

- [Quickstart](QUICKSTART.md): from nothing to a running app, step by step
- [Connect your agent](CONNECT_YOUR_AGENT.md): Claude, Cursor, VS Code, Codex; the Claude Code plugin; the MCP Registry
- [Installing apps](INSTALLING_APPS.md): install, set up, update and uninstall
- [Providers and keys](PROVIDERS_AND_KEYS.md): one key for every app, kept in the OS credential store
- [Processes](PROCESSES.md): start, watch and stop apps
- [Reports](REPORTS.md): `plumbcenter check` as HTML, JSON, JUnit or Markdown
- [GitHub Action](GITHUB_ACTION.md): check the Plumb apps you depend on in CI
- [Troubleshooting](TROUBLESHOOTING.md)
- [Privacy](PRIVACY.md): exactly what goes over the network, and how to turn update checks off

In the desktop hub, press `?` for guided tours of each screen; in a terminal, `plumbcenter guide`.

## More

- [Blog](blog.md)
- [Benchmark](BENCHMARK.md)
- [Source code, issues and releases on GitHub](https://github.com/plumbnote/plumbcenter)
