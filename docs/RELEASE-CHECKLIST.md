# PlumbCenter 1.1.0 release checklist

> v1.1.0 was never tagged or released; 1.2.0 is the next planned release. Kept as the checklist template.

Tick each box before tagging `v1.1.0`. "Auto" items are covered by CI or `pytest`.

## Code and tests
- [x] Auto: `python -m pytest -q` green on Ubuntu and Windows (offscreen Qt, `.github/workflows/ci.yml`)
- [x] Auto: provider key never in `providers.json`, health history, logs or exceptions (`tests/test_providers*.py`, `tests/test_provider_history.py`)
- [x] Auto: sibling apps read the shared `providers.json` (`tests/test_cross_app_sync.py`)
- [x] Auto: no local paths or personal emails in tracked text files (`tests/test_repo_hygiene.py`)
- [x] Auto: `install.ps1` / `install.sh` syntax, dry-run, and pipx install flow (`tests/test_install_scripts.py`)
- [x] Auto: versions agree across pyproject, package, and Windows exe metadata (`tests/test_version_consistency.py`)
- [x] Auto: provider history is capped, atomic, and redacted (`tests/test_provider_history.py`)
- [x] Auto: update metadata cache round-trips and never stores release secrets (`tests/test_updater.py`)
- [ ] Manual: GUI opens at 100 %, 150 % and 200 % Windows scaling with no clipped text
- [ ] Manual: keyboard only: Tab through sidebar, cards, provider form; Ctrl+T toggles the theme
- [ ] Manual: screen reader (Narrator) reads sidebar, provider fields and the Test button

## One-line installers
- [ ] Manual (Windows): `irm https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.ps1 | iex` then `plumbcenter gui`
- [ ] Manual (macOS/Linux): `curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbcenter/main/install.sh | sh` then `plumbcenter gui`
- [ ] Manual: rerunning the installer upgrades in place; no sudo/admin prompt
- [ ] Manual: `PLUMBCENTER_INSTALL_DRY_RUN=1` (or `-DryRun`) prints the plan and changes nothing

## Packaging (Windows)
- [ ] `powershell -File packaging/build.ps1` finishes; smoke test prints `Smoke test OK`
- [ ] `dist/PlumbCenter/PlumbCenter.exe` shows the Plumbnote icon and version 1.1.0 in Properties
- [ ] Zip SHA256 recorded in the GitHub release notes
- [ ] Run the exe on a clean user profile: no console window, keyring backend works

## Feature verification
- [ ] `plumbcenter gui --minimized` starts minimized/tray-only; `--check-updates` checks on launch
- [ ] `plumbcenter updates --refresh` writes `update-cache.json` in the PlumbCenter state folder (`PLUMBCENTER_STATE` overrides); `plumbcenter updates --json` reads it offline
- [ ] `plumbcenter providers health` writes `~/.plumbnote/health-history.json`; `--history 5` shows per-provider streaks
- [ ] Health history contains no keys, base URLs, or response messages

## Cross-app
- [ ] With real checkouts of PlumbGate, PlumbStudio, PlumbDoctor and PlumbScout: Apps page shows each as installed with a version
- [ ] Run demo from the hub for each app; set a default provider and confirm the app reads it from `~/.plumbnote/providers.json`
- [ ] PlumbCode shows as design stage with a default-provider chip and no launch button

## Provider probes (VERIFY before announcing)
- [ ] Kilo: `GET /models` is public, so a 200 does not prove the key. Test with a real key and document the result
- [ ] Z.ai: no models-list endpoint is documented; confirm the probe and the `glm-4.6` default against a live account
- [ ] PlumbScout does not read `providers.json` yet: ship as-is and say so, or add support first

## Repo hygiene
- [ ] `CHANGELOG.md` 1.1.0 entry matches what shipped; README screenshots current
- [ ] `.gitnexus/` and local state are untracked and absent from the PR
- [ ] Tag `v1.1.0` on main after the release PR is merged (never push to main directly)
