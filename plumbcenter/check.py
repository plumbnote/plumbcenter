"""`plumbcenter check`: can these Plumb apps run here? One case per app, as text, JSON, Markdown, HTML or JUnit.

A case fails when the app is not installed (and was named), is broken, still needs `setup`, or (with
`demo=True`) its demo action exits with a code the registry does not accept. The JSON shape is
described by ``plumbcenter/schema/check-report.schema.json``.
"""
from __future__ import annotations

import html
import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import __version__
from .registry import get_app, unknown_app_message

FORMATS = ("text", "json", "md", "html", "junit")
EXTENSIONS = {".txt": "text", ".json": "json", ".md": "md", ".html": "html", ".htm": "html", ".xml": "junit"}
FAILING_STATES = ("not-installed", "broken", "needs-setup")


class CheckError(Exception):
    """Bad input (exit 2): an unknown app id, or nothing to check."""


def format_for(path: str) -> str:
    fmt = EXTENSIONS.get(Path(path).suffix.lower())
    if fmt is None:
        raise CheckError(f"cannot tell the report format of {path!r}; use one of: {', '.join(EXTENSIONS)}")
    return fmt


def _demo_action(app_id: str) -> Optional[str]:
    app = get_app(app_id)
    runs = [a.name for a in app.actions if a.kind == "run"] if app else []
    return "demo" if "demo" in runs else (runs[0] if runs else None)


def run_check(app_ids: Sequence[str] = (), demo: bool = False, root=None) -> Dict[str, Any]:
    """The report dict. ``app_ids`` empty = every installed app."""
    from .mcp import status_rows
    from . import runner

    for app_id in app_ids:
        if get_app(app_id) is None:
            raise CheckError(unknown_app_message(app_id))
    wanted = [a.strip().lower() for a in app_ids]
    rows = [r for r in status_rows(root) if (r["app"] in wanted if wanted else r["installed"])]
    if not rows:
        raise CheckError("nothing is installed; name the apps to check, e.g. `plumbcenter check plumbscout`")
    cases = []
    for r in rows:
        start = time.monotonic()
        case = {"app": r["app"], "state": r["state"], "status": "passed", "message": r["reason"] or r["state"],
                "fix": r["command"] or r["hint"], "action": None, "exit_code": None, "output": ""}
        if r["state"] in FAILING_STATES:
            case["status"] = "failed"
        elif demo:
            case["action"] = action = _demo_action(r["app"])
            if action is None:
                case["status"], case["message"] = "skipped", "no run action to try"
            else:
                try:
                    res = runner.run_action(r["app"], action, root=root)
                except runner.RunnerError as exc:
                    res = {"ok": False, "exit_code": None, "output": str(exc)}
                case["exit_code"], case["output"] = res.get("exit_code"), res.get("output") or ""
                if res["ok"]:
                    case["message"] = f"`{action}` passed (exit {res['exit_code']})"
                else:
                    case["status"] = "failed"
                    case["message"] = f"`{action}` failed (exit {res.get('exit_code')})"
                    case["fix"] = f"plumbcenter run {r['app']} {action}"
        case["duration_s"] = round(time.monotonic() - start, 3)
        cases.append(case)
    summary = {k: sum(1 for c in cases if c["status"] == k) for k in ("passed", "failed", "skipped")}
    return {"tool": "plumbcenter", "version": __version__, "demo": demo,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "summary": {"total": len(cases), **summary}, "cases": cases}


def _headline(report: Dict[str, Any]) -> str:
    s = report["summary"]
    verdict = "FAILED" if s["failed"] else "PASSED"
    return f"PlumbCenter check {verdict}: {s['passed']} passed, {s['failed']} failed, {s['skipped']} skipped"


def _md_cell(text: Any) -> str:
    return str(text or "-").replace("|", "\\|").replace("\n", " ")


def render(report: Dict[str, Any], fmt: str) -> str:
    cases = report["cases"]
    if fmt == "json":
        return json.dumps(report, indent=2) + "\n"
    if fmt == "text":
        from .cli import _table
        rows = [[c["app"], c["status"], c["message"], c["fix"] or "-"] for c in cases]
        return _table(["app", "result", "detail", "next"], rows) + "\n" + _headline(report) + "\n"
    if fmt == "md":
        lines = [f"### {_headline(report)}", "", "| App | Result | Detail | Next step |", "|---|---|---|---|"]
        lines += [f"| {c['app']} | {'**failed**' if c['status'] == 'failed' else c['status']} | {_md_cell(c['message'])} | "
                  f"{_md_cell(c['fix'] and '`' + c['fix'] + '`')} |" for c in cases]
        lines += ["", f"<sub>plumbcenter {report['version']}, {report['generated_at']}</sub>", ""]
        return "\n".join(lines)
    if fmt == "html":
        e = html.escape
        body = "".join(
            f"<tr class={c['status']}><td>{e(c['app'])}</td><td>{e(c['status'])}</td><td>{e(c['message'])}</td>"
            f"<td><code>{e(c['fix'] or '-')}</code></td><td>{c['duration_s']}</td></tr>"
            + (f"<tr><td colspan=5><pre>{e(c['output'])}</pre></td></tr>" if c["output"] else "")
            for c in cases)
        return ("<!DOCTYPE html><html lang=en><meta charset=utf-8><title>PlumbCenter check</title>"
                "<style>body{font:14px system-ui,sans-serif;margin:2rem;color:#1b1b1f}table{border-collapse:collapse}"
                "td,th{border:1px solid #ccd;padding:.4rem .6rem;text-align:left;vertical-align:top}"
                ".passed td:nth-child(2){color:#11734b}.failed td:nth-child(2){color:#b3261e;font-weight:600}"
                "pre{margin:0;max-height:20rem;overflow:auto;white-space:pre-wrap}</style>"
                f"<h1>{e(_headline(report))}</h1><p>plumbcenter {e(report['version'])}, {e(report['generated_at'])}</p>"
                "<table><tr><th>App</th><th>Result</th><th>Detail</th><th>Next step</th><th>Seconds</th></tr>"
                f"{body}</table></html>\n")
    if fmt == "junit":
        s = report["summary"]
        suite = ET.Element("testsuite", name="plumbcenter check", tests=str(s["total"]), failures=str(s["failed"]),
                           skipped=str(s["skipped"]), errors="0", timestamp=report["generated_at"],
                           time=str(round(sum(c["duration_s"] for c in cases), 3)))
        for c in cases:
            tc = ET.SubElement(suite, "testcase", classname="plumbcenter", name=c["app"], time=str(c["duration_s"]))
            if c["status"] == "failed":
                ET.SubElement(tc, "failure", message=c["message"]).text = c["output"] or c["fix"] or c["message"]
            elif c["status"] == "skipped":
                ET.SubElement(tc, "skipped", message=c["message"])
        return ET.tostring(suite, encoding="unicode", xml_declaration=True) + "\n"
    raise CheckError(f"unknown format {fmt!r}; use one of: {', '.join(FORMATS)}")


def write_reports(report: Dict[str, Any], outs: List[str]) -> List[Path]:
    paths = []
    for out in outs:
        path = Path(out)
        text = render(report, format_for(out))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    return paths
