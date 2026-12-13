# Roadmap

What we plan to work on next, roughly in order. Plans change; nothing here is a promise or a date.
Ideas and votes are welcome as [feature requests](https://github.com/plumbnote/plumbcenter/issues/new?template=feature_request.yml).

## Now

- **The Plumbnote design system.** A restyled desktop hub that shares fonts, colours and icons with the
  other Plumb apps, and starts faster (draft pull request #25, measured in its `docs/PERFORMANCE_AUDIT.md`).
- **The first release with `plumbcenter check`, the GitHub Action, the guide and MCP resources.** Until it
  is on PyPI, the Action installs PlumbCenter from its own checkout (`install-from: action`).
- **The docs site** at plumbnote.github.io/plumbcenter, built from `docs/`.

## Next

- **A signed Windows build.** The exe and the MSIX are not code-signed today, so Windows SmartScreen warns
  on first launch.
- **Microsoft Store listing** for the MSIX that release builds already produce (`docs/MICROSOFT_STORE.md`).
- **Packaged macOS and Linux builds.** Today those systems install from PyPI with pipx or the one-line installers.
- **More apps reading the shared provider settings.** PlumbScout does not read `providers.json` yet.

## Later

- An in-app updater for the hub itself on macOS and Linux (today only the Windows zip downloads in the hub).
- Per-app health checks beyond "can it start": the apps' own `doctor` commands, where they have one.

## Not planned

- **Telemetry.** PlumbCenter will not collect usage data. See [docs/PRIVACY.md](docs/PRIVACY.md).
- **A hosted MCP server.** The MCP server stays local and read-only; it will not install or run apps for an agent.
- **Storing keys in plain files.** Keys stay in the OS credential store.
