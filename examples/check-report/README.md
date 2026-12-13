# Check report

Installs PlumbScout into a temporary folder, sets it up, runs its demo through
`plumbcenter check --demo`, and writes the result four ways: `report.html`, `report.json`,
`junit.xml` and `report.md`. Your real `~/.plumbnote` is not touched; the temporary folder is
deleted at the end.

## Run it

```sh
pip install plumbcenter
python examples/check-report/run.py
```

Or choose where the reports go: `python examples/check-report/run.py my-reports`.

Needs git and network access (github.com for the app, PyPI for its dependencies). It takes a minute
or two, mostly the dependency install. Exit code 0 means PlumbScout's demo passed.

## The same by hand

```sh
plumbcenter install plumbscout
plumbcenter setup plumbscout
plumbcenter check plumbscout --demo --out report.html --out report.json --out junit.xml --out report.md
```

See [docs/REPORTS.md](../../docs/REPORTS.md) for what each format contains.
