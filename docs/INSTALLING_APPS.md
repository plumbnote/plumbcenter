# Installing, updating and removing apps

Each Plumb app is a git checkout of `https://github.com/plumbnote/<app>` in your apps folder.

## Where apps go

- Default: `~/.plumbnote/apps` (set `PLUMBNOTE_HOME` to move `~/.plumbnote`).
- `PLUMBCENTER_HOME=<dir>` or `--root <dir>` points at another folder for one shell or one command.
- When you run PlumbCenter from a source clone of this repository, the clone's sibling folders are used.
- In the desktop hub: Settings > Workspace root.

```sh
plumbcenter list            # every app, installed or not, with version, branch and path
plumbcenter info plumbscout # one app
```

## Install

```sh
plumbcenter install plumbscout                 # the latest GitHub release
plumbcenter install plumbscout --tag v1.2.0    # a specific release
plumbcenter install plumbscout --main          # the default branch, not a release
```

Only the official repository is cloned, over HTTPS. Installing an app means you will run its code;
PlumbCenter does not verify tag signatures. In the desktop hub, Install asks first.

## Set up

```sh
plumbcenter setup plumbscout
```

Creates `<app>/.venv` and runs `pip install -e .` (with the app's extras), or `npm ci` for PlumbCheck.
This trusts the app's dependencies from PyPI or npm. Without it, Python apps run with PlumbCenter's own
Python. If an app needs a newer Python than the one found, Set up says which.

## Run, start, stop

```sh
plumbcenter run plumbscout demo   # a short action; waits and prints the output
plumbcenter start plumbscout      # the app's window, as a tracked process
plumbcenter stop plumbscout
```

See [Processes](PROCESSES.md).

## Installed outside PlumbCenter

An app you installed with its own installer is found too: a desktop build in
`%LOCALAPPDATA%\Programs\<Name>`, or a pip, pipx or venv install of its command. Its card says
**Installed outside PlumbCenter** and offers its main button (Launch, or Open in terminal), Stop and
Update. Update reinstalls it the way it was installed (`uv tool`, `pipx`, `pip`, or a checksum-verified
swap of a desktop build). Install, Set up and Demo are hidden.
`plumbcenter start <app>` launches it the same way. When an app is installed both ways, a desktop build
wins; otherwise PlumbCenter's checkout is used.

## Update

```sh
plumbcenter updates --refresh     # ask GitHub which apps have a newer release
plumbcenter updates               # the last result, no network
plumbcenter update plumbscout     # fast-forward to the latest release
plumbcenter update --all
```

`update` only fast-forwards. It refuses a checkout with uncommitted changes, one whose `origin` is not
the official repository, and one whose branch tracks another remote. `plumbcenter status` shows
`update-available` once `updates --refresh` has run.

## Uninstall

```sh
plumbcenter uninstall plumbscout
```

Asks first, then deletes the folder. It refuses while the app runs, and refuses to delete your work:
uncommitted changes, unpushed commits, stashes (`--force` overrides), git-ignored files such as `.env`
(`--delete-ignored` overrides) and folders PlumbCenter did not install (`--foreign` overrides).
`--yes` skips the question. Provider keys and `~/.plumbnote` are never touched.

## Is everything working?

```sh
plumbcenter status                # each app's state and the next command (exit 1 if one is broken)
plumbcenter check --demo          # run every installed app's demo; exit 1 if one fails
```
