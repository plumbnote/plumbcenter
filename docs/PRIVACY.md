# Privacy

PlumbCenter has **no telemetry**: no analytics, no crash reporting, no usage statistics, no account
and no server of its own. It opens no network listener. Everything it stores stays on your machine.

## What goes over the network, and when

PlumbCenter only uses the network when you ask for something that needs it:

| When | Where | What is sent |
|---|---|---|
| `install`, `update` (CLI or the Install/Update buttons) | `api.github.com` | A request for the app's latest release, unless you pass `--tag` or `--main` |
| `install`, `update` | `github.com` (git over HTTPS) | `git clone` / `git fetch` of `github.com/plumbnote/<app>` |
| `setup` | PyPI (`pypi.org`) or the npm registry | `pip install` / `npm ci` download the app's dependencies |
| `updates --refresh`, the Updates page (when you open it or click Check for updates), Settings > Check for updates, `gui --check-updates` | `api.github.com` | One request per app (and one for PlumbCenter) for its latest release |
| Download on the Updates page (Windows) | `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com` | Downloads PlumbCenter's release zip and its `.sha256`; saves it, never runs it |
| `list --remote` | `api.github.com` | Each app's star count and latest release |
| `providers health`, Check health, Test connection | Each enabled provider's documented endpoint (for example `api.openai.com`) | One `GET` with your key for that provider only. No prompt, no model call |

Requests to GitHub are anonymous (no token) and carry the User-Agent `plumbcenter` or
`plumbcenter-updater`. GitHub and the providers see your IP address, as with any web request.

Things that never touch the network: `status`, `check` (without `--demo`), `list`, `info`, `ps`,
`logs`, `stop`, `guide`, `diagnostics`, `providers list`, `providers set-key`, `providers
set-default`, the MCP server (`plumbcenter mcp`) and `mcp setup`.

Apps you install and run are separate programs with their own network behaviour; `check --demo`,
`run`, `start` and `mcp setup --all` start them. See each app's own privacy notes.

## Turning update checks off

Release checks are never run in the background. You can still turn them off entirely, either way:

- **Setting:** `plumbcenter updates --disable` writes `"update_check": false` to
  `~/.plumbnote/settings.json` (`PLUMBNOTE_HOME` moves it). `plumbcenter updates --enable` turns
  them back on.
- **Environment variable:** `PLUMBNOTE_NO_UPDATE_CHECK=1` (any value except empty or `0`). Useful for
  managed machines and CI; it wins over the setting.

When off, `updates --refresh` exits 2 with a message, and the Updates and Settings pages show that
message instead of contacting GitHub. `install` and `update` still look up the latest release
unless you pass `--tag` or `--main`.

## What is stored on your machine

| What | Where |
|---|---|
| API keys | The OS credential store (keyring service `plumbnote`, account = provider id), or on Windows without a keyring a DPAPI-encrypted `~/.plumbnote/secrets/<id>.bin` |
| Provider settings (no keys) | `~/.plumbnote/providers.json` |
| Shared settings (theme, `update_check`) | `~/.plumbnote/settings.json` |
| Provider health history (no keys) | `~/.plumbnote/health-history.json` |
| The last update check, running processes and their logs | `~/.plumbnote/plumbcenter` (`.plumbcenter` in a source clone; `PLUMBCENTER_STATE` moves it) |
| Window size and the workspace root | Qt settings (on Windows the registry, `HKCU\Software\Plumbnote\PlumbCenter`) |
| Installed apps | `~/.plumbnote/apps` |

`plumbcenter diagnostics` writes a file only where you tell it, with keys, tokens, URL credentials and
your home path redacted. Nothing is sent anywhere; you choose whether to attach it to an issue.

Questions: open an issue at [github.com/plumbnote/plumbcenter](https://github.com/plumbnote/plumbcenter/issues),
or see [SECURITY.md](https://github.com/plumbnote/plumbcenter/blob/main/SECURITY.md) for anything sensitive.
