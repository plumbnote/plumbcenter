# PlumbCenter

One window (and one CLI) for the Plumbnote open-source apps: see what exists, install it,
launch it, update it, remove it, and enter your AI provider keys once for all of them.
For anyone trying PlumbCheck, PlumbCode, PlumbDoctor, PlumbGate, PlumbScout or PlumbStudio.

## Try it in two minutes

Needs Python 3.11+ (the hub runs on 3.9, PlumbDoctor needs 3.11) and git. No account and no API key.

```sh
pip install "plumbcenter @ https://github.com/plumbnote/plumbcenter/archive/refs/heads/main.tar.gz"
plumbcenter list                      # the catalogue: nothing installed yet
plumbcenter install plumbdoctor       # git clone from github.com/plumbnote into ~/.plumbnote/apps
plumbcenter run plumbdoctor demo      # the app's bundled demo, output in your terminal
plumbcenter start plumbdoctor         # launch the app window; `plumbcenter ps` / `stop plumbdoctor`
plumbcenter uninstall plumbdoctor     # asks first; refuses if the folder holds anything of yours
plumbcenter gui                       # the same, with buttons
```

## Install (one line)

**Windows PowerShell**

```powershell
irm https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.ps1 | iex
```

**macOS / Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.sh | sh
```

The installer prefers `pipx`, then `uv`, then a private virtualenv. It never needs sudo or admin
rights, does not edit your shell profile, and does not run a downloaded binary. Then launch with:

```sh
plumbcenter gui
```

Prefer to manage it yourself? `pipx install
"plumbcenter @ https://github.com/plumbnote/plumbcenter/archive/refs/heads/main.tar.gz"` (or
`pip install -e ".[dev]"` for development), or download the Windows `.exe` zip from
[Releases](https://github.com/plumbnote/plumbcenter/releases/latest).

![Apps page](docs/screenshots/apps-dark.png)

Version 1.2.0 (prepared, not yet released). Python 3.9+. The hub UI is PySide6. Provider API keys go in the OS keyring
(`keyring`, with a per-user DPAPI file fallback on Windows). Keys are never written to
`providers.json`, logs, or the screen.

`plumbcenter-gui` is the windowed entry point. Apps are git checkouts in `~/.plumbnote/apps`
(when you run PlumbCenter from a clone of this repo: the clone's sibling folders, e.g.
`../plumbdoctor`). Point at another folder with `--root DIR`, `PLUMBCENTER_HOME`, or Settings.
Provider settings live in `~/.plumbnote/providers.json` (`PLUMBNOTE_HOME`).

An app launches with PlumbCenter's own Python, which already has Qt and keyring. **Set up** is
optional: it gives the app its own `.venv` (`pip install -e .`), or runs `npm ci` for PlumbCheck.
PlumbCheck needs Node.js 22+.

## Commands

| Command | What it does |
|---|---|
| `plumbcenter gui [--minimized] [--check-updates]` | Open the desktop hub; optionally start minimized or check updates on launch |
| `plumbcenter list [--json] [--remote]` | Catalog and install status |
| `plumbcenter info <app>` | One app |
| `plumbcenter --version` | Print the version |
| `plumbcenter install <app>` / `update <app>` / `update --all` | Clone or fast-forward |
| `plumbcenter uninstall <app> [--yes] [--force] [--delete-ignored] [--foreign]` | Delete the checkout. Refuses uncommitted or unpushed work (`--force`), git-ignored files such as `.env` (`--delete-ignored`), and folders the hub did not install (`--foreign`) |
| `plumbcenter updates [--json] [--refresh]` | Cached update metadata; `--refresh` checks GitHub |
| `plumbcenter run <app> [demo]` | Run a short action |
| `plumbcenter start` / `stop` / `ps` / `logs` / `open` | Long-running actions |
| `plumbcenter providers list [--json]` | Providers. Keys are never printed |
| `plumbcenter providers health [--json] [--history N]` | Ping enabled providers and record history |
| `plumbcenter providers set-key <provider>` | Save an API key from a hidden prompt or piped stdin (never an argument) |
| `plumbcenter providers set-default <app> <provider\|none>` | Per-app default provider |
| `plumbcenter diagnostics [file.json\|file.zip]` | Write a redacted diagnostics bundle |

Exit codes: `0` ok, `1` the command failed, `2` usage error or unknown app.

## Providers

OpenAI, Anthropic, Google Gemini, OpenRouter, Groq, Z.ai, Ollama, and Kilo. Ollama is local
(`http://127.0.0.1:11434`) and does not need a key. Cloud base URLs must be HTTPS. Connection
tests are cheap GETs to each provider's documented endpoint. Z.ai's docs publish chat
completions, not a models list. Kilo's documented `GET /models` does not require a key. Those
two limits are noted on the probe result.

