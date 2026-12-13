# Changelog

## [1.3.3] - 2026-12-13

### Fixed
- Apps cards are full size from the first frame at 150% display scale: a card now tells the grid when
  its fonts and buttons change, so the grid no longer keeps a stale, too small height (1.3.2 cut every
  title row in half until a maximise and Refresh).
- Buttons on the Apps cards never truncate. The page shows two columns only when the widest card fits
  in one with all its buttons, and checks again when an app starts or stops.
- Update all shows Queued, Working... and Done again, and reads "Updating..." while it runs. An update
  check that ended during the batch rebuilt every row as "Update available".
- A desktop build shows the version stamped in its exe. The Apps & features entry can lag behind:
  PlumbStudio 1.3.2 showed v1.1.0.
- Update checks tell their failures apart. With no connection: "Can't reach GitHub. Check your internet
  connection and try again." When GitHub's limit of 60 checks an hour without a sign-in is used up, it
  says so and when it resets ("Try again after 20:23."), and never "unreachable". Other errors give
  their HTTP status. Release answers are cached
  for 10 minutes and then revalidated with an ETag, which does not count against the limit.
  `GITHUB_TOKEN`, `GH_TOKEN` or a signed-in `gh` raises the limit to 5000 an hour. The token stays in
  memory, is sent only to api.github.com, and is never written or logged.

## [1.3.2] - 2026-12-13

