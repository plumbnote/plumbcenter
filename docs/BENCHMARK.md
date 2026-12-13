# Benchmark

How long PlumbCenter takes to answer, measured from a cold process, as a user at a terminal or an
AI client starting the MCP server sees it.

## Results

Measured on 13 December 2026 on one laptop: Windows 11 Pro build 26300 (Python's `platform` module
reports it as "Windows 10"), 13th Gen Intel Core i7-13700H, Python 3.11.8. The code was the source
tree that added `check` and `guide` (version string 1.2.0), installed with `pip install -e .`.
PlumbScout 1.2.0 was installed and set up in a temporary apps folder. Other apps were not installed.

| Case | Runs | Median | Min | Max |
|---|---:|---:|---:|---:|
| `plumbcenter --version` | 10 | 985 ms | 895 ms | 1084 ms |
| `plumbcenter status` | 10 | 2333 ms | 2053 ms | 2482 ms |
| `plumbcenter guide` | 10 | 1039 ms | 924 ms | 1118 ms |
| MCP: start `plumbcenter mcp`, `initialize`, `tools/list`, `resources/list` | 10 | 1120 ms | 1066 ms | 1616 ms |
| `plumbcenter check plumbscout` | 10 | 2307 ms | 1841 ms | 2987 ms |
| `plumbcenter check plumbscout --demo` (runs PlumbScout's demo) | 3 | 4086 ms | 3898 ms | 4268 ms |

What the numbers say:

- About 0.9–1.0 s of every command is starting Python and importing PlumbCenter. That is the floor: `--version` does nothing else.
- `status` and `check` add about 1.3 s. They read each installed checkout with git (version, branch, local changes) and check that the app's Python can run it.
- The MCP server answers its first three requests about 1.1 s after the client starts it.
- `--demo` adds the app's own run time: about 1.8 s for PlumbScout's demo.

These are one machine's numbers. Expect different absolute times elsewhere, especially with other
antivirus or disk setups.

## Method

[`scripts/benchmark.py`](https://github.com/plumbnote/plumbcenter/blob/main/scripts/benchmark.py)
starts a new `python -m plumbcenter ...` process for every run and measures wall-clock time until it
exits; for MCP, until the server has answered and exited at the end of its input. The first run of
each case is a warm-up (disk cache, `.pyc` files) and is not counted. It uses a temporary
`PLUMBNOTE_HOME`, sets `PLUMBNOTE_NO_UPDATE_CHECK=1`, and makes no network requests. Nothing else ran
on purpose during the measurement, but this was a normal desktop session, not an isolated machine.

Reproduce it:

```sh
pip install -e .
python scripts/benchmark.py --runs 10
```

The `check` rows appear only when PlumbScout is installed in `PLUMBCENTER_HOME`
(`plumbcenter install plumbscout`, then `plumbcenter setup plumbscout`).

## Desktop hub startup (the redesign)

The redesign in draft pull request #25 (the Plumbnote design system) measured the desktop hub's
startup before and after its changes. These are **that branch's results**, not measurements of this
release. They come from its `docs/PERFORMANCE_AUDIT.md`: the same Windows 11 machine, warm medians of
runs 2–11, with the before and after builds alternated twice.

| | 1.2.0 | Redesign branch |
|---|---:|---:|
| Packaged onedir exe, window visible | 2195–2255 ms | 1343–1389 ms |
| From source, first painted frame | 3311–3348 ms | 1777–1784 ms |

The causes it found were font fallback lookup in the stylesheet (about 0.8 s) and loading the keyring
backend on the UI thread (0.6–0.9 s). The full method and caveats are in that document.
