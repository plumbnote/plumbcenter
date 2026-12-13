# Quickstart

From nothing to a running Plumb app in about five minutes. You need Python 3.11 or newer and git.
Nothing here needs an account or an API key.

## 1. Install PlumbCenter

```sh
pipx install plumbcenter
```

`pip install plumbcenter` works too (inside a virtual environment). The one-line installers in the
[README](https://github.com/plumbnote/plumbcenter#install) do the same and fall back to `uv` or a
private virtual environment.

Check it worked:

```sh
plumbcenter --version
```

## 2. See what there is

```sh
plumbcenter status
```

Every Plumb app, whether it is installed, and the one command to run next. No network.

## 3. Install an app

PlumbScout (structured extraction and change detection) is a good first app: it needs no key.

```sh
plumbcenter install plumbscout
```

PlumbCenter clones the app's latest GitHub release into `~/.plumbnote/apps/plumbscout`. Nothing runs yet.

## 4. Set it up

```sh
plumbcenter setup plumbscout
```

This gives the app its own `.venv` and installs its dependencies with pip. It can take a minute or two.
It is optional (an app can run with PlumbCenter's own Python), but it keeps each app's packages apart.

## 5. Run its demo

```sh
plumbcenter run plumbscout demo
```

The demo works on sample data that ships with the app and prints what it found.

## 6. Open its window

```sh
plumbcenter start plumbscout
plumbcenter ps
plumbcenter stop plumbscout
```

`start` launches the app as a tracked process, `ps` lists what is running, `stop` ends it.

## 7. Check that everything works

```sh
plumbcenter check --demo --out report.html
```

Runs each installed app's demo and writes a report you can open in a browser. Exit code 0 means
every app passed. See [Reports](REPORTS.md) for JSON, JUnit and Markdown.

## 8. Optional: add an AI provider key

Apps such as PlumbDoctor and PlumbStudio can use an AI provider. Save the key once:

```sh
plumbcenter providers set-key openai
```

You type the key at a hidden prompt; it goes to the OS credential store. See
[Providers and keys](PROVIDERS_AND_KEYS.md).

## 9. The desktop hub

```sh
plumbcenter gui
```

Everything above, with buttons. Press `?` (or F1) in the window for guided tours of each screen.
The same tours are in your terminal:

```sh
plumbcenter guide
```

## Next

- [Connect your agent](CONNECT_YOUR_AGENT.md): use PlumbCenter from Claude, Cursor, VS Code or Codex.
- [Installing apps](INSTALLING_APPS.md), [Processes](PROCESSES.md), [Troubleshooting](TROUBLESHOOTING.md).
