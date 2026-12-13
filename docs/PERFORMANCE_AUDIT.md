# PlumbCenter startup performance audit

Measured on 2026-12-13 on one Windows 11 machine (Python 3.11, PySide6 6.12, 540 installed fonts), with the
real Windows platform plugin, not offscreen. Before is `release/1.2.0` at 7940b74.
After is `design/plumbnote-design-system` with `plumbnote-common` 0.2.0.

## How it was measured

- **Source mode.** `scripts/measure_startup.py` starts a fresh `python` process that runs
  `plumbcenter.gui.app.main(["--smoke-test"])` and records when `MainWindow.show()`
  has painted its first frame. It runs 11 times per side, with before and after
  alternating twice. The first run follows a deleted `__pycache__`.
  Settings go to a temporary INI and a temporary `PLUMBNOTE_HOME`, so no real settings
  or keys are touched.
- **Packaged exe.** The same script starts `PlumbCenter.exe --smoke-test` with a
  temporary `PLUMBNOTE_HOME` and polls `EnumWindows` until a visible window titled
  "PlumbCenter" exists. 11 runs per side, alternating twice. Before is the shipped 1.2.0
  build; after was built with `packaging/build.ps1` from this branch.
- **Breakdown.** `cProfile` plus manual timers around each startup step.

## Results

Medians of runs 2–11, with before and after alternating twice. The two rounds agree to
within 60 ms.

| | Before (1.2.0) | After | Change |
|---|---:|---:|---:|
| **Packaged onedir exe**, window visible | 2195–2255 ms | 1343–1389 ms | **−0.86 s (−39%)** |
| **From source**, first painted frame | 3311–3348 ms | 1777–1784 ms | **−1.55 s (−47%)** |
| of which: interpreter | ~205 ms | ~200 ms | |
| of which: imports | ~770 ms | ~755 ms | |
| of which: building the window | ~2060 ms | ~515 ms | −1.55 s |

**Caveat, first runs.** The first run of each set, right after the other build had run,
did not follow the pattern. From source both builds took 2.50–2.62 s. For the exe, the old
build took 1.20–1.38 s and the new 2.02–2.09 s. Repeated sets of the new build alone show
no slow first run (1.70–1.78 s every time), so this is an effect of switching between two
builds on the same machine. Its cause was not found. The warm medians above are what a
user who reopens the app gets.

### Onedir against onefile

| 1.2.0 build | First run | Warm median |
|---|---:|---:|
| onedir (shipped layout) | 2486 ms | 2118 ms |
| onefile (built for this test from the same code) | 8479 ms | 11267 ms (min 8797) |

Onefile unpacks about 240 MB into a temporary folder on every start, which makes it 3–5x
slower. Keep onedir, as `packaging/build.ps1` already does.

## Where the time went (before)

| Cost | Time | Cause |
|---|---:|---|
| Font lookup | ~0.8 s | The first widget that measures text makes Qt resolve the system UI font and the stylesheet's `font-family` fallback list (`"Segoe UI", "Inter", "SF Pro Text", …`) against every installed font (540 on this machine): 790 ms for the first label, measured alone. |
| Keyring backend | 0.6–0.9 s | `keyring.get_keyring()` imports the package (~0.3 s) and scans entry points for backends (~0.6 s), on the UI thread, before the window exists. |
| Providers page | part of the build | It loaded providers and secrets in its constructor, although it is not the first page shown. |
| `urllib.request` import | ~150 ms | Imported at module level by the provider tester, discovery and the updater. |
| Application stylesheet | ~120 ms | Applied after the widgets were built, so every widget was polished twice. |

## What changed

1. **Bundled fonts, one family in the stylesheet.** `load_fonts()` registers Inter and
   JetBrains Mono before any widget exists, and the shared stylesheet names only those
   families. The first label then measures in ~20 ms instead of 790 ms. Any fallback
   list in QSS brings back 0.2–0.8 s, so a unit test in `plumbnote-common` rejects one.
   Qt still falls back per glyph on its own.
2. **Tried and dropped: the FreeType font engine.** `-platform windows:fontengine=freetype`
   looked faster in a micro-benchmark. End to end it made no difference from source
   once fix 1 was in (2.56 s against 2.57 s), and in the packaged exe it was about
   0.75 s *slower* (2.16 s against 1.40 s). It also renders text lighter. Not used.
3. **Lazy keyring.** `ProviderStore.secrets` resolves the backend on first use, under a
   lock, and the GUI warms it on a worker thread right after the window shows. The
   backend selection logic and the key-storage contract are unchanged.
4. **Providers page loads on first visit.** Its `on_activated` hook already reloads it.
5. **Theme before widgets.** The palette and stylesheet are applied once, before the
   window is built.

## Not changed, and why

- **`urllib.request` stays a module-level import.** Tests patch
  `tester.urllib.request` and `discovery.urllib.request`. Making it lazy would need
  those tests reworked, for about 150 ms. That is worth a separate change.
- **Page construction.** All six pages are still built at startup. Building them
  lazily would save a little more, but it changes the navigation code and the tests
  that reach into pages. Measure that first.

## What's left

From source, about 0.95 s of the remaining 1.78 s is the interpreter and imports
(`PySide6.QtWidgets` alone takes ~240 ms), and about 0.5 s is building the window. None of this points to
rendering or language speed, so there is no performance case for a Rust or Tauri
rewrite (see `plumbnote-common/docs/ROLLOUT.md`).

## Reproduce

```powershell
$env:PYTHONPATH = "..\plumbnote-common\src"   # if plumbnote-common is not installed
python scripts\measure_startup.py src . 11
python scripts\measure_startup.py exe dist\PlumbCenter\PlumbCenter.exe 11
```
