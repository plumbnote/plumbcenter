# PC-REL-110 GitNexus / Detect-Changes Gate Report

Date: 2026-11-30  
Scope: formal gate report for the current dirty branch (feature/v1.1.0-release-and-installer).  
This report documents code edits made during this pass; it is **not** read-only.

## Release-tracking decisions (explicit)

- `docs/PC-REL-110-GITNEXUS-REPORT.md` **should be tracked** — it is the formal p2 gate artifact for this release branch and belongs in the PR.
- `.claude/` **must stay out of the PR** — it is local agent/tooling state, untracked (`?? .claude/` in `git status`), and must not be silently added or committed.

## Full-suite status (current)

`pytest -q` (full offscreen suite, 159 items): **159 passed, 0 failed** in 638.99s.

This is full-suite green evidence, not merely targeted-slice evidence. It supersedes all earlier partial runs. No failures remain.

## Failure history (reconciled)

Original symptom (pre-fix full suite):

- First observed cluster: three tests in `tests/test_cli.py`:
  - `test_list_json_parses_and_has_correct_entries`
  - `test_list_table_shows_all_apps`
  - `test_update_all_does_not_crash`
- Later narrowed pair (the two that actually failed in the full offscreen run):
  - `tests/test_cli.py::TestCLI::test_list_json_parses_and_has_correct_entries`
  - `tests/test_cli.py::TestCLI::test_update_all_does_not_crash`
- Crash hotspots:
  - `plumbcenter/gui/pages/apps.py:297` — `Badge already deleted` (`AppsPage.refresh._on_ok` → `self.summary_badge.set_badge`)
  - `plumbcenter/gui/tasks.py:84` — `QPushButton already deleted` (`run_in_background._cleanup` → `on_done()` → `self.refresh_btn.setEnabled(True)`)

Root cause: Qt callbacks fired against already-deleted widgets/pages during teardown while a `run_in_background` task was in flight.

## Code changed (this pass)

### `plumbcenter/gui/tasks.py`
Symbol: `run_in_background` — GitNexus impact **CRITICAL** acknowledged
(35 impacted symbols, 18 direct callers, 10 processes, 2 modules: Pages, Gui).

- Module: optional `import shiboken6` with `None` fallback.
- Added `_alive(callback)` — rejects `None` and dead bound-method receivers
  (`shiboken6.isValid` with `RuntimeError` fallback).
- Added `_call(callback, *args)` — skips dead targets and swallows
  `RuntimeError` from deleted C++ Qt objects.
- `finished`/`error` now route through `_call`; `_cleanup` uses `_call(on_done)`.
- Existing `FunctionTask._safe_emit` RuntimeError guard retained.

No signature, signal type, connection, or thread-delivery change — none of the 18 d=1
call sites required editing. Confirmed callers include `AppsPage.refresh`,
`AppsPage._on_install`, `AppsPage._on_update`, `UpdatesPage.check`,
`ProvidersPage.check_health`, `DiagnosticsPage.refresh`, `ProcessesPage.refresh`,
`SettingsPage.check_self_update`, `MainWindow.build_commands`, `TrayController.rebuild`.

### `plumbcenter/gui/pages/apps.py`
Symbol: `AppsPage.refresh` (exact-UID GitNexus impact unresolved due symbol-name
collision; `context()` resolves it, `impact()` returns "Target not found").

- Module: optional `import shiboken6` with `None` fallback, placed after local imports.
- New `_widget_alive(widget)` — `shiboken6.isValid` with `RuntimeError` fallback.
- `_on_ok`: `self.summary_badge.set_badge(...)` guarded by
  `_widget_alive(self.summary_badge)`.
- `_on_done`: `self.refresh_btn.setEnabled(True)` guarded by
  `_widget_alive(self.refresh_btn)`.

Behavior is otherwise unchanged; when the widget is alive, the exact same calls run.

### `tests/gui/test_tasks_and_widgets.py`
Added `test_run_in_background_callbacks_safe_after_widget_deleted` — starts a
`run_in_background` task, deletes the host widget/badge/button while in flight,
then waits for callbacks to fire against deleted Qt objects. Proves the guards
no-op instead of crashing.

### `install.sh` (candidate-loop UX fix)
Python candidate selection now version-checks each candidate (`python3`, then
`python`) and only accepts one that passes `sys.version_info >= (3, 9)`. Previously
it accepted the first candidate found and died immediately if its version check
failed, without trying the next candidate.

### `install.ps1` (robustness)
Python candidate selection now tries `python`, `python3`, then `py`, version-checking
each and accepting the first that passes. Previously only `python` was tried.

## GitNexus checks run (pre-edit, mandatory)

| Symbol | Tool | Result |
|---|---|---|
| `run_in_background` (`plumbcenter/gui/tasks.py`) | `context` | found; 18 incoming callers, 8 processes |
| `run_in_background` | `impact` (upstream) | **CRITICAL** — 35 impacted, 18 direct, 10 processes, 2 modules |
| `AppsPage.refresh` (`plumbcenter/gui/pages/apps.py`) | `context` | found; incoming `set_workspace_root`, `on_activated`, `_on_ok`; outgoing `run_in_background` |
| `AppsPage.refresh` | `impact` | unresolved — `Symbol not found` (same `_on_ok`/`refresh` name collision as baseline) |
| `AppsPage._on_ok` | `context` | found; outgoing `Badge.set_badge`, `ToastManager.*` |
| `AppsPage._on_ok` | `impact` | unresolved — bare `_on_ok` misresolves to `SettingsPage._on_ok` (LOW, 0 impacted) |

Ambiguous gaps remain for `cli.py:main`, `gui/app.py:main`, `ProvidersPage._on_ok`, and
`__version__` (context resolves; impact does not). No `pc-rel-110-impact.json` evidence
file exists in the repo. `gitnexus.detect_changes` returns a plain string (not structured
JSON) for this repo; scope is verified via `git diff`.

## Retest results

| Command | Result |
|---|---|
| `python -m py_compile` on all touched Python files | clean (exit 0) |
| New regression test + existing task/widget tests (`tests/gui/test_tasks_and_widgets.py`) | **4 passed** |
| Originally failing CLI pair + task/widget + smoke tests | **8 passed** |
| Full CLI modules (`test_cli.py`, `test_cli_release_features.py`, `test_install_scripts.py`) | **27 passed** |
| Adjacent GUI pages (`test_hub_pages.py`, `test_pages.py`, `test_palette_tray_theme.py`) | **25 passed** |
| Full suite (`pytest -q`) | **159 passed, 0 failed** |

## README / release-doc hygiene

Verified:
- README includes both top one-line installers:
  - Windows PowerShell: `irm https://raw.githubusercontent.com/stepan4002/plumbcenter/main/install.ps1 | iex`
  - macOS/Linux: `curl -fsSL https://raw.githubusercontent.com/stepan4002/plumbcenter/main/install.sh | sh`
- Search of user-facing release docs (`README.md`, `CHANGELOG.md`, `docs/RELEASE-CHECKLIST.md`)
  found **no machine-specific local paths or personal emails**.
- Expected home-relative config paths (`~/.plumbnote/...`, `~/.plumbcenter/...`) are generic
  product paths, not machine-specific PII.

## P2 summary

- Full suite green: **159 passed, 0 failed** (honest claim, confirmed by p3 full run).
- CRITICAL-impact `run_in_background` fix is narrow (callback invocation only; no call-site changes).
- All targeted and adjacent slices green.
- Report artifact `docs/PC-REL-110-GITNEXUS-REPORT.md` is tracked; `.claude/` is excluded.
- No commit or push performed; all pre-existing dirty work preserved.