## Works with

| App | Found and launched by the hub | Reads `~/.plumbnote/providers.json` |
|---|---|---|
| PlumbCheck | yes (`studio`, `demo`; needs Node.js) | not applicable |
| PlumbDoctor | yes (`app` window, `demo`) | yes: default provider and key from keyring service `plumbnote` |
| PlumbStudio | yes (`app` window, `demo`) | yes |
| PlumbGate | yes (`app` window, `demo`) | metadata only, never keys |
| PlumbCode | yes (`demo`; it is a CLI, there is no window) | yes (`plumbcode wizard`) |
| PlumbScout | yes (`app` window, `demo`) | not yet |
| PlumbBridge | yes (`tools`, `demo`; it is a CLI and MCP stdio server, there is no window) | not applicable |

See [docs/PROVIDERS-CONTRACT.md](docs/PROVIDERS-CONTRACT.md) for the file format.

## Updates, processes, provider health

- **Updates** checks GitHub Releases for the hub and every app. Update an installed app, install a missing one,
  or download the hub's release zip (checksum verified when published). The last check is cached locally with
  release dates and asset names; `plumbcenter updates` prints it without network. Nothing runs without you.
- **Processes** lists apps you started from the hub: stop, restart, open, and tail the log live.
- **Providers > Provider health** pings each enabled provider and shows latency; quota appears only where the
  provider exposes it (OpenRouter today). Each sweep is added to a redacted local history so flapping providers
  are visible; `plumbcenter providers health --history 5` prints the rollup.

- **Ctrl+K** opens the command palette. Window size and the Processes splitter are remembered.
- **Theme** (Ctrl+T or Settings) is written to `~/.plumbnote/settings.json`; the hub follows changes other apps
  make to that file. Whether a sibling app reads it is up to that app (see `docs/SETTINGS-CONTRACT.md`).
- **Diagnostics > Export bundle** makes a redacted `.zip`/`.json` you can attach to a bug report. Review it first.
- A **system tray** icon offers quick launch for installed apps when the OS has a tray.

Releases: push a `vX.Y.Z` tag and the `Release` workflow builds the Windows exe and publishes it. See
[CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Screenshots

Regenerate with `QT_QPA_PLATFORM=offscreen python scripts/capture_screenshots.py`. The script
uses a throwaway demo workspace, so no user name or local path appears in the images.

## Build

`packaging/build.ps1` makes a one-folder windowed app in `dist/PlumbCenter/`, zips it, and prints the
SHA256. It then launches the exe once with `--smoke-test` and checks the version metadata.

## Tests

```sh
python -m pytest
```

Set `QT_QPA_PLATFORM=offscreen` for GUI tests. No network and no real API keys. Tests use the
sentinel `sk-test-SENTINEL`.

## Safety

- Only `https://github.com/plumbnote/<app>.git` is cloned, and nothing runs through a shell.
- `update` refuses a dirty checkout, refuses a checkout whose `origin` is not the official repository or whose branch tracks another remote, and only fast-forwards to `origin/<branch>`.
- `uninstall` asks first and refuses while the app runs. It only deletes folders the hub cloned itself (`--foreign` overrides; when you run the hub from a source clone, the sibling folders are your own checkouts). It refuses uncommitted changes, unpushed commits on any branch or a detached HEAD, and stashes (`--force` overrides), and git-ignored files outside `.venv`, `node_modules` and build caches, such as `.env` or a local database (`--delete-ignored` overrides; the GUI lists the files and asks a second time). Provider keys and `~/.plumbnote` settings are never touched.
- Installing an app means running its code. The hub fetches it over HTTPS from the official repository; it does not verify commit signatures.
- **Set up** runs `pip install -e .` in `<app>/.venv` (or `-r requirements.txt`), and `npm ci --ignore-scripts` for a Node app.
- API keys are entered in the GUI or through `providers set-key` (prompt or stdin). They are never accepted as command-line arguments and are not passed to the apps the hub starts; each app reads the OS keyring itself.
- The hub opens no network listener. Long-running apps you start (for example PlumbCheck Studio) are separate processes that choose their own port.
- Logs can hold private launch links (PlumbCheck Studio prints a session token). The log viewer shows raw output, so do not share screenshots or copies of logs.

Built by [Plumbnote](https://plumbnote.com).
