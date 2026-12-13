"""Post or update one PlumbCenter results comment on the current pull request (used by action.yml).

Needs `pull-requests: write`. On pull requests from forks the token is read-only: it warns and exits 0
instead of failing the job. Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional, Tuple

API = "https://api.github.com"
Request = Callable[[str, str, Optional[Dict[str, Any]]], Tuple[int, Any]]


def marker(key: str) -> str:
    safe = re.sub(r"[^\w.-]", "_", str(key))
    return f"<!-- plumbcenter-report:{safe} -->"


def github(token: str) -> Request:
    def request(method: str, url: str, body: Optional[Dict[str, Any]] = None) -> Tuple[int, Any]:
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "plumbcenter-action"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, None
    return request


def upsert_comment(request: Request, repo: str, number: int, body: str, key: str = "default") -> Dict[str, Any]:
    tag = marker(key)
    text = f"{tag}\n{body}"[:65000]
    existing = None
    for page in range(1, 11):
        status, comments = request("GET", f"{API}/repos/{repo}/issues/{number}/comments?per_page=100&page={page}", None)
        if status != 200:
            return {"ok": False, "status": status}
        existing = next((c for c in comments if str(c.get("body", "")).startswith(tag)), None)
        if existing or len(comments) < 100:
            break
    if existing:
        status, _ = request("PATCH", f"{API}/repos/{repo}/issues/comments/{existing['id']}", {"body": text})
    else:
        status, _ = request("POST", f"{API}/repos/{repo}/issues/{number}/comments", {"body": text})
    return {"ok": 200 <= status < 300, "status": status, "updated": existing is not None}


def main(argv) -> int:
    report, key = argv[1], (argv[2] if len(argv) > 2 else "default")
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            number = (json.load(fh).get("pull_request") or {}).get("number")
        if not number:
            print("PlumbCenter: not a pull request event; skipping the comment.")
            return 0
        with open(report, encoding="utf-8") as fh:
            body = fh.read()
        result = upsert_comment(github(os.environ["GITHUB_TOKEN"]), os.environ["GITHUB_REPOSITORY"], number, body, key)
    except (OSError, KeyError, ValueError) as exc:
        print(f"::warning title=PlumbCenter::Could not comment on the pull request: {exc}")
        return 0
    if result["ok"]:
        print(f"PlumbCenter: {'updated' if result['updated'] else 'posted'} the results comment on #{number}.")
    else:
        print(f"::warning title=PlumbCenter::Could not comment on the pull request (HTTP {result['status']}). "
              'Grant "pull-requests: write", or ignore this on pull requests from forks.')
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
