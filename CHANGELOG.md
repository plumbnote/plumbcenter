# Changelog

No PlumbCenter version has been tagged or published as a GitHub Release yet. The dates below
are when each version was prepared on `main`.

## 1.2.0 - unreleased

### Upgrade notes (breaking)
- Exit codes follow the table shared by all Plumb apps (README, "Exit codes"): `1` when a safety check refuses (uninstall, update, run of a foreign checkout, a declined prompt) or `providers health` finds a provider down, `2` for usage and input errors (unknown or not-installed app, bad flags or config), `3` for runtime errors (network, git, missing tool, credential store, internal), `130` on Ctrl-C. One-line errors are printed as `plumbcenter: error: <message>`. `run` passes the app's own exit code through. Before, every failure exited `1`. `--debug` / `PLUMB_DEBUG=1` prints the traceback of an unexpected error.

### Added

- `plumbcenter mcp`: a read-only MCP server on stdio (stdlib only) with `list_apps` and `app_status`. `plumbcenter mcp setup --client {claude-desktop,cursor,gemini,claude-code,codex,opencode,vscode}` writes or prints the client config; `--all` also connects every installed Plumb app whose own `mcp` server answers. `plumbcenter skill install|path` ships a Claude skill. `status --json` rows also carry `installed`, `running` and `update`.
- `plumbcenter status [--json]`: one line per app with its state and the command to run next (install, set up, update, or how to fix a broken checkout). It makes no network call and exits 1 when an installed app is broken. The Apps page cards show the same advice as a "Next:" line.
- `plumbcenter setup <app>`: the CLI twin of the Set up button.
- `plumbcenter --help` has a one-line description, examples and the exit-code table.
- **Uninstall** (`plumbcenter uninstall <app>`, and an Uninstall button on each installed card). It asks first, refuses while the app is running, and refuses to delete uncommitted changes, unpushed commits and stashes unless `--force`, git-ignored files such as `.env` unless `--delete-ignored`, and folders the hub did not install unless `--foreign`.
- **Launch**: PlumbDoctor, PlumbGate, PlumbScout and PlumbStudio open their real desktop window from the hub (`plumbcenter start <app>`, or Launch on the card) as a tracked process with Stop and Logs. PlumbCode gets its `demo`.
- `plumbcenter --version`, `plumbcenter providers set-key <provider>` (hidden prompt or stdin, never an argument) and `plumbcenter diagnostics [file]`.
- **Set up** now installs what the apps really use: `pip install -e .[extras]` into `<app>/.venv` for pyproject apps, `npm ci --ignore-scripts` for PlumbCheck. Actions use the app's `.venv` when it exists.

### Changed

- README opens with Install (one command per OS, plus pipx), First run (`plumbcenter status`, no account, key or network) and Next steps. The installers end with "First run: plumbcenter status". On a machine with nothing installed, `status` says which app to try first.
- "unknown app" errors list the known app ids, and "not installed" errors name the app and the install command.
- `providers set-key` refuses an unknown provider before it asks for the key, and `providers set-default` lists the known app ids on a typo.
- All repository URLs use the `plumbnote` GitHub organisation (was `stepan4002`). Existing checkouts whose origin is one of the old repositories are still accepted; `update` first points their `origin` at `github.com/plumbnote/<app>`, because the old account name is no longer registered and must never serve a fetch. `update` only fast-forwards (to the latest release tag, or to `origin/<branch>` when the app has no release) and refuses a branch that tracks another remote.
- A pip/pipx/exe-installed hub keeps apps in `~/.plumbnote/apps` and its state in `~/.plumbnote/plumbcenter`. Before, both landed inside the Python environment (`venv/Lib`, `site-packages`). Running from a git clone still uses sibling folders.
- PlumbBridge is listed again now that its repository is public: `tools` prints the tool definitions for its demo OpenAPI fixture and `demo` runs its MCP round trip. It has no window.
- `update` refuses a checkout whose `origin` is not the official repository.
- Error toasts stay until dismissed. Install, update and uninstall errors say what to do next.
- A freshly installed app is "Healthy" (a missing `.venv` is no longer a warning). The Apps filters are All / Installed / Available.

### Security

