# PlumbCenter UI/UX audit

Audit of PlumbCenter 1.2.0 (`release/1.2.0` at 7940b74) and the redesign on
`design/plumbnote-design-system`.

## Method

- All screens were rendered by the real app (PySide6 6.12, Windows 11), not
  mocked. A capture script built `MainWindow` against a neutral demo workspace
  (`C:\plumbnote-demo\workspace`, seven fake checkouts, no secrets) and saved
  each page with `QWidget.grab()`.
- Each page was captured in dark and light at 1280x800. The Apps page was
  also captured at 900x600 (the minimum useful size) and 1680x1050. Further
  captures cover an empty workspace, the loading state (scan delayed 1.5 s,
  grabbed at 0.4 s), the error state (scan raising `PermissionError`) and the
  command palette (Ctrl+K, query "the").
- The same script ran against the old and new code. A curated set is in
  [`docs/design/before`](design/before) and [`docs/design/after`](design/after).
- Not audited: the tray menu, the native file dialogs and the log viewer
  dialog with a live process, because the capture rig cannot open them
  headless. The Processes page was only seen empty, since no real apps were
  started.

## Findings on 1.2.0, and what changed

| # | Finding (before) | Severity | Change (after) |
|---|---|---|---|
| 1 | At 900x600 the card grid keeps two columns. Each card is about 300 px wide, and button labels are cut off ("Updat", "et up", "ninsta"). | High | Below 860 px the grid falls back to one full-width column. Secondary actions are icon buttons with tooltips and accessible names. |
| 2 | Each installed card shows up to seven text buttons, all the same weight, with a bright primary on every card. The page reads as a wall of buttons. | High | One action row: a primary (Start/Install), Demo/Stop when relevant, then Update and Set up as secondary buttons. Logs, Open folder and Uninstall become quiet icon buttons on the right. Uninstall stays behind its existing confirmation. |
| 3 | Loading: before the first scan finishes, every card shows "Not installed" and an Install button, so the app briefly looks broken. | High | Cards say "Checking the workspace…" with no install button until the first state arrives. A spinner sits in the page header during a scan. |
| 4 | Scan errors appear only as a toast that disappears. | Medium | A danger banner stays in place ("Could not scan <path>: <reason>") with a Retry button, and hides on the next successful scan. |
| 5 | Processes, empty: an empty table with headers and a red disabled Stop button. | Medium | A proper empty state ("Nothing is running", with a "Go to Apps" action). The table and log split appear only when something runs. Disabled buttons of every variant are drawn neutral, not red. |
| 6 | Outlined, high-contrast status badges on every card compete with the app name. | Medium | Badges are soft tints without borders. Every text/background pair passes WCAG AA (4.5:1), and a unit test enforces it. |
| 7 | Settings offers only Dark and Light, as two separate buttons. | Medium | A segmented Dark / Light / System control. System follows the OS live (`QStyleHints.colorSchemeChanged`). See the settings note below. |
| 8 | Fonts depend on the machine (Segoe UI here, something else on Linux), and icons are hand-drawn `QPainter` shapes. | Medium | Bundled Inter and JetBrains Mono (OFL) and Lucide icons (ISC), loaded from `plumbnote-common`. |
| 9 | Diagnostics: a cramped first column and a centred "Details" header. | Low | Headers are left-aligned and the page is renamed "App health". |
| 10 | The sidebar repeats the version and a subtitle. The status bar repeats hints. | Low | The sidebar holds only the brand and navigation. The status bar shows the workspace (with a tooltip), "Ctrl+K Commands" and the version. |
| 11 | Card heights vary because of a fixed minimum tagline height. | Low | That minimum is removed. Cards size to their content. |
| 12 | The command palette is a separate dialog with a native title bar. | Low | Restyled with the shared tokens. The native title bar remains (not changed: frameless dialogs bring focus and move problems on Windows). |

## Before / after

| | Before (1.2.0) | After |
|---|---|---|
| Apps, dark, 1280x800 | ![](design/before/apps-dark-1280x800.png) | ![](design/after/apps-dark-1280x800.png) |
| Apps, light, 900x600 | ![](design/before/apps-light-900x600.png) | ![](design/after/apps-light-900x600.png) |
| Apps, dark, 1680x1050 | ![](design/before/apps-dark-1680x1050.png) | ![](design/after/apps-dark-1680x1050.png) |
| Loading | ![](design/before/loading-apps-light.png) | ![](design/after/loading-apps-light.png) |
| Scan error | ![](design/before/error-apps-dark.png) | ![](design/after/error-apps-dark.png) |
| Processes, empty | ![](design/before/empty-processes-dark-1280x800.png) | ![](design/after/empty-processes-dark-1280x800.png) |
| Settings, light | ![](design/before/settings-light-1280x800.png) | ![](design/after/settings-light-1280x800.png) |
| Command palette | ![](design/before/palette-dark.png) | ![](design/after/palette-dark.png) |

## Theme setting

`settings.json` `theme` now also accepts `"system"` (see
[SETTINGS-CONTRACT.md](SETTINGS-CONTRACT.md)). This is additive. Apps on
`plumbnote-common` 0.1 read an unknown value as "no shared theme"
(`load_theme` returns `None`) and use their own setting, so nothing breaks. They follow System once they
adopt the 0.2 theme vocabulary.

## Open decisions for the founder

- **PlumbDoctor accent.** It shares PlumbCenter's sky accent, but its
  catalogue tile is emerald. Pick one.
- **PlumbScout accent.** Its accent is gold, but its tile is pink. Pick one.