### Fixed
- "Update PlumbCenter" now replaces the installed app. Before, it restarted the old version without saying
  anything. Its helper ran inside the install folder (the Start Menu shortcut's working folder), which
  kept the folder in use. The helper now works outside it, and the installer's shortcut starts in your
  user folder.
- The next start says whether the update worked, or why it failed ("Nothing was changed").
- The PlumbCenter row shows download progress ("Downloading 40%") in place of "Working...".
- Apps cards are no longer squashed and clipped after a refresh, and they widen with the window again
  (a 1.3.1 regression).
- The first-run guided tour waits until the main window is on screen, and is marked as seen only once
  it has been shown. A window saved on a monitor that is no longer connected opens on the main screen.
- PlumbDoctor, PlumbGate, PlumbScout and PlumbStudio launch with `pythonw.exe`, so no empty console window
  opens next to them.
- Update also upgrades an app's own installer venv next to its checkout (the copy the Start Menu
  opens; PlumbGate's stayed at 1.2.0). The Updates page names that copy when it is older.
- `install.ps1` no longer prints a stray "10% 0.0 of 0.0 MB" line for the checksum file.

### Upgrade notes
- 1.3.0 and 1.3.1 still run the old update helper. If "Update PlumbCenter" restarts the same version,
  close PlumbCenter and run the one-line `install.ps1` again.

## [1.3.1] - 2026-12-13

### Fixed
- Quitting PlumbCode's or PlumbBridge's TUI closes its console window; it no longer leaves an empty `cmd`
  window behind. The window stays open only when the app fails, e.g. to show the `pip install ...[tui]` hint.
- Update reinstalls an app's dependencies when it was set up (it has a `.venv`), so a release that adds one
  (1.3.0 added `plumbnote-common`) no longer fails at Launch with `ModuleNotFoundError`.
- When an app has a desktop build in `%LOCALAPPDATA%\Programs` as well as a checkout, Update also updates
  that build (download, SHA-256 check, swap), and the card and the Updates page show its version: it is
  the one Launch opens.
- An app that exits with an error within about 5 seconds of Launch shows a red notice with View log,
  instead of failing silently.
- A card's Running and Stop state, and the header's "N running", follow the same process table as the
  Processes page and update within 2 seconds when an app closes. The first click on a card after
  switching windows is no longer lost.
- The footer "? Guide" is a button, and the guided tours open once on first run.
- The Anthropic default model is `claude-sonnet-5-5`.
- `install.ps1` prints download progress, and the exe smoke test removes its `%TEMP%\plumbcenter-smoke-*`
  folder.

### Added
- Updates: **Update all** updates every installed app with a newer release, one at a time. Each row shows
  Queued, Working, Done or Failed, one notice sums it up, and the Apps cards refresh after each update.

## [1.3.0] - 2026-12-13

### Upgrade notes
- `install.ps1` now installs the Windows desktop app to `%LOCALAPPDATA%\Programs\PlumbCenter`. A pipx, uv or
  `install.sh` install keeps working; update it with `pipx upgrade plumbcenter` or `uv tool upgrade plumbcenter`.
- The one-line `install.sh` and the pipx archive install the `v1.3.0` release.

### Fixed
- The packaged app no longer flashes a console window each time it runs `git`, `tasklist` or Python. Every
  subprocess call passes `CREATE_NO_WINDOW`, and a test fails if a new one leaves it out.
- Apps installed outside PlumbCenter (a desktop build, pip, pipx or uv) no longer show as "Not installed": the
  card says "Installed outside PlumbCenter" with Launch and Stop. PlumbCheck's Launch opens its desktop build
  when one is installed. PlumbCode and PlumbBridge get "Open in terminal".
- The guided tours and `docs/INSTALLING_APPS.md` describe Launch, Open in terminal and outside installs,
  including their Update button.

### Changed
- CI actions: `actions/checkout` 7.0.1, `actions/setup-python` 7.1.0, `actions/upload-artifact` 7.0.2 and
  `actions/download-artifact` 8.0.2.
- New look built on the shared Plumbnote design system (`plumbnote-common` 0.2.1): bundled Inter and
  JetBrains Mono fonts, Lucide icons, quieter cards with one action row, and soft status badges that pass
  WCAG AA in both themes. Below 860 px the apps grid uses one column, so buttons no longer get cut off.
- Clear empty, loading and error states: cards say "Checking the workspace" until the first scan
  finishes, a failed scan shows a banner with Retry, and an empty Processes page says what to do.
- Faster start: the packaged app's window appears about 0.9 s (39%) sooner (docs/PERFORMANCE_AUDIT.md). The keyring loads
  in the background, Providers loads when you open it, and the
  stylesheet names one font family, so Qt no longer scans every installed font.

### Added
- PlumbCenter is now an installed Windows app. `install.ps1` downloads the release zip and checks its SHA-256,
  then installs to `%LOCALAPPDATA%\Programs\PlumbCenter`, per user. It adds a Start menu shortcut and an
  Apps & features entry with Uninstall. Releases publish `install.ps1` next to the zip and its `.sha256`.
- "Update PlumbCenter": the installed app updates itself. It downloads the latest release and verifies its
  SHA-256 (a mismatch stops the update), then a hidden helper swaps the folder after PlumbCenter exits and
  restarts it.
- Start menu shortcuts for the apps, so Windows search finds them. Install (and Set up) adds one, and
  Uninstall removes it. An app installed another way gets an "Add to Start menu" button. Terminal apps
  (PlumbCode, PlumbBridge) open a console running their full-screen app.
- Updates now include apps installed outside the workspace (desktop build, `uv tool`, `pipx` or a private
  venv). They compare the installed version with the GitHub release and PyPI, and update the same way the
  app was installed.
- Launch for PlumbCode and PlumbBridge: opens `plumbcode tui` / `plumbbridge tui` in a console window (also for
  copies installed outside PlumbCenter). Set up installs their `tui` extra; without it the window shows the
  `pip install` hint and stays open. "Open in terminal" is still there as the fallback.
- `plumbcenter check [apps] [--demo]`: can these apps run here? One result per app as text, JSON, Markdown,
  HTML or JUnit XML (`--format`, and `--out FILE` once per report; the extension picks the format). Exits 1
  when an app fails. The JSON shape is `plumbcenter/schema/check-report.schema.json`.
- A GitHub Action (`action.yml`): installs PlumbCenter from PyPI and the apps you list, runs `check --demo`,
  and writes a job summary, an artifact with all four reports and one pull request comment.
- Guided tours: `?` (or F1) in the desktop hub opens them and moves the window to each screen they explain;
  `plumbcenter guide [tour]` prints the same steps.
- The MCP server now has resources (the guides in `docs/`, the examples, the guided tours, the report schema
  and the skill), three prompts (`get-started`, `fix-app`, `connect-agent`), `instructions` in its
  `initialize` reply, and a `get_reference` tool for clients that only support tools.
- A Claude Code plugin and marketplace (`/plugin install plumbcenter --marketplace plumbnote/plumbcenter`)
  and an MCP Registry entry (`server.json`, `io.github.plumbnote/plumbcenter`), published after PyPI.
- Turn every GitHub release check off with `plumbcenter updates --disable` (`"update_check": false` in
  `~/.plumbnote/settings.json`) or `PLUMBNOTE_NO_UPDATE_CHECK=1`.
- Guides in `docs/` (quickstart, connect your agent, installing apps, providers and keys, processes,
  reports, the Action, troubleshooting, privacy), runnable `examples/`, a docs site with a blog and a
  benchmark page, and SUPPORT, ROADMAP, CODE_OF_CONDUCT, CODEOWNERS and issue and pull request templates.
- A System theme that follows the OS. `settings.json` `theme` may now be `"system"`; older apps ignore it.

## [1.2.0] - 2026-12-13

### Upgrade notes
- Needs Python 3.11 or newer (3.9 and 3.10 are end-of-life).
- Exit codes follow the table shared by all Plumb apps (README, "Exit codes"): `1` a safety check refused or
  something is broken (`status` exits 1 when an installed app is broken), `2` usage or input error, `3`
  runtime error, `130` Ctrl-C. Before, every failure exited `1`. `--debug` or `PLUMB_DEBUG` shows tracebacks.
- A checkout whose origin is still the old personal GitHub account (before the move to the `plumbnote`
  organisation) is no longer trusted: that account is unregistered and anyone could claim it. Run, start and
  Set up refuse it; `plumbcenter update <app>` points it at `github.com/plumbnote/<app>` before it fetches.
- The one-line installers install the `v1.2.0` release instead of `main`.

### Added
- Use PlumbCenter from Claude, Cursor, VS Code and terminal agents: `plumbcenter mcp` (read-only MCP server,
  tools `list_apps` and `app_status`), `plumbcenter mcp setup --client ...` and a Claude skill
  (`plumbcenter skill install|path`). The Windows exe answers `PlumbCenter.exe mcp` and `skill path` too.
- `plumbcenter status [--json]`: every app's state and the one command to run next, with no network.
- `setup`, `uninstall` (refuses to delete unsaved work unless told), `--version`, `providers set-key`
  (prompt or stdin, never an argument) and `diagnostics`.
- Launch PlumbDoctor, PlumbGate, PlumbScout and PlumbStudio windows from the hub as tracked processes.
  PlumbBridge is listed.
- One-line installers for Windows, macOS and Linux.
- Release builds make an unsigned MSIX package for Microsoft Store submission (docs/MICROSOFT_STORE.md),
  and a PyPI publish workflow.

### Security
- Install, update, run and Set up only use checkouts of the official repository, at its latest release tag.
  `update` only fast-forwards and refuses a branch that tracks another remote.
- Provider keys are stored under the shared contract names (keyring service `plumbnote`, account `<id>`;
  DPAPI fallback `secrets/<id>.bin` on Windows); older names are moved on first read. On Linux without a
  keyring, `set-key` refuses and says how to get one; there is no plain-file fallback.
- The hub's own download needs a published SHA-256; credentials in origin URLs are never shown; the provider
  test refuses redirects that would resend a key; diagnostics bundles are redacted.
- The Windows bundle ships the LGPL-3.0 text for Qt/PySide6 and a `THIRD_PARTY_NOTICES` file.

### Fixed
- On Windows one failed process check no longer forgets a running app (three failed checks in a row are
  needed); the log viewer reads only the last 2 MB, so a huge log cannot freeze the window; `set-key` with
  stdin from `NUL` exits 2 instead of waiting.
- Many smaller fixes to install, update, uninstall, health and the settings file; see the pull requests
  on GitHub for details.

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

[1.2.0]: https://github.com/plumbnote/plumbcenter/releases/tag/v1.2.0
