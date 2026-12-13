"""Every `plumbcenter ...` command in the README, docs/ and examples/ names a real subcommand and real flags."""
import argparse
import re
import shlex
from pathlib import Path

import pytest

from plumbcenter.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
FILES = [ROOT / "README.md", ROOT / "SUPPORT.md", ROOT / "CONTRIBUTING.md", *[p for p in sorted((ROOT / "docs").glob("*.md")) if not p.name.startswith("SPEC")],  # SPECs are history
         *sorted((ROOT / "docs").glob("_posts/*.md")), *sorted((ROOT / "examples").glob("*/README.md")),
         ROOT / "action.yml"]


def commands(text):
    """`plumbcenter ...` lines in fenced blocks, and inline `plumbcenter ...` code spans."""
    found = []
    for block in re.findall(r"```[a-z]*\n(.*?)```", text, re.S):
        for line in block.splitlines():
            for part in line.split("|"):
                part = part.strip()
                if part.startswith("plumbcenter "):
                    found.append(part)
    found += [m for m in re.findall(r"`(plumbcenter [^`]+)`", text)]
    return found


def check(cmd):
    tokens = [t.strip("[]") for t in shlex.split(cmd.replace("\\|", "|"), comments=True)][1:]
    parser = build_parser()
    for token in tokens:
        if token.startswith("--"):
            opts = {o for a in parser._actions for o in a.option_strings}
            assert token.split("=")[0] in opts, f"{cmd!r}: {token} is not an option here"
            continue
        sub = next((a for a in parser._actions if isinstance(a, argparse._SubParsersAction)), None)
        if sub is not None and token in sub.choices:
            parser = sub.choices[token]
        elif sub is not None and sub.required and not token.startswith(("<", "...")):
            pytest.fail(f"{cmd!r}: {token} is not a subcommand")


def test_documented_commands_exist():
    seen = 0
    for path in FILES:
        for cmd in commands(path.read_text(encoding="utf-8")):
            check(cmd)
            seen += 1
    assert seen > 80


def test_the_checker_catches_mistakes():
    for bad in ("plumbcenter check --nope", "plumbcenter providers frobnicate x", "plumbcenter updates --off"):
        with pytest.raises(BaseException):
            check(bad)
