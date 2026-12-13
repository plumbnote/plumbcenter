# Troubleshooting

Start with:

```sh
plumbcenter status
```

It names each app's state and the one thing to do next. Errors are one line on stderr
(`plumbcenter: error: ...`); add `--debug` (or set `PLUMB_DEBUG=1`) to see the traceback of an
unexpected error.

## An app says `needs-setup` ("dependencies not installed")

```sh
plumbcenter setup <app>
```

## An app says `broken`

The reason column says why:

- **missing executable: node** (or `npm`, `python`): install it and make sure it is on `PATH`.
  PlumbCheck needs Node.js 22 or later.
- **not a clone of github.com/plumbnote/<app>**: PlumbCenter only runs official checkouts. Move the
  folder out of the apps folder, then `plumbcenter install <app>`.
- **before the rename**: an old checkout points at the previous repository URL;
  `plumbcenter update <app>` fixes it.

## `run`, `start` or `setup` says "<app> needs Python 3.x or newer"

The app's `requires-python` is newer than the Python PlumbCenter found. Install that Python and run
`plumbcenter setup <app>` again.

## `install` or `update --refresh` says "GitHub rate limit reached"

GitHub allows 60 anonymous API requests an hour per IP address. Wait, or skip the release lookup:

```sh
plumbcenter install plumbscout --tag v1.2.0
plumbcenter install plumbscout --main
```

## `update` refuses

`update` only fast-forwards an official, clean checkout. Commit or discard your changes in the app's
folder (`plumbcenter info <app>` shows the path), then try again.

## `uninstall` refuses

It found something of yours: uncommitted or unpushed work, a stash, or git-ignored files such as
`.env`. The message names the flag that overrides it (`--force`, `--delete-ignored`, `--foreign`).
Only use them once you have saved what you need.

## `providers set-key` fails on Linux

There is no unlocked Secret Service keyring. Install and unlock gnome-keyring or KWallet. PlumbCenter
has no plain-text fallback.

## `run` exits 3 with "timed out"

A run action is stopped after two minutes. Run the app's own command in its folder to see where it
hangs.

## `start` exits 1: already running

`plumbcenter ps` shows it; `plumbcenter stop <app>` ends it.

## `mcp setup` says the config "is not valid JSON"

PlumbCenter does not overwrite a file it cannot parse. Fix or remove it (the message names the
path), then run the command again. A `.bak` of the previous file is kept whenever it writes.

## My AI client does not show PlumbCenter

Restart the client after `plumbcenter mcp setup`. Check the server starts by itself:

```sh
plumbcenter mcp setup --print --client cursor
```

and run the command it prints in a terminal: it should wait for input. See
[Connect your agent](CONNECT_YOUR_AGENT.md).

## "update checks are turned off"

You (or your administrator) turned them off with `plumbcenter updates --disable` or
`PLUMBNOTE_NO_UPDATE_CHECK`. `plumbcenter updates --enable` turns the setting back on; unset the
variable for the other. See [Privacy](PRIVACY.md).

## Reporting a bug

```sh
plumbcenter diagnostics
```

writes `plumbcenter-diagnostics.json` with keys, tokens and your home path redacted (`.zip` if you
name the file `something.zip`). Read it, then attach it to an issue:
[github.com/plumbnote/plumbcenter/issues](https://github.com/plumbnote/plumbcenter/issues).