- Run, Launch and Set up only run checkouts whose `origin` is the official repository. Before, any folder with an app's name under the apps folder (for a source clone: its parent folder) was executed.
- An app card is no longer "Healthy" when Launch would refuse it: a checkout whose `origin` is not official, or a Python older than the app's `requires-python`, is an error on the card.
- The shared `settings.json` is never overwritten when it cannot be read or parsed: changing the theme left every other app's keys wiped. The file is left as it is and the hub shows a warning; a valid file is merged key by key and replaced atomically, as before.
- A Windows DPAPI key file left as `secrets/<id>.dpapi` is renamed to `secrets/<id>.bin` when read, and removed when a new key is saved, so no sibling app can read a rotated key from it.
- Credentials in a checkout's origin URL are removed before comparison and from every error message; the diagnostics redactor also scrubs `scheme://user:pass@`.
- Install and update go to the app's latest GitHub release tag (default branch only when there is no release; `--tag` / `--main` on the CLI) and report the commit. "Update to vX" no longer pulls whatever is on `main`. A checkout past its release shows "Not a release", not "Up to date".
- The hub's own download needs a published SHA-256 (fails closed without one), is Windows-only, and gets the Mark-of-the-Web. The UI says this checks integrity, not authorship (the exe is not code-signed).
- The GUI asks before Install and Set up, and names what they download and run.
- Provider keys are stored under the contract name (keyring username and DPAPI file `secrets/<id>.bin` = the provider id), which PlumbDoctor and PlumbStudio read. Keys saved by earlier versions as `provider.<id>` are moved on first read. `providers.json` records the backend actually used (`keyring` or `dpapi`).

### Fixed
- On Windows a single failed process check (for example a `tasklist` timeout) no longer makes `status`, `start` or `stop` forget an app that is still running; the record is dropped only once the process is known to be gone.
- The log viewer, the Processes page and `status` read at most 256 KB of an app's log, so a huge log no longer freezes the window.
- `providers set-key` with stdin redirected from `NUL` on Windows no longer waits on the console: it exits 2 with "no key on stdin".
- `PLUMB_DEBUG` turns on tracebacks for any value except empty or `0`, as in the other Plumb apps.

- On Linux/macOS without a working keyring, `providers set-key` said the key was saved while it was only kept in memory. It now refuses with "no OS credential store found" (exit 3).
- A `git clone` that timed out left a half-cloned folder that looked installed; it is removed.
- The provider connection test no longer follows a redirect from https to http (or to another port) on the same host, which re-sent the API key.
- A checkout whose version is a bare commit id (no tag reachable) is "installed version unknown", not a random version number.
- After `update`, `status` and the Apps card no longer keep saying an update is available from the old cached check.
- A checkout with a broken `.git` inside another repository no longer shows that repository's commit and changes.
- The Updates page shows the notice when an install fell back to the default branch.

- Uninstall deleted git-ignored user files inside folders named `dist`, `build`, `.cache` and the like (for example `exports/dist/customers.db`) without `--delete-ignored`. Only top-level build folders count as caches now. Files created after the GUI's second prompt make the uninstall refuse.
- `update` merged even when `git fetch` failed.
- A timed-out `run` left the app's child processes running (Windows venv launchers); the whole tree is killed now.
- The process table could lose a record when the GUI and CLI wrote it at the same time; writes are serialised with a lock file.
- Health said "Healthy" in the packaged exe when Python was missing. Apps whose `requires-python` is newer than the Python found are refused with a clear message.
- `stop` on an app that is not running said "stopped"; it now says it was not running.
- `updates --refresh` ignored `--root`.
- `github_metadata` cached failures for 10 minutes and made a second request after the first failed.
- A pip-installed hub inside some other project's repo reported that repo's git state as its own.
- The one-line installers 404'd when `-Ref`/`PLUMBCENTER_REF` was a tag.
- The window title repeated "PlumbCenter".
- A failed `git clone` crashed with `'NoneType' object has no attribute 'exists'` instead of showing git's error.
- The Updates page said "installed version unknown" for apps that are simply not installed.
- With keyring's null backend selected, a saved API key was silently dropped. The hub now falls back to the per-user DPAPI file, and `providers set-key` fails if the key cannot be read back.

## 1.1.0 - prepared 2026-11-30, never tagged

### Added

