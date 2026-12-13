# Reports

`plumbcenter check` answers "can these Plumb apps run here?" with one result per app, and writes it
as text, JSON, Markdown, HTML or JUnit XML.

```sh
plumbcenter check                       # every installed app
plumbcenter check plumbscout plumbgate  # these apps (one that is not installed fails)
plumbcenter check --demo                # also run each app's demo action
```

An app **fails** when it is not installed (and you named it), is broken (for example a missing
tool), still needs `setup`, or, with `--demo`, its demo exits with a code the app does not accept.
An app with no run action is **skipped** under `--demo`. Everything else **passes**.

Exit codes: 0 every app passed, 1 at least one failed, 2 bad input (unknown app, nothing installed,
an `--out` file with an unknown extension).

`--demo` runs the apps' own code, as `plumbcenter run <app> demo` would.

## Formats

`--format` picks what is printed: `text` (default), `json`, `md`, `html`, `junit`.

`--out FILE` writes a file; the extension picks the format. Repeat it to write several from one run:

| Extension | Format |
|---|---|
| `.html`, `.htm` | A self-contained page with each app's result and the demo output |
| `.json` | Machine-readable; the shape is [check-report.schema.json](https://github.com/plumbnote/plumbcenter/blob/main/plumbcenter/schema/check-report.schema.json) |
| `.xml` | JUnit XML: one `testcase` per app, for CI test views |
| `.md` | A Markdown table, for a pull request comment or job summary |
| `.txt` | The text table |

```sh
plumbcenter check --demo --out report.html --out report.json --out junit.xml --out report.md
```

The JSON schema is also served by the MCP server as `plumbcenter://schema/check-report`.

## In CI

The [GitHub Action](GITHUB_ACTION.md) runs `plumbcenter check` and writes all four reports, a job
summary and an optional pull request comment.
