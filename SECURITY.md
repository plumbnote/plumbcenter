# Security Policy

## Supported versions

Only the latest release of PlumbCenter gets security fixes.

## Reporting a vulnerability

Please do not open a public issue. Report it privately with GitHub private vulnerability reporting:
<https://github.com/plumbnote/plumbcenter/security/advisories/new>

Include the version, what you did, and what you expected. You will get a first reply within 7 days.
Please give us a reasonable time to fix the issue before you disclose it.

## What PlumbCenter does with sensitive data

- **API keys** are stored in the OS keyring under service `plumbnote`, username = provider id (DPAPI
  per-user file `secrets/<id>.bin` fallback on Windows). They are never
  written to `~/.plumbnote/providers.json`, logs, or test output.
- **Network use** is limited to: the provider connection test and health ping (sent only to the host of the
  provider's configured base URL; redirects to another host are refused), and the GitHub Releases check and
  asset download (HTTPS to GitHub hosts only; redirects off GitHub are refused).
- **App installs** are `git clone` over HTTPS from `github.com/plumbnote/<app>` only, at the app's latest
  GitHub release tag (the default branch when it has none). Run, start and Set up refuse a checkout whose
  `origin` is not the official repository. `update` also refuses a branch that tracks another remote, and
  fast-forwards only (to the release tag, or `origin/<branch>`). Commit and tag signatures are not verified,
  and Set up installs unpinned dependencies from PyPI: installing an app means trusting it. A checkout cloned before the move to the
  `plumbnote` organisation still has the old personal account as origin. That account is no longer registered
  and anyone could claim it, so such a checkout is never trusted or fetched from: run, start and Set up refuse
  it, and `update` first points `origin` at `github.com/plumbnote/<app>`, then fetches from there.
- **Downloads are never run.** The updater saves a release asset to the hub's downloads folder only when the
  release publishes a SHA-256 (GitHub's digest or a `.sha256` file) and the file matches it; on Windows it
  is marked as downloaded from the internet. This checks integrity, not authorship: whoever can publish a
  release can publish its hash, and the exe is not code-signed. You run it yourself.
- **Diagnostics bundles** redact API keys (by value and by pattern), `user:password@` in URLs, `#auth=` launch tokens and your home
  path. Redaction is best effort: read a bundle before you share it.
- **No listener.** The hub opens no network port. Apps you start from it own their own ports.
- **Logs** of apps you start can contain private launch links. Treat the log viewer as sensitive.

## In scope

Key leakage, path traversal in install/update, command injection through the registry or app output,
unsafe handling of downloaded files, and anything that lets a remote host receive a key it should not.

## Out of scope

Vulnerabilities in the sibling Plumbnote apps themselves (report those in their own repositories),
and attacks that need an already-compromised user account or machine.
