# PlumbCenter

<!-- mcp-name: io.github.plumbnote/plumbcenter -->

<p align="center"><img src="assets/plumbcenter.png" alt="PlumbCenter logo" width="96"></p>

![PlumbCenter Apps page, dark theme](docs/screenshots/apps-dark.png)

One window and one CLI to install, launch, update and remove the Plumbnote open-source apps
(PlumbCheck, PlumbCode, PlumbDoctor, PlumbGate, PlumbScout, PlumbStudio, PlumbBridge), with your
AI provider keys entered once for all of them.

**[Docs site](https://plumbnote.github.io/plumbcenter/)** ·
[Quickstart](docs/QUICKSTART.md) ·
[Connect your agent](docs/CONNECT_YOUR_AGENT.md) ·
[Claude Code plugin](docs/CONNECT_YOUR_AGENT.md#claude-code-plugin-one-step) ·
[GitHub Action](docs/GITHUB_ACTION.md) ·
[Reports](docs/REPORTS.md) ·
[Troubleshooting](docs/TROUBLESHOOTING.md) ·
[Privacy](docs/PRIVACY.md) ·
[Examples](examples/)

## Install

**Windows desktop app (PowerShell)**

```powershell
irm https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.ps1 | iex
```

PlumbCenter installs as a real Windows app. The script downloads the latest Windows build from GitHub
Releases, checks its SHA-256 (a mismatch installs nothing), and installs it to
`%LOCALAPPDATA%\Programs\PlumbCenter` for your user only (no admin rights). It adds a Start menu
shortcut, so Windows search finds PlumbCenter, and an entry in Settings > Apps (Apps & features), where
Uninstall removes it again. `-Version` (or `PLUMBCENTER_VERSION`) picks a release, `-NoShortcut` skips
the shortcut, and `-Uninstall` (or `PLUMBCENTER_UNINSTALL=1`) removes everything it added. Each release
also publishes `install.ps1` next to the zip and its `.sha256`.

**macOS / Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.sh | sh
```

**Any OS, with pipx**

```sh
pipx install "plumbcenter @ https://github.com/plumbnote/plumbcenter/archive/refs/tags/v1.3.3.tar.gz"
```

or from PyPI: `pipx install plumbcenter`.

The command-line installs need Python 3.11+ and git. `install.sh` uses `pipx`, then `uv`, then a private virtualenv; they
never need sudo or admin rights and do not edit your shell profile. They install the `v1.3.3`
release (`PLUMBCENTER_REF` or `-Ref` picks another tag, or `main`).

## First run

```sh
plumbcenter status
```

No account, key, config or network. In under a second it lists every Plumb app, whether it is
installed, and the one command to run next for each:

```text
app          state          next
-----------  -------------  -------------------------------
plumbcheck   not-installed  plumbcenter install plumbcheck
plumbcode    not-installed  plumbcenter install plumbcode
plumbdoctor  not-installed  plumbcenter install plumbdoctor
...
nothing installed yet. Try one: plumbcenter install plumbdoctor, then plumbcenter run plumbdoctor demo
```

## Next steps

```sh
plumbcenter install plumbdoctor       # clone its latest release into ~/.plumbnote/apps
plumbcenter run plumbdoctor demo      # its bundled demo, in your terminal (no key needed)
plumbcenter gui                       # the same, with buttons
plumbcenter providers set-key openai  # optional: one key for every app (hidden prompt)
```

PlumbDoctor needs Python 3.11+. `plumbcenter start plumbdoctor` opens its window;
`plumbcenter uninstall plumbdoctor` asks first and refuses if the folder holds anything of yours.
For development: `pip install -e ".[dev]"`. The Windows build is attached to each
[GitHub release](https://github.com/plumbnote/plumbcenter/releases).

Version 1.3.3. Python 3.11+. The hub UI is PySide6. Provider API keys go in the OS keyring
(service `plumbnote`, username = the provider id, as PlumbDoctor and PlumbStudio read it; on
Windows without a keyring, a per-user DPAPI file `secrets/<id>.bin`). Keys are never written to
`providers.json`, logs, or the screen. On Linux with no keyring backend, `providers set-key` refuses
and says so: install and unlock a Secret Service keyring (gnome-keyring or KWallet). There is no
plain-file fallback; the `keyrings.alt` package adds one if you accept that risk.

`plumbcenter-gui` is the windowed entry point. Apps are git checkouts in `~/.plumbnote/apps`
(when you run PlumbCenter from a clone of this repo: the clone's sibling folders, e.g.
`../plumbdoctor`). Point at another folder with `--root DIR`, `PLUMBCENTER_HOME`, or Settings.
Provider settings live in `~/.plumbnote/providers.json` (`PLUMBNOTE_HOME`).

An app launches with PlumbCenter's own Python, which already has Qt and keyring. **Set up** is
optional: it gives the app its own `.venv` (`pip install -e .`), or runs `npm ci` for PlumbCheck
(`plumbcenter setup <app>`, or Set up on the card).
PlumbCheck needs Node.js 22+. If the Python found is older than the app's `requires-python`,
launch and Set up stop with a message saying which version is needed.

**Start menu.** On Windows, Install and Set up in the desktop hub add a Start menu shortcut for the app (per user), so
Windows search finds it; Uninstall removes it. An app installed another way gets an **Add to Start menu**
button. PlumbCode and PlumbBridge shortcuts open a console running their full-screen terminal app.

**Installed outside PlumbCenter.** An app installed with its own installer is found too: a desktop build
in `%LOCALAPPDATA%\Programs\<Name>`, a `uv tool`, `pipx` or private-venv install, or its command on
`PATH`. Its card says "Installed outside PlumbCenter" and offers Launch (or Open in terminal), Stop and
Update; `plumbcenter start <app>` launches it the same way. When an app is installed both ways, a desktop
build wins. See [docs/INSTALLING_APPS.md](docs/INSTALLING_APPS.md).

## Use it from Claude, Cursor, VS Code or your terminal agent

PlumbCenter is also a local MCP server (stdio, no account, no network). One command connects it,
and with `--all` every installed Plumb app that has its own `mcp` command:

```sh
plumbcenter mcp setup --client claude-desktop --all   # writes Claude Desktop's config (keeps a .bak)
plumbcenter mcp setup --client cursor --all           # writes ~/.cursor/mcp.json
plumbcenter mcp setup --client vscode --all           # prints the .vscode/mcp.json snippet
plumbcenter mcp setup --client claude-code --all      # prints the `claude mcp add` commands
plumbcenter mcp setup --client codex --all            # prints the `codex mcp add` commands
plumbcenter mcp setup --client gemini --all           # writes ~/.gemini/settings.json (Gemini CLI)
plumbcenter mcp setup --client opencode --all         # prints the `opencode mcp add` commands
plumbcenter skill install                             # the Claude Code skill (~/.claude/skills)
```

`plumbcenter mcp setup` alone shows what each client needs and changes nothing; `--print` shows
the JSON without writing. Apps that are not installed or do not answer are listed as skipped.
For Claude.ai or Claude Desktop, zip the folder that holds the SKILL.md `plumbcenter skill path` prints, and upload it.
The Windows exe works the same way: `PlumbCenter.exe mcp setup --client cursor`, `PlumbCenter.exe skill path`.

Tools (read-only): `list_apps` (the 7 apps, installed or not, with a one-line purpose),
`app_status` (installed, running, update state and the command to run next, like `status`) and
`get_reference` (the guides, examples and report schema, for clients that only support tools).
Resources serve the same guides (`plumbcenter://docs/...`), the guided tours, the examples and the
`check` report schema; prompts: `get-started`, `fix-app`, `connect-agent`. Details in
[docs/CONNECT_YOUR_AGENT.md](docs/CONNECT_YOUR_AGENT.md).
Nothing installs, updates, removes, runs apps or touches keys through MCP.

**Claude Code plugin**, one step (Claude Code 2.1.275 or later; the plugin's server runs `uvx plumbcenter mcp`):

```text
/plugin install plumbcenter --marketplace plumbnote/plumbcenter
```

Listed in the MCP Registry as `io.github.plumbnote/plumbcenter`.

ChatGPT and Grok only connect to MCP servers on the internet, which PlumbCenter does not offer;
there is no Grok CLI client to set up either.

## Commands

| Command | What it does |
|---|---|
| `plumbcenter gui [--minimized] [--check-updates]` | Open the desktop hub; optionally start minimized or check updates on launch |
| `plumbcenter list [--json] [--remote]` | Catalog and install status |
| `plumbcenter info <app>` | One app |
| `plumbcenter status [--json]` | Each app's state (`not-installed`, `broken`, `needs-setup`, `update-available`, `ready`) and the one command to run next. No network: update state comes from the last `updates --refresh`. Exits 1 when an installed app is broken. The Apps page shows the same advice as a "Next:" line on the card |
| `plumbcenter setup <app>` | Give an installed app its own `.venv` and dependencies (runs `pip install` / `npm ci`; see Safety) |
| `plumbcenter --version` | Print the version |
| `plumbcenter install <app>` / `update <app>` / `update --all` | Clone or fast-forward to the app's latest GitHub release tag (the default branch when it has no release). `--tag vX.Y.Z` picks a tag, `--main` follows the default branch |
| `plumbcenter uninstall <app> [--yes] [--force] [--delete-ignored] [--foreign]` | Delete the checkout. Refuses uncommitted or unpushed work (`--force`), git-ignored files such as `.env` (`--delete-ignored`), and folders the hub did not install (`--foreign`) |
| `plumbcenter updates [--json] [--refresh]` | Cached update metadata; `--refresh` checks GitHub |
| `plumbcenter updates --disable` / `--enable` | Turn every GitHub release check off or on (or set `PLUMBNOTE_NO_UPDATE_CHECK=1`; see [Privacy](docs/PRIVACY.md)) |
| `plumbcenter check [apps] [--demo] [--format F] [--out FILE]` | Can these apps run here? One result per app as text, JSON, Markdown, HTML or JUnit ([Reports](docs/REPORTS.md)). Exits 1 when one fails |
| `plumbcenter guide [tour]` | Step-by-step tours; `?` in the desktop hub shows the same |
| `plumbcenter run <app> [demo]` | Run a short action |
| `plumbcenter start` / `stop` / `ps` / `logs` / `open` | Long-running actions |
| `plumbcenter providers list [--json]` | Providers. Keys are never printed |
| `plumbcenter providers health [--json] [--history N]` | Ping enabled providers and record history |
| `plumbcenter providers set-key <provider>` | Save an API key from a hidden prompt or piped stdin (never an argument) |
| `plumbcenter providers set-default <app> <provider\|none>` | Per-app default provider |
| `plumbcenter diagnostics [file.json\|file.zip]` | Write a redacted diagnostics bundle |
| `plumbcenter mcp` / `mcp setup [--client <c>] [--all] [--print]` | Run the read-only MCP server (stdio), or connect a client (see "Use it from Claude, Cursor, VS Code or your terminal agent") |
| `plumbcenter skill install` / `skill path` | Copy the packaged Claude skill to `~/.claude/skills/plumbcenter/`, or print where it is |

## Exit codes

The same table in every Plumb app:

| Code | Meaning |
|---|---|
| 0 | Success; nothing wrong found |
| 1 | Ran fine, and the result is negative: a problem/finding/alert/regression was found, a check failed, or a gated call was denied |
| 2 | Usage, configuration or input error (bad flags, bad config file, unreadable/invalid/empty input) |
| 3 | Runtime/environment error the user did not cause directly (network, I/O, missing dependency or tool, unexpected internal error) |
| 130 | Interrupted (Ctrl-C) |

In PlumbCenter:

- **1**: a safety check refused: uninstall would delete your work or ignored files, update of a dirty,
  detached or foreign checkout, run/start/setup of a checkout whose origin is not official, the app is
  already running, you answered "no" at the prompt; `providers health` found a provider down; `status`
  found an installed app that cannot run.
- **2**: bad flags, unknown app, provider or action, app not installed (or already installed), a release
  tag that does not exist, an invalid `providers.json` or base URL, an empty key.
- **3**: `git clone`/`fetch` failures, git, Python, npm or another tool missing, the credential store
  failing, a timeout, an unexpected internal error.

`plumbcenter run <app> [action]` passes the app's own exit code through when the action fails (the
Plumb apps use this same table; PlumbGate adds 4, "held for human approval"), and exits 3 when the
action timed out or was killed by a signal.
`update --all` exits with the highest code of the apps that failed. Errors are one line on stderr
(`plumbcenter: error: <message>`).
`--debug` or `PLUMB_DEBUG=1` (any value except empty or `0`) adds the traceback for unexpected errors.

## Providers

OpenAI, Anthropic, Google Gemini, OpenRouter, Groq, Z.ai, Ollama, and Kilo. Ollama is local
(`http://127.0.0.1:11434`) and does not need a key. Cloud base URLs must be HTTPS. Connection
tests are cheap GETs to each provider's documented endpoint. Z.ai's docs publish chat
completions, not a models list. Kilo's documented `GET /models` does not require a key. Those
two limits are noted on the probe result.

## Works with

| App | Found and launched by the hub | Reads `~/.plumbnote/providers.json` |
|---|---|---|
| PlumbCheck | yes (Launch opens its desktop build when installed, else Studio in the browser; `demo`; a checkout needs Node.js) | not applicable |
| PlumbDoctor | yes (`app` window, `demo`) | yes: default provider and key from keyring service `plumbnote` |
| PlumbStudio | yes (`app` window, `demo`) | yes |
| PlumbGate | yes (`app` window, `demo`) | metadata only, never keys |
| PlumbCode | yes (`app`, Launch: its terminal UI in a console window, needs the `tui` extra that Set up installs; `terminal`, Open in terminal; `demo`) | yes (`plumbcode wizard`) |
| PlumbScout | yes (`app` window, `demo`) | not yet |
| PlumbBridge | yes (`app`, Launch: its terminal UI on the bundled sample, `tui` extra; `terminal`, Open in terminal; `tools`, `demo`) | not applicable |

See [docs/PROVIDERS-CONTRACT.md](docs/PROVIDERS-CONTRACT.md) for the file format.

## Updating

The **Updates** page checks GitHub Releases for PlumbCenter and every app. Nothing updates without a click.
The last check is cached locally; `plumbcenter updates` prints it without network and
`plumbcenter updates --refresh` checks again.

**PlumbCenter itself.** The app installed by `install.ps1` shows **Update PlumbCenter**. It downloads the
latest release zip and verifies its SHA-256 (a mismatch stops the update before anything is unpacked).
PlumbCenter then closes, a hidden helper swaps the new folder in (rolling back if the move fails), updates
the Apps & features version and restarts PlumbCenter. A pip, pipx or uv install shows **Download** instead,
and the message names the upgrade command (`uv tool upgrade plumbcenter` or `pipx upgrade plumbcenter`).
The SHA-256 proves the file was not damaged or swapped in transit, not who built it: the exe is not
code-signed.

**The apps.** Update on the Updates page or on an app's card:

- An app PlumbCenter cloned is fast-forwarded to the release tag shown (the default branch only when the app
  has no release), and the result names the commit. A checkout past its release shows "Not a release", never
  "Up to date". From the terminal: `plumbcenter update <app>` or `plumbcenter update --all`.
- An app installed outside PlumbCenter is compared with its GitHub release (and PyPI, for a Python install),
  and updated the way it was installed: `uv tool install --force`, `pipx install --force` or `pip install --upgrade` for a
  Python install, or a SHA-256-verified swap of a desktop build. This is in the desktop hub only.

## Processes and provider health
- **Processes** lists apps you started from the hub: stop, restart, open, and tail the log live.
- **Providers > Provider health** pings each enabled provider and shows latency; quota appears only where the
  provider exposes it (OpenRouter today). Each sweep is added to a redacted local history so flapping providers
  are visible; `plumbcenter providers health --history 5` prints the rollup.

- **?** (or F1) opens guided tours of each screen; `plumbcenter guide` prints them.
- **Ctrl+K** opens the command palette. Window size and the Processes splitter are remembered.
- **Theme** (Ctrl+T or Settings) is written to `~/.plumbnote/settings.json`; the hub follows changes other apps
  make to that file. Whether a sibling app reads it is up to that app (see `docs/SETTINGS-CONTRACT.md`).
- **Diagnostics > Export bundle** makes a redacted `.zip`/`.json` you can attach to a bug report. Review it first.
- A **system tray** icon offers quick launch for installed apps when the OS has a tray.
- The packaged app runs `git`, `tasklist` and the other tools it calls without flashing console windows.

Releases: when the maintainer pushes a `vX.Y.Z` tag, the `Release` workflow builds the Windows exe and publishes it with a `.sha256` file, and builds an
unsigned MSIX for Microsoft Store submission ([docs/MICROSOFT_STORE.md](docs/MICROSOFT_STORE.md)).
See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Screenshots

| Apps (light) | Providers | Settings | Diagnostics |
|---|---|---|---|
| ![Apps page, light theme](docs/screenshots/apps-light.png) | ![Providers page](docs/screenshots/providers-dark.png) | ![Settings page](docs/screenshots/settings-dark.png) | ![Diagnostics page](docs/screenshots/diagnostics-dark.png) |

Regenerate with `QT_QPA_PLATFORM=offscreen python scripts/capture_screenshots.py`. The script
uses a throwaway demo workspace, so no user name or local path appears in the images.

## Build

`packaging/build.ps1` makes a one-folder windowed app in `dist/PlumbCenter/`, zips it, and prints the
SHA256. It then launches the exe once with `--smoke-test`, checks the version metadata, and checks that
`PlumbCenter.exe mcp` answers an MCP `initialize` and `PlumbCenter.exe skill path` finds the skill.
The bundle carries `licenses/` with the LGPL-3.0 text for Qt/PySide6 and `THIRD_PARTY_NOTICES.txt`.
`python packaging/make_msix.py` then wraps it into an unsigned `.msix` (Windows SDK needed).

## Tests

```sh
python -m pytest
```

Set `QT_QPA_PLATFORM=offscreen` for GUI tests. No network and no real API keys. Tests use the
sentinel `sk-test-SENTINEL`.

## Safety

- Only `https://github.com/plumbnote/<app>.git` is cloned, and nothing runs through a shell.
- Run, start (Launch) and Set up refuse any checkout whose `origin` is not the official repository, so a stranger's folder that happens to be called `plumbgate` next to a source clone is never executed. Credentials in an origin URL (`https://user:token@...`) are removed before it is compared or shown.
- `update` refuses a dirty checkout, refuses a checkout whose `origin` is not the official repository or whose branch tracks another remote, and only fast-forwards (to the release tag, or `origin/<branch>`). A failed fetch stops the update.
- `uninstall` asks first and refuses while the app runs. It only deletes folders the hub cloned itself (`--foreign` overrides; when you run the hub from a source clone, the sibling folders are your own checkouts). It refuses uncommitted changes, unpushed commits on any branch or a detached HEAD, and stashes (`--force` overrides), and git-ignored files other than rebuildable caches (`.venv`, `build/`, `dist/` and similar at the top of the checkout; `node_modules`, `__pycache__` anywhere), such as `.env` or a local database, even inside a folder called `dist` (`--delete-ignored` overrides; the GUI lists the files, asks a second time, and refuses if new files appeared since). Provider keys and `~/.plumbnote` settings are never touched.
- `install.ps1`, Update PlumbCenter and the desktop-build update of an app only unpack a zip whose SHA-256 matches the one published with the release. `install.ps1` refuses to replace a folder it did not create.
- Installing an app means running its code. The hub fetches it over HTTPS from the official repository; it does not verify commit or tag signatures. The GUI asks before Install and before Set up.
- **Set up** trusts the app and its dependencies: it runs `pip install -e .` in `<app>/.venv` (or `-r requirements.txt`), which resolves unpinned packages from PyPI and runs their build scripts, and `npm ci` for a Node app. `--ignore-scripts` only skips npm install scripts; the app's own code still runs when you launch it.
- API keys are entered in the GUI or through `providers set-key` (prompt or stdin). They are never accepted as command-line arguments and are not passed to the apps the hub starts; each app reads the OS keyring itself.
- `mcp setup` only adds its own entries to a client config: it keeps every other key and server, writes a `.bak` first, and changes nothing when the file is not valid JSON. To find which apps support MCP, `--all` starts each installed app's `mcp` server once and sends `initialize` (20 s limit).
- The hub opens no network listener. Long-running apps you start (for example PlumbCheck Studio) are separate processes that choose their own port.
- Logs can hold private launch links (PlumbCheck Studio prints a session token). The log viewer shows raw output, so do not share screenshots or copies of logs.

## GitHub Action

Fail CI when a Plumb app your project depends on stops running:

```yaml
- uses: actions/setup-python@v5
  with:
    python-version: "3.12"
- uses: plumbnote/plumbcenter@main
  with:
    apps: plumbscout
    install-from: action   # until 1.3.0, the first release with `check`, is on PyPI
```

It installs the apps at their latest release, runs their demos, and writes a job summary, a pull request
comment and HTML, JSON, JUnit and Markdown reports. See [docs/GITHUB_ACTION.md](docs/GITHUB_ACTION.md).

## Community

[Contributing](CONTRIBUTING.md) · [Support](SUPPORT.md) · [Roadmap](ROADMAP.md) ·
[Code of conduct](CODE_OF_CONDUCT.md) · [Security](SECURITY.md) · [Privacy](docs/PRIVACY.md) ·
[Blog](https://plumbnote.github.io/plumbcenter/blog.html) · [Benchmark](docs/BENCHMARK.md)

## More from Plumbnote

- **[PlumbDoctor](https://github.com/plumbnote/plumbdoctor)**: finds the first broken handoff in a failed automation run and proves the fix.
- **[PlumbScout](https://github.com/plumbnote/plumbscout)**: watches a supplier's price list and tells you what changed.
- **[PlumbStudio](https://github.com/plumbnote/plumbstudio)**: turns one product brief into reviewed, scheduled marketing copy, kept on your machine.
- **[PlumbGate](https://github.com/plumbnote/plumbgate)**: allows, denies or holds an AI agent's tool call for human approval, with a tamper-evident log.
- **[PlumbCode](https://github.com/plumbnote/plumbcode)**: when one AI coding CLI hits its limit, hands the task to the next in the same working tree.
- **[PlumbBridge](https://github.com/plumbnote/plumbbridge)**: turns an OpenAPI description into tools an AI agent can call, as a local MCP server.
- **[PlumbCheck](https://github.com/plumbnote/plumbcheck)**: unit tests for what your AI agent *does*: tool calls, approvals and prompt injection, replayed from fixtures in CI.
- All projects: [github.com/plumbnote](https://github.com/plumbnote) · [plumbnote.com](https://plumbnote.com)

## License

MIT. See [LICENSE](LICENSE).

Built by [Plumbnote](https://plumbnote.com).