- **One-line installers**: `install.ps1` for Windows PowerShell and `install.sh` for macOS/Linux. They use `pipx`, then `uv`, then a private venv; no sudo, no shell-profile edits, and no downloaded binary is executed.
- **Provider health/quota history**: each health sweep appends a redacted snapshot to `~/.plumbnote/health-history.json` (state, latency, quota only; no keys, URLs, or messages). `plumbcenter providers health` runs and records a sweep; `--history N` shows the rollup.
- **App update metadata cache**: update checks are saved locally in PlumbCenter's state folder (`update-cache.json`; `PLUMBCENTER_STATE` overrides) with the last-checked time, release dates, and asset names. `plumbcenter updates` reads the cache; `--refresh` checks GitHub and rewrites it.
- **Startup flags**: `plumbcenter gui --minimized` opens in the tray/minimized state, and `--check-updates` checks for updates on launch.
- **Command palette** (Ctrl+K): fuzzy-search every page, theme switch, refresh/update/health checks, diagnostics export, and Open/Start for installed apps.
- **Persistent geometry**: window size/position and the Processes splitter are restored on launch.
- **Theme sync**: the Dark/Light switch writes `theme` to `~/.plumbnote/settings.json` (other keys are preserved) and the hub adopts a theme written there by another app within about a second. See `docs/SETTINGS-CONTRACT.md`.
- **Diagnostics bundle**: Diagnostics > Export bundle saves a `.zip` or `.json` with versions, app health, providers (no keys), processes and log tails. Keys, tokens, `#auth=` launch links and your home path are redacted.
- **System tray** quick-launch menu (show/hide, start an installed app's long-running action, Processes, Updates, Quit). Skipped silently where the OS has no tray.

- **Updates page**: checks GitHub Releases for PlumbCenter and the seven Plumbnote apps (`plumbcenter/updater.py`). One click updates an installed app (`git pull --ff-only`, refuses a dirty tree), installs a missing one, or downloads the hub's release zip and verifies its SHA-256. Downloads go only to GitHub hosts over HTTPS, are size-capped, and are never executed.
- **Processes page**: live table of apps started from the hub, with Stop, Restart, Open and a live log tail. New `runner.restart`.
- **Provider health card** on the Providers page: pings each enabled provider in parallel and shows latency, plus a quota line where the provider exposes one (OpenRouter). Other providers say "not exposed" rather than guessing.
- `.github/workflows/release.yml`: pushing a `vX.Y.Z` tag runs the tests, builds and smoke-tests the exe, and publishes the zip and a `.sha256` file to a GitHub Release. (No tag has been pushed yet.)
- `CONTRIBUTING.md` and `SECURITY.md`.
- `packaging/build.ps1` reads the version from `plumbcenter/__init__.py` and writes a `.sha256` sidecar; `tests/test_version_consistency.py` keeps the version strings in sync.

### Changed

- Package, app, and Windows exe versions are 1.1.0.
- Sidebar now has six pages (Ctrl+1 to Ctrl+6).
- The shared settings file wins over the hub's own saved theme at startup.
- Tests run against a throwaway `PLUMBNOTE_HOME` so they never touch the real `~/.plumbnote`.

## 1.0.0 - prepared 2026-11-26, never tagged

### Added

- Native desktop hub for the seven Plumbnote apps (Apps, Providers, Settings, Diagnostics).
- Shared provider configuration in `~/.plumbnote/providers.json`. API keys stay in the OS keyring (DPAPI file fallback on Windows) and are never written to JSON.
- `runner.setup_venv` and `runner.health` for per-app virtualenvs and install checks.
- `discovery.self_status` for the hub checkout versus the GitHub latest release.
- CLI: `plumbcenter gui`, `plumbcenter providers list`, `plumbcenter providers set-default`.
- PyInstaller `packaging/build.ps1` with icon, version metadata and an exe launch smoke test (`--smoke-test`), plus GitHub Actions CI (Ubuntu and Windows, offscreen Qt).
- Cross-app tests: discovery, launch and shared `providers.json` for the sibling apps; the key never reaches the file or app output.
- Accessible names on every input and the theme toggle.
- `scripts/capture_screenshots.py` regenerates the docs screenshots from a neutral demo workspace.

### Changed

- Package version is 1.0.0. Dependencies are PySide6-Essentials and keyring.

### Removed

- The legacy local web hub: `plumbcenter serve`, `web.py`, `static/` and its tests. The hub is native-only. Per-app start and stop of registry `serve` actions (for example PlumbCheck Studio) is unchanged.

### Known limitations

- Kilo's `GET /models` is public, so a 200 does not prove the key is valid. Z.ai documents no models-list endpoint, so its test probes `GET /models` and the default model is `glm-4.6`.
- PlumbScout does not read `~/.plumbnote/providers.json` yet.
- The Windows build warns that optional Qt6WebEngine, Pdf and VirtualKeyboard DLLs are absent from PySide6-Essentials. The window launches; the hub uses none of them.
