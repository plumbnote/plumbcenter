"""Static registry of Plumbnote open-source apps (the single source of truth).

Pure data, no I/O. Every other module imports from here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

GITHUB_OWNER = "plumbnote"


@dataclass(frozen=True)
class Action:
    """Something the hub can do with an installed app.

    kind "run":   short-lived command; hub waits and captures output.
    kind "serve": long-lived process; hub starts it detached and tracks its PID.
    argv placeholders: "{python}" -> the app's own .venv interpreter when "Set up" created
    one, else the hub's. Other executables (node, npm) are resolved with shutil.which by
    the runner. Never run via a shell.
    """

    name: str                       # e.g. "demo", "studio"
    label: str
    kind: str                       # "run" | "serve"
    argv: Tuple[str, ...]
    ok_exit_codes: Tuple[int, ...] = (0,)
    url_pattern: Optional[str] = None   # regex for the public URL shown in status/UI
    launch_pattern: Optional[str] = None  # regex for a private launch link (may hold a token); only used by `open`, never shown
    requires: Tuple[str, ...] = ()      # executables that must be on PATH
    console: bool = False               # opens in its own terminal window (command-line apps)
    windowed: bool = False              # a desktop window: run with pythonw.exe, so no console opens


@dataclass(frozen=True)
class AppSpec:
    id: str
    name: str
    tagline: str
    stage: str                      # "released" | "beta" (released, the repo says Beta) | "preview" (no release)
    dir_names: Tuple[str, ...]      # candidate local directory names, first = clone target
    actions: Tuple[Action, ...] = ()
    version_file: Optional[str] = None  # JSON file with a "version" key, e.g. package.json
    extras: str = ""                # pip extras "Set up" installs, e.g. "gui" -> pip install -e .[gui]
    uses_providers: bool = True     # reads a default provider from providers.json (README "Works with")
    tui: bool = False               # console app whose Start Menu shortcut opens `<id> tui` (the <id>-tui script)

    @property
    def repo(self) -> str:
        return f"{GITHUB_OWNER}/{self.id}"

    @property
    def clone_url(self) -> str:
        return f"https://github.com/{self.repo}.git"

    @property
    def web_url(self) -> str:
        return f"https://github.com/{self.repo}"

    def action(self, name: str) -> Optional[Action]:
        return next((a for a in self.actions if a.name == name), None)


def _demo() -> Action:
    return Action("demo", "Run demo", "run", ("{python}", "demo/run.py"), requires=("python",))


def _terminal(module: str) -> Action:
    """A command-line app has no window: open a terminal with its help, ready for the next command."""
    # shortcut: uses cmd.exe, so Windows only; add a POSIX terminal if the GUI ships for macOS/Linux.
    return Action("terminal", "Open in terminal", "serve", ("cmd", "/k", "{python}", "-m", module, "--help"),
                  requires=("python",), console=True)


def _tui(module: str) -> Action:
    """A command-line app's full-screen terminal UI (its `tui` extra) in its own console window.

    `cmd /c ... || pause` closes the window when the user quits, and keeps it open only when the app
    fails (e.g. exit 3 with its "pip install ...[tui]" hint); "Open in terminal" remains the fallback.
    runner._command_line quotes the line for cmd.exe.
    """
    # shortcut: uses cmd.exe, so Windows only, like _terminal.
    return Action("app", "Launch", "serve", ("cmd", "/c", "{python}", "-m", module, "tui", "||", "pause"),
                  requires=("python",), console=True)


def _gui(module: str) -> Action:
    """Launch the app's desktop window as a tracked process (Stop / Logs work on it)."""
    return Action("app", "Launch", "serve", ("{python}", "-m", module), requires=("python",), windowed=True)


REGISTRY: Tuple[AppSpec, ...] = (
    AppSpec(
        "plumbcheck", "PlumbCheck", "Local regression tests for what your AI agent does.",
        "released", ("plumbcheck", "plumcheck"), version_file="package.json", uses_providers=False,
        actions=(
            # The PlumbCheck demo exits 1 on purpose (it demonstrates caught regressions).
            Action("demo", "Run demo", "run", ("node", "bin/plumbcheck.js", "demo"),
                   ok_exit_codes=(0, 1), requires=("node",)),
            Action("studio", "Launch", "serve", ("node", "bin/plumbcheck.js", "studio"),
                   url_pattern=r"https?://(?:127\.0\.0\.1|localhost):\d+",
                   launch_pattern=r"https?://(?:127\.0\.0\.1|localhost):\d+/#auth=[0-9a-fA-F]+",
                   requires=("node",)),
        ),
    ),
    AppSpec("plumbcode", "PlumbCode", "Hand a coding task between AI subscriptions in one Git workspace.",
            "beta", ("plumbcode",), extras="tui", tui=True,
            actions=(_tui("plumbcode"), _terminal("plumbcode"),
                     Action("demo", "Run demo", "run", ("{python}", "-m", "plumbcode", "demo"),
                            requires=("python",)))),
    AppSpec("plumbdoctor", "PlumbDoctor", "Failure diagnosis for automation workflows.",
            "released", ("plumbdoctor",), extras="gui,ai",
            actions=(_gui("plumbdoctor.gui.app"), _demo())),
    AppSpec("plumbgate", "PlumbGate", "An approval policy for agent tool calls.",
            "beta", ("plumbgate",), extras="gui",
            actions=(_gui("plumbgate.gui"), _demo())),
    AppSpec("plumbscout", "PlumbScout", "Structured extraction and change detection.",
            "released", ("plumbscout",), uses_providers=False,
            actions=(_gui("plumbscout.gui"), _demo())),
    AppSpec("plumbstudio", "PlumbStudio", "A draft and approval workflow for marketing teams.",
            "beta", ("plumbstudio",), extras="gui",
            actions=(_gui("plumbstudio.ui.app"), _demo())),
    # A CLI and MCP stdio server with a terminal UI (Launch opens the bundled sample);
    # "tools" lists the demo fixture's tool definitions.
    AppSpec("plumbbridge", "PlumbBridge", "OpenAPI operations as agent tools (local MCP server).",
            "preview", ("plumbbridge",), uses_providers=False, extras="tui", tui=True,
            actions=(_tui("plumbbridge"), _terminal("plumbbridge"),
                     Action("tools", "List demo tools", "run",
                            ("{python}", "-m", "plumbbridge", "tools", "demo/fixture.json"),
                            requires=("python",)),
                     _demo())),
)


def get_app(app_id: str) -> Optional[AppSpec]:
    app_id = app_id.strip().lower()
    return next((a for a in REGISTRY if a.id == app_id), None)


def unknown_app_message(app_id: str) -> str:
    """One line that also says which ids exist, so a typo is fixed without opening --help."""
    return f"unknown app: {app_id} (known apps: {', '.join(a.id for a in REGISTRY)})"


def not_installed_message(app_id: str) -> str:
    return f"{app_id} is not installed; install it first: plumbcenter install {app_id}"
