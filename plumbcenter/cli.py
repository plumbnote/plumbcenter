"""PlumbCenter CLI — `python -m plumbcenter <command>`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from typing import List, Optional

from . import __version__, discovery
from .installer import (InstallError, UnknownAppError, install as _install,
                        uninstall as _uninstall, update as _update)
from .registry import get_app, not_installed_message, unknown_app_message


def _fail(message: str, code: int = 2) -> int:
    """Print one line to stderr (no traceback) and return exit code."""
    print(f"plumbcenter: error: {message}", file=sys.stderr)
    return code


def _table(headers: List[str], rows: List[List[str]]) -> str:
    """Render a plain-ASCII table (no unicode box chars)."""
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))

    def fmt(row):
        return "  ".join(str(c).ljust(widths[i]) for i, c in enumerate(row))

    lines = [fmt(headers), "  ".join("-" * w for w in widths)]
    for row in rows:
        lines.append(fmt(row))
    return "\n".join(lines)


def _cmd_list(args) -> int:
    root = discovery.hub_root(args.root)
    statuses = discovery.scan(root)

    if args.json:
        payload = []
        for s in statuses:
            entry = s.to_dict()
            if args.remote:
                app = get_app(s.id)
                if app:
                    meta = discovery.github_metadata(app)
                    entry["stars"] = meta.get("stars")
                    entry["latest_release"] = meta.get("latest_release")
                    if meta.get("error"):
                        entry["github_error"] = meta["error"]
            payload.append(entry)
        print(json.dumps(payload, indent=2))
        return 0

    headers = ["id", "name", "stage", "installed", "version", "branch", "commit", "dirty", "actions", "path"]
    rows = []
    for s in statuses:
        rows.append([
            s.id,
            s.name,
            s.stage,
            "yes" if s.installed else "no",
            s.version or "-",
            s.branch or "-",
            s.commit or "-",
            "dirty" if s.dirty else "clean" if s.installed else "-",
            ",".join(s.actions),
            s.path or "-",
        ])
    print(_table(headers, rows))
    return 0


def _cmd_info(args) -> int:
    root = discovery.hub_root(args.root)
    try:
        s = discovery.get_status(args.app, root)
    except KeyError:
        return _fail(unknown_app_message(args.app), code=2)

    if args.json:
        print(json.dumps(s.to_dict(), indent=2))
        return 0

    print(f"id:        {s.id}")
    print(f"name:      {s.name}")
    print(f"tagline:   {s.tagline}")
    print(f"stage:     {s.stage}")
    print(f"repo:      {s.repo}")
    print(f"web_url:   {s.web_url}")
    print(f"installed: {s.installed}")
    if s.installed:
        print(f"path:      {s.path}")
        print(f"version:   {s.version}")
        print(f"branch:    {s.branch}")
        print(f"commit:    {s.commit}")
        print(f"dirty:     {s.dirty}")
    print(f"actions:   {', '.join(s.actions)}")
    return 0


def _release_tag(app_id: str, args, root, want_installed: bool) -> Optional[str]:
    """--tag; else the app's latest GitHub release tag (None = default branch: --main, or the
    app has no release). Skipped when the installer will refuse anyway, so that costs no request."""
    if args.tag or args.main:
        return args.tag
    app = get_app(app_id)
    if app is None or (discovery.find_checkout(app, root) is not None) != want_installed:
        return None
    from .updater import UpdaterError, fetch_latest_release
    try:
        rel = fetch_latest_release(app.repo)
    except UpdaterError as exc:
        raise InstallError(f"{exc}. Pass --main to use the default branch without checking releases.")
    return rel.tag if rel else None


def _print_result(result: dict) -> int:
    """What install/update did, and where."""
    at = f" ({result['ref']} at {result['commit']})" if result.get("commit") else ""
    print(f"{result['action']}: {result['app']} -> {result['path']}{at}")
    if result.get("output"):
        print(result["output"])
    return 0


def _cmd_install(args) -> int:
    root = discovery.hub_root(args.root)
    try:
        result = _install(args.app, root, tag=_release_tag(args.app, args, root, want_installed=False))
    except InstallError as e:
        return _fail(str(e), e.exit_code)
    return _print_result(result)


def _cmd_uninstall(args) -> int:
    root = discovery.hub_root(args.root)
    try:
        if not args.yes:
            st = discovery.get_status(args.app, root)
            if st.installed and input(f"Delete {st.path}? [y/N] ").strip().lower() not in ("y", "yes"):
                return _fail("cancelled; nothing was deleted", code=1)
        result = _uninstall(args.app, root, force=args.force, delete_ignored=args.delete_ignored,
                            foreign=args.foreign)
    except (KeyError, UnknownAppError):
        return _fail(unknown_app_message(args.app), code=2)
    except EOFError:
        return _fail("no confirmation given; pass --yes to uninstall without a prompt", code=2)
    except InstallError as e:
        return _fail(str(e), e.exit_code)
    print(f"uninstalled: {result['app']} (deleted {result['path']})")
    return 0


def _cmd_update(args) -> int:
    root = discovery.hub_root(args.root)
    if args.all and args.tag:
        return _fail("--tag needs one app id, not --all", code=2)
    if args.all:
        worst = 0
        for st in discovery.scan(root):
            if not st.installed:
                continue
            try:
                result = _update(st.id, root, tag=_release_tag(st.id, args, root, want_installed=True))
                print(f"{result['action']}: {st.id}")
            except InstallError as e:
                print(f"plumbcenter: error: {st.id}: {e}", file=sys.stderr)
                worst = max(worst, e.exit_code)
        return worst
    if not args.app:
        return _fail("update needs an app id or --all", code=2)
    try:
        result = _update(args.app, root, tag=_release_tag(args.app, args, root, want_installed=True))
    except InstallError as e:
        return _fail(str(e), e.exit_code)
    return _print_result(result)


def _resolve(args, kind: str):
    """Validate app/action against the registry. Returns (app, action_name) or an exit code."""
    app = get_app(args.app)
    if app is None:
        return _fail(unknown_app_message(args.app), code=2)
    name = args.action
    if not name:
        candidates = [a for a in app.actions if a.kind == kind and not a.console]   # never open a terminal from one
        if not candidates:
            return _fail(f"{app.id} has no '{kind}' action", code=2)
        name = candidates[0].name
    if app.action(name) is None:
        known = ", ".join(a.name for a in app.actions) or "none"
        return _fail(f"unknown action '{name}' for {app.id} (available: {known})", code=2)
    return app, name


def _cmd_run(args) -> int:
    resolved = _resolve(args, "run")
    if isinstance(resolved, int):
        return resolved
    app, name = resolved
    from . import runner as runner_mod   # lazy: commands that never run an app stay fast
    try:
        result = runner_mod.run_action(app.id, name, root=discovery.hub_root(args.root))
    except runner_mod.RunnerError as e:
        return _fail(str(e), e.exit_code)
    out = result.get("output", "")
    if out:
        print(out, file=sys.stdout if result["ok"] else sys.stderr)
    if result["ok"]:
        return 0
    # The app's own code passes through (Plumb apps share this table); a timeout or a
    # signal (no usable code) is a runtime error.
    code = result.get("exit_code")
    _fail(f"{app.id} {name} failed (exit {code})")
    return code if isinstance(code, int) and 0 < code < 256 else 3


def _cmd_start(args) -> int:
    resolved = _resolve(args, "serve")
    if isinstance(resolved, int):
        return resolved
    app, name = resolved
    from . import runner as runner_mod   # lazy: commands that never run an app stay fast
    try:
        result = runner_mod.start(app.id, name, root=discovery.hub_root(args.root))
    except runner_mod.RunnerError as e:
        return _fail(str(e), e.exit_code)
    print(f"started {app.id}/{name} (pid {result['pid']}), log: {result['log']}")
    if app.action(name).url_pattern:
        print("tip: `plumbcenter ps` shows the URL once the app prints it")
    else:
        print(f"tip: `plumbcenter stop {app.id}` closes it")
    return 0


def _cmd_stop(args) -> int:
    resolved = _resolve(args, "serve")
    if isinstance(resolved, int):
        return resolved
    app, name = resolved
    from . import runner as runner_mod   # lazy: commands that never run an app stay fast
    try:
        result = runner_mod.stop(app.id, name)
    except runner_mod.RunnerError as e:
        return _fail(str(e), e.exit_code)
    print(f"stopped {app.id}/{name}" if result.get("was_running") else f"{app.id}/{name} was not running")
    return 0


def _cmd_ps(args) -> int:
    from . import runner as runner_mod   # lazy: commands that never run an app stay fast
    procs = runner_mod.status()
    if args.json:
        print(json.dumps(procs, indent=2))
        return 0
    if not procs:
        print("no running apps")
        return 0
    rows = [[p["app"], p["action"], str(p["pid"]), p.get("url") or "-", p.get("log") or "-"] for p in procs]
    print(_table(["app", "action", "pid", "url", "log"], rows))
    return 0


def _cmd_logs(args) -> int:
    resolved = _resolve(args, "serve")
    if isinstance(resolved, int):
        return resolved
    app, name = resolved
    from .runner import tail_log
    print(tail_log(app.id, name))
    return 0


def _cmd_open(args) -> int:
    app = get_app(args.app)
    if app is None:
        return _fail(unknown_app_message(args.app), code=2)
    from . import runner as runner_mod   # lazy: commands that never run an app stay fast
    try:
        result = runner_mod.open_app(app.id, root=discovery.hub_root(args.root))
    except runner_mod.RunnerError as e:
        return _fail(str(e), e.exit_code)
    if not result.get("opened"):
        return _fail(not_installed_message(app.id), code=2)
    print(f"opened {result['opened']}")
    return 0


def _cmd_status(args) -> int:
    """Each app's state and the one command that moves it forward. No network: update
    state comes from the last `updates --refresh`."""
    from .mcp import status_rows

    rows = status_rows(args.root)
    broken = any(r["state"] == "broken" for r in rows)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 1 if broken else 0
    print(_table(["app", "state", "next"],
                 [[r["app"], r["state"], r["command"] or r["hint"] or "-"] for r in rows]))
    if not any(r["installed"] for r in rows):
        print("nothing installed yet. Try one: plumbcenter install plumbdoctor, "
              "then plumbcenter run plumbdoctor demo")
    elif all(r["update"] is None for r in rows if r["installed"]):
        print("tip: run `plumbcenter updates --refresh` to also see which apps have an update")
    return 1 if broken else 0   # the check ran and an installed app cannot run


def _cmd_setup(args) -> int:
    app = get_app(args.app)
    if app is None:
        return _fail(unknown_app_message(args.app), code=2)
    from . import runner as runner_mod   # lazy: commands that never run an app stay fast
    root = discovery.hub_root(args.root)
    try:
        runner_mod._check_installed(app, root)   # refuse before promising a long set-up
        print(f"setting up {app.id}: creating .venv and installing dependencies (this can take a few minutes)...",
              file=sys.stderr, flush=True)
        result = runner_mod.setup_venv(app.id, root=root)
    except runner_mod.RunnerError as e:
        return _fail(str(e), e.exit_code)
    print(f"{result['message']}: {result['path']}")
    return 0


def _cmd_gui(args) -> int:
    """Launch the native desktop hub."""
    try:
        from .gui.app import main as gui_main
    except Exception as exc:
        return _fail(f"GUI is not available: {exc}", code=3)
    argv = ["plumbcenter"] + ["--minimized"] * args.minimized + ["--check-updates"] * args.check_updates
    try:
        code = gui_main(argv)
    except Exception as exc:
        return _fail(str(exc), code=3)
    return int(code or 0)


def _cmd_updates(args) -> int:
    """Print cached update metadata; --refresh checks GitHub and rewrites the cache."""
    from . import shared_settings, updater

    if args.enable or args.disable:
        if not shared_settings.save_setting("update_check", bool(args.enable)):
            return _fail(f"could not write {shared_settings.settings_path()}", code=3)
        print(f"update checks {'on' if args.enable else 'off'} ({shared_settings.settings_path()})")
        if args.enable and updater.checks_disabled():
            print(f"note: {updater.checks_disabled()}")
        return 0
    if args.refresh:
        if updater.checks_disabled():
            return _fail(f"{updater.checks_disabled()}; `plumbcenter updates --enable` turns them back on", code=2)
        try:
            statuses = updater.check_updates(root=discovery.hub_root(args.root))
        except Exception as exc:  # noqa: BLE001 - check_updates already isolates per-app failures
            return _fail(str(exc), code=3)
        if not args.no_cache:
            updater.save_cache(statuses)
        rows = [updater.status_to_dict(s) for s in statuses]
        generated_at = None if args.no_cache else updater.load_cache().get("generated_at")
    else:
        cache = updater.load_cache()
        rows = cache.get("statuses") or []
        generated_at = cache.get("generated_at")
        if not rows:
            print("plumbcenter: no cached update check yet; run `plumbcenter updates --refresh`")
            return 0

    if args.json:
        print(json.dumps({"generated_at": generated_at, "statuses": rows}, indent=2))
        return 0

    if generated_at:
        print(f"last checked: {generated_at}")
    headers = ["app", "state", "installed", "latest", "release", "asset"]
    table_rows = []
    for row in rows:
        table_rows.append([
            row.get("app_id") or "-",
            row.get("state") or "-",
            row.get("current") or ("yes" if row.get("installed") else "no"),
            row.get("latest") or "-",
            (row.get("published_at") or "-")[:10],
            row.get("asset_name") or "-",
        ])
    print(_table(headers, table_rows))
    return 0


def _cmd_check(args) -> int:
    from .check import CheckError, format_for, render, run_check, write_reports

    try:
        for out in args.out:
            format_for(out)   # refuse a bad path before running any demo
        report = run_check(args.apps, demo=args.demo, root=args.root)
        text = render(report, args.format)
        for path in write_reports(report, args.out):
            print(f"wrote {path}", file=sys.stderr)
    except CheckError as exc:
        return _fail(str(exc), code=2)
    print(text, end="")
    return 1 if report["summary"]["failed"] else 0


def _cmd_guide(args) -> int:
    from .guide import TOURS, as_dict, as_text, get_tour

    tours = TOURS
    if args.tour:
        tour = get_tour(args.tour)
        if tour is None:
            return _fail(f"unknown tour: {args.tour} (tours: {', '.join(t.id for t in TOURS)})")
        tours = [tour]
    if args.json:
        print(json.dumps([t for t in as_dict() if t["id"] in {x.id for x in tours}], indent=2))
        return 0
    print(as_text(tours), end="")
    if not args.tour:
        print("In the desktop hub, press ? for the same tours.")
    return 0


def _cmd_providers_health(args) -> int:
    """Ping enabled providers and append a redacted snapshot; or show saved history."""
    from .providers import health, history
    from .providers.store import ProviderError, ProviderStore

    if args.history:
        saved = history.load_history()
        if args.history > 0:
            saved = saved[-args.history:]
        summary = history.summarize_history(saved)
        if args.json:
            print(json.dumps({"history": saved, "summary": summary}, indent=2))
            return 0
        if not summary["providers"]:
            print("no provider health history yet; run `plumbcenter providers health`")
            return 0
        print(f"checks: {summary['checks']}  last: {summary['last_checked'] or '-'}")
        headers = ["provider", "state", "ok", "failed", "streak", "latency_ms", "quota"]
        rows = []
        for pid, row in summary["providers"].items():
            rows.append([pid, row["last_state"], str(row["ok"]), str(row["failed"]),
                         str(row["consecutive_failures"]), str(row["last_latency_ms"]),
                         row["last_quota"] or "-"])
        print(_table(headers, rows))
        return 0

    try:
        store = ProviderStore()
        entries = health.ping_all(store)
    except ProviderError as exc:
        return _fail(str(exc), exc.exit_code)
    snap = history.snapshot(entries)
    if not args.no_record:
        history.record(entries, checked_at=snap["checked_at"])
    summary = health.summarize(entries)
    if args.json:
        print(json.dumps({"checked_at": None if args.no_record else snap["checked_at"],
                          "summary": summary, "providers": snap["providers"]}, indent=2))
        return 1 if summary["failed"] else 0
    if not args.no_record:
        print(f"recorded: {snap['checked_at']}")
    headers = ["provider", "state", "latency_ms", "quota"]
    rows = [[e.id, e.state, str(e.latency_ms) if e.state != "skipped" else "-",
             e.quota if e.state != "skipped" else "-"] for e in entries]
    print(_table(headers, rows))
    print(f"{summary['ok']} ok, {summary['failed']} failed, {summary['skipped']} skipped"
          f" (avg {summary['avg_latency_ms']} ms)")
    return 1 if summary["failed"] else 0   # the check ran and a provider is down


def _provider_row(cfg) -> dict:
    """Public provider fields. Never includes an API key."""
    return {
        "id": cfg.id,
        "name": cfg.name,
        "kind": cfg.kind,
        "enabled": bool(cfg.enabled),
        "has_key": bool(cfg.has_key),
        "base_url": cfg.base_url,
        "default_model": cfg.default_model,
        "needs_key": bool(cfg.needs_key),
    }


def _cmd_providers_list(args) -> int:
    from .providers.store import ProviderError, ProviderStore

    try:
        rows = [_provider_row(cfg) for cfg in ProviderStore().list()]
    except ProviderError as exc:
        return _fail(str(exc), exc.exit_code)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    headers = ["id", "name", "enabled", "key", "model", "base_url"]
    table_rows = []
    for row in rows:
        table_rows.append([
            row["id"],
            row["name"],
            "yes" if row["enabled"] else "no",
            "saved" if row["has_key"] else ("n/a" if not row["needs_key"] else "no"),
            row["default_model"],
            row["base_url"],
        ])
    print(_table(headers, table_rows))
    return 0


def _stdin_is_console() -> bool:
    """isatty() is also True for NUL on Windows, where getpass would then wait on the console."""
    if not sys.stdin.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes
    import msvcrt
    try:
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    except (OSError, ValueError):
        return False
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(ctypes.c_ulong())))


def _cmd_providers_set_key(args) -> int:
    """Read the key from a hidden prompt or piped stdin. Never from argv (shell history, process lists)."""
    import getpass

    from .providers import PROVIDERS, get_provider
    from .providers.store import ProviderError, ProviderStore

    # Refuse a typo before the user types a secret into the prompt.
    if get_provider(args.provider) is None:
        return _fail(f"unknown provider: {args.provider} (known: {', '.join(p.id for p in PROVIDERS)})")
    try:
        console = _stdin_is_console()
        key = (getpass.getpass(f"API key for {args.provider}: ") if console
               else sys.stdin.readline()).strip()
        if not key:
            return _fail("no key given" if console else
                         f"no key on stdin; pipe one in, or run `plumbcenter providers set-key {args.provider}` "
                         "in a terminal for a hidden prompt")
        store = ProviderStore()
        store.configure(args.provider, api_key=key, enabled=True)
        if store.get_key(args.provider) != key:   # a backend that accepts and forgets
            return _fail("the credential store did not keep the key; check `plumbcenter gui` > Diagnostics", code=3)
    except ProviderError as exc:
        return _fail(str(exc), exc.exit_code)
    print(f"key saved for {args.provider.strip().lower()} (encrypted by the OS credential store, never written to providers.json)")
    return 0


def _cmd_diagnostics(args) -> int:
    from .diagnostics_bundle import export_bundle
    from .providers.store import ProviderStore

    res = export_bundle(args.out, root=discovery.hub_root(args.root), store=ProviderStore())
    print(f"wrote {res['path']} ({res['bytes']} bytes); keys, tokens and your home path are redacted")
    return 0


def _cmd_providers_set_default(args) -> int:
    from .providers.store import ProviderError, ProviderStore

    raw = (args.provider or "").strip().lower()
    provider_id = None if raw in ("", "none", "-") else raw
    try:
        ProviderStore().set_default(args.app, provider_id)
    except ProviderError as exc:
        return _fail(str(exc), exc.exit_code)
    if provider_id is None:
        print(f"default cleared: {args.app.strip().lower()}")
    else:
        print(f"default: {args.app.strip().lower()} -> {provider_id}")
    return 0


def _cmd_mcp(args) -> int:
    from . import mcp

    if args.mcp_command is None:
        return mcp.serve(sys.stdin.buffer, sys.stdout.buffer, args.root)
    try:
        return mcp.setup(args.client, args.print, args.all, args.root)
    except mcp.SetupError as exc:
        return _fail(str(exc), exc.exit_code)


def _cmd_skill(args) -> int:
    from . import mcp

    if args.skill_command == "path":
        print(mcp.skill_source())
        return 0
    print(f"installed the PlumbCenter skill: {mcp.skill_install()}")
    print("Claude Code loads it in new sessions.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plumbcenter",
        description="PlumbCenter: install, update, set up and launch the Plumbnote apps, and keep "
                    "your AI provider keys in one place.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="examples:\n"
               "  plumbcenter status                 what to do next with each app\n"
               "  plumbcenter install plumbdoctor    download an app (latest release)\n"
               "  plumbcenter run plumbdoctor        run its demo\n"
               "  plumbcenter start plumbdoctor      open its window\n"
               "  plumbcenter providers set-key openai\n"
               "  plumbcenter gui                    the desktop hub\n"
               "  plumbcenter guide                  step-by-step tours\n"
               "  plumbcenter check --demo --out report.html\n"
               "  plumbcenter mcp setup --all        connect Claude, Cursor, VS Code or a terminal agent\n"
               "\n"
               "exit codes (shared by all Plumb apps):\n"
               "  0    success\n"
               "  1    ran fine but the result is negative (a safety check refused, a provider is down,\n"
               "       `status` found a broken app)\n"
               "  2    usage or input error (bad flags, unknown app, not installed)\n"
               "  3    runtime error (network, git, missing tool, internal)\n"
               "  130  interrupted (Ctrl-C)\n"
               "  `run` passes the app's own exit code through.")
    parser.add_argument("--version", action="version", version=f"plumbcenter {__version__}")
    parser.add_argument("--debug", action="store_true",
                        help="print a traceback on unexpected errors (or set PLUMB_DEBUG=1)")
    parser.add_argument("--root", dest="root", default=None,
                        help="folder that holds the app checkouts (default: $PLUMBCENTER_HOME; else, "
                             "when run from a source clone, the clone's parent folder; else "
                             "<PLUMBNOTE_HOME>/apps, i.e. ~/.plumbnote/apps)")

    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", help="list registered apps")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--remote", action="store_true", help="include GitHub stars/release (network)")
    p.set_defaults(func=_cmd_list)

    p = sub.add_parser("status", help="each app's state and what to do next (no network)")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.set_defaults(func=_cmd_status)

    p = sub.add_parser("info", help="show app info")
    p.add_argument("app", help="app id")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.set_defaults(func=_cmd_info)

    p = sub.add_parser("install", help="clone an app")
    p.add_argument("app", help="app id")
    p.add_argument("--tag", help="check out this release tag (default: the latest GitHub release)")
    p.add_argument("--main", action="store_true", help="clone the default branch, not a release")
    p.set_defaults(func=_cmd_install)

    p = sub.add_parser("uninstall", help="delete an app's checkout (refuses unsaved work)")
    p.add_argument("app", help="app id")
    p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p.add_argument("--force", action="store_true",
                   help="also delete uncommitted changes, unpushed commits and stashes")
    p.add_argument("--delete-ignored", action="store_true",
                   help="also delete git-ignored files in the folder (.env, local data)")
    p.add_argument("--foreign", action="store_true",
                   help="delete the folder even though PlumbCenter did not install it")
    p.set_defaults(func=_cmd_uninstall)

    p = sub.add_parser("update", help="pull an app (or --all)")
    p.add_argument("app", nargs="?", help="app id (required unless --all)")
    p.add_argument("--all", action="store_true", help="update every installed app")
    p.add_argument("--tag", help="fast-forward to this release tag (default: the latest GitHub release)")
    p.add_argument("--main", action="store_true", help="fast-forward to origin/<branch>, not a release")
    p.set_defaults(func=_cmd_update)

    p = sub.add_parser("setup", help="give an installed app its own .venv and dependencies (runs pip/npm)")
    p.add_argument("app", help="app id")
    p.set_defaults(func=_cmd_setup)

    p = sub.add_parser("run", help="run an action (default: demo)")
    p.add_argument("app", help="app id")
    p.add_argument("action", nargs="?", default="demo", help="action name (default: demo)")
    p.set_defaults(func=_cmd_run)

    p = sub.add_parser("start", help="start a serve action")
    p.add_argument("app", help="app id")
    p.add_argument("action", nargs="?", help="action name")
    p.set_defaults(func=_cmd_start)

    p = sub.add_parser("stop", help="stop a serve action")
    p.add_argument("app", help="app id")
    p.add_argument("action", nargs="?", help="action name")
    p.set_defaults(func=_cmd_stop)

    p = sub.add_parser("ps", help="list running processes")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.set_defaults(func=_cmd_ps)

    p = sub.add_parser("logs", help="tail an action log")
    p.add_argument("app", help="app id")
    p.add_argument("action", nargs="?", help="action name")
    p.set_defaults(func=_cmd_logs)

    p = sub.add_parser("open", help="open an app")
    p.add_argument("app", help="app id")
    p.set_defaults(func=_cmd_open)

    p = sub.add_parser("gui", help="open the desktop hub")
    p.add_argument("--minimized", action="store_true", help="start minimized / in the tray")
    p.add_argument("--check-updates", action="store_true", help="check for updates on launch")
    p.set_defaults(func=_cmd_gui)

    p = sub.add_parser("updates", help="show cached update metadata or refresh it")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--refresh", action="store_true", help="check GitHub and rewrite the cache (network)")
    p.add_argument("--no-cache", action="store_true", help="with --refresh, do not write the cache")
    onoff = p.add_mutually_exclusive_group()
    onoff.add_argument("--disable", action="store_true",
                       help="turn off every GitHub release check (writes \"update_check\": false to settings.json)")
    onoff.add_argument("--enable", action="store_true", help="turn release checks back on")
    p.set_defaults(func=_cmd_updates)

    p = sub.add_parser("check", help="check that apps can run (optionally their demos) and write reports",
                       description="One result per app: fails when it is not installed (if named), broken or "
                                   "needs setup, or with --demo when its demo fails. Exit 1 when any fails.")
    p.add_argument("apps", nargs="*", help="app ids (default: every installed app)")
    p.add_argument("--demo", action="store_true", help="also run each app's demo action (runs the app's code)")
    p.add_argument("--format", choices=["text", "json", "md", "html", "junit"], default="text",
                   help="what to print (default: text)")
    p.add_argument("--out", action="append", default=[], metavar="FILE",
                   help="also write a report; the extension picks the format: .html .json .xml (JUnit) .md "
                        ".txt (repeatable)")
    p.set_defaults(func=_cmd_check)

    p = sub.add_parser("guide", help="step-by-step tours of PlumbCenter (the same as ? in the desktop hub)")
    p.add_argument("tour", nargs="?", help="one tour id: first-app, providers, processes, updates, help")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.set_defaults(func=_cmd_guide)

    p = sub.add_parser("diagnostics", help="write a redacted diagnostics bundle (.json or .zip)")
    p.add_argument("out", nargs="?", default="plumbcenter-diagnostics.json", help="output file")
    p.set_defaults(func=_cmd_diagnostics)

    p = sub.add_parser("mcp", help="run the MCP server (stdio) for Claude, Cursor, VS Code and terminal agents",
                       description="With no subcommand: a read-only MCP server on stdin/stdout "
                                   "(tools: list_apps, app_status, get_reference; resources and prompts). `mcp setup` connects a client.")
    p.set_defaults(func=_cmd_mcp)
    mcp_sub = p.add_subparsers(dest="mcp_command")
    p = mcp_sub.add_parser("setup", help="connect a client (default: print what each client needs, change nothing)")
    p.add_argument("--client", choices=["claude-desktop", "cursor", "gemini", "claude-code", "codex", "opencode",
                                        "vscode"],
                   help="claude-desktop, cursor and gemini: merge into their config file; "
                        "the others: print the command or snippet")
    p.add_argument("--print", action="store_true", help="print the JSON or commands and write nothing")
    p.add_argument("--all", action="store_true",
                   help="also connect every installed Plumb app that has an `mcp` command")
    p.set_defaults(func=_cmd_mcp)

    p = sub.add_parser("skill", help="the PlumbCenter skill for Claude")
    skill_sub = p.add_subparsers(dest="skill_command", required=True)
    skill_sub.add_parser("install", help="copy it to ~/.claude/skills/plumbcenter/ (Claude Code)").set_defaults(
        func=_cmd_skill)
    skill_sub.add_parser("path", help="print where the packaged SKILL.md is").set_defaults(func=_cmd_skill)

    providers = sub.add_parser("providers", help="list providers, save a key, or set a per-app default")
    providers_sub = providers.add_subparsers(dest="providers_command", required=True)
    p = providers_sub.add_parser("list", help="list providers (keys are never printed)")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.set_defaults(func=_cmd_providers_list)
    p = providers_sub.add_parser("set-key", help="save an API key (hidden prompt or piped stdin)")
    p.add_argument("provider", help="provider id")
    p.set_defaults(func=_cmd_providers_set_key)
    p = providers_sub.add_parser("set-default", help="set or clear the default provider for an app")
    p.add_argument("app", help="app id")
    p.add_argument("provider", help="provider id, or 'none' to clear")
    p.set_defaults(func=_cmd_providers_set_default)
    p = providers_sub.add_parser("health", help="ping enabled providers and save a redacted history snapshot")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--history", nargs="?", type=int, const=10, default=0,
                   help="show saved history instead of pinging (default last 10)")
    p.add_argument("--no-record", action="store_true", help="do not append a history snapshot")
    p.set_defaults(func=_cmd_providers_health)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # app output may contain unicode; never crash the console
        except (AttributeError, ValueError):
            pass
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return _fail("interrupted", code=130)
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 - one line on stderr, never a traceback unless asked
        if args.debug or os.environ.get("PLUMB_DEBUG", "") not in ("", "0"):
            traceback.print_exc()
        return _fail(str(e) or e.__class__.__name__, code=3)

