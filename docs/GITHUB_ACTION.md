# GitHub Action

`plumbnote/plumbcenter` is a GitHub Action. It installs PlumbCenter from PyPI, installs the Plumb
apps you list at their latest release, sets them up, runs `plumbcenter check` (with their demos by
default), and reports the result as a job summary, an artifact and, on pull requests, one comment
that it updates on each run.

Use it when your project depends on a Plumb app (for example PlumbScout in a data pipeline) and you
want CI to fail when a new release of that app stops running on your runner.

```yaml
name: Plumb apps
on: [pull_request, workflow_dispatch]
permissions:
  contents: read
  pull-requests: write   # only for the comment
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - uses: plumbnote/plumbcenter@main
        with:
          apps: plumbscout plumbbridge
          install-from: action   # until a release with `check` (after 1.2.0) is on PyPI
```

Once a PlumbCenter release that includes the Action is out, pin to its tag (or a commit SHA) instead
of `main`.

The Action needs a PlumbCenter with the `check` command, which arrives in the first release after
1.2.0. Until that release is on PyPI, add `install-from: action` to install PlumbCenter from the
Action's own checkout.

## Inputs

| Input | Default | What it does |
|---|---|---|
| `apps` | (required) | Space-separated app ids to install and check |
| `demo` | `true` | Run each app's demo action. `false` only checks that each app is installed and set up |
| `version` | `""` (latest) | PlumbCenter version to install from PyPI |
| `install-from` | `pypi` | `action` installs PlumbCenter from the Action's own checkout instead of PyPI |
| `out` | `plumbcenter-report` | Folder for `report.html`, `report.json`, `junit.xml` and `report.md` |
| `summary` | `true` | Add the Markdown table to the job summary |
| `upload` | `true` | Upload the report folder as a workflow artifact |
| `artifact-name` | `plumbcenter-report` | Name of that artifact (and the comment's key) |
| `comment` | `auto` | Post or update one comment on the pull request: `auto` (pull request events only), `true` or `false`. Needs `pull-requests: write` |
| `github-token` | `${{ github.token }}` | Token for the comment and for looking up each app's latest release (`gh api`) |
| `fail-on-failure` | `true` | Fail the step when an app fails. `false` only reports |

## Outputs

| Output | Meaning |
|---|---|
| `passed` | `"true"` when every app passed |
| `exit-code` | `0` passed, `1` an app failed, `2` bad input |
| `report-dir` | The report folder |

## Requirements

Python 3.11 or newer on the runner (`actions/setup-python`) and git. The apps are cloned into the
runner's temporary folder; nothing is written to your repository. No secrets are needed: the apps'
demos run on their bundled sample data. On pull requests from forks the token is read-only, so the
comment step warns and carries on.

This repository runs the Action on itself in
[.github/workflows/action.yml](https://github.com/plumbnote/plumbcenter/blob/main/.github/workflows/action.yml).
