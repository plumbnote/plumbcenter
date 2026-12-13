"""Guided tours of PlumbCenter, shared by `plumbcenter guide` (CLI), the `?` guide in the desktop hub
and the MCP `plumbcenter://guide` resource. Pure data, no Qt.

Each step names the GUI page it is about (``page``, a MainWindow nav key) and the CLI command that
does the same thing (``cli``), so both front ends tell the same story.
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional


class Step(NamedTuple):
    title: str
    body: str
    page: str
    cli: Optional[str] = None


class Tour(NamedTuple):
    id: str
    title: str
    summary: str
    steps: List[Step]


TOURS: List[Tour] = [
    Tour("first-app", "Install and run your first app",
         "From nothing installed to a running Plumb app.", [
             Step("See what is available",
                  "The Apps page lists the seven Plumbnote apps, installed or not, with a one-line purpose "
                  "and what to do next with each one.", "apps", "plumbcenter status"),
             Step("Already installed elsewhere?",
                  "An app you installed with its own installer (a desktop build, or pip or pipx) shows "
                  "Installed outside PlumbCenter on its card. You can launch and stop it from there. Installing, "
                  "setting up and updating it are its installer's job, so the card hides those buttons and Demo.",
                  "apps", "plumbcenter start plumbcheck"),
             Step("Install an app",
                  "Click Install on a card. PlumbCenter clones the app's latest GitHub release into the "
                  "apps folder (Settings shows where). Nothing runs yet.", "apps", "plumbcenter install plumbscout"),
             Step("Set it up",
                  "Click Set up. The app gets its own .venv and its dependencies are installed with pip "
                  "(or npm). This can take a few minutes the first time.", "apps", "plumbcenter setup plumbscout"),
             Step("Run its demo",
                  "Click Demo to see the app work on its bundled sample data. Nothing else starts.",
                  "apps", "plumbcenter run plumbscout demo"),
             Step("Launch it",
                  "The main button on the card starts the app itself, with the label that fits it: Launch for "
                  "an app with its own window or screen, Open in terminal for a command-line app (a terminal "
                  "window opens, ready for its commands). Running apps appear on the Processes page.",
                  "apps", "plumbcenter start plumbscout"),
         ]),
    Tour("providers", "Add an AI provider key",
         "Save a key once; every Plumb app that uses AI can read it.", [
             Step("Open Providers",
                  "Each card is one of eight providers (OpenAI, Anthropic, Google Gemini, OpenRouter, Groq, Z.ai, "
                  "a local Ollama, Kilo). A key is stored in the OS credential store, never in plain text.",
                  "providers", "plumbcenter providers list"),
             Step("Save a key",
                  "Paste the key into the card and click Save, then Test connection. In a terminal the key is read from a hidden "
                  "prompt or from stdin, never from the command line.", "providers",
                  "plumbcenter providers set-key openai"),
             Step("Pick a default per app",
                  "In the table under the cards, choose which provider each app uses by default. Apps read "
                  "this from ~/.plumbnote/providers.json.",
                  "providers", "plumbcenter providers set-default plumbdoctor openai"),
             Step("Check health",
                  "Check health pings each enabled provider and keeps a redacted history (never the key).",
                  "providers", "plumbcenter providers health"),
         ]),
    Tour("processes", "Watch and stop running apps",
         "Everything PlumbCenter started, in one place.", [
             Step("Start an app",
                  "Click the main button on an app's card (Launch, or Open in terminal for a command-line app). "
                  "PlumbCenter tracks the process and its log.",
                  "apps", "plumbcenter start plumbscout"),
             Step("See what is running",
                  "The Processes page lists each running app with its action, PID, uptime and URL when it has one.",
                  "processes", "plumbcenter ps"),
             Step("Read the log",
                  "Select a row: its log appears under the table and follows the app's output as it runs. "
                  "An app opened in a terminal has no log here: its output stays in that terminal window.",
                  "processes", "plumbcenter logs plumbscout"),
             Step("Stop it",
                  "Select the row and click Stop. PlumbCenter ends the whole process tree it started.", "processes",
                  "plumbcenter stop plumbscout"),
         ]),
    Tour("updates", "Keep apps up to date",
         "Compare installed apps with their latest GitHub releases.", [
             Step("Check for updates",
                  "The Updates page asks the public GitHub API for each app's latest release. Nothing is "
                  "installed without a click. Turn checks off with `plumbcenter updates --disable` or "
                  "PLUMBNOTE_NO_UPDATE_CHECK=1.",
                  "updates", "plumbcenter updates --refresh"),
             Step("Update an app",
                  "Click Update to fast-forward an app to its latest release. A folder with local changes "
                  "is never overwritten.", "updates", "plumbcenter update plumbscout"),
         ]),
    Tour("help", "Get help when something breaks",
         "Find out what is wrong and share it safely.", [
             Step("Read the app's next step",
                  "A broken app says why on its card, with the fix to try.", "apps", "plumbcenter status"),
             Step("Check every app at once",
                  "Check runs each installed app's demo and writes a report as HTML, JSON, JUnit or Markdown.",
                  "apps", "plumbcenter check --demo --out report.html"),
             Step("Export diagnostics",
                  "On the Diagnostics page, Run checks tests your environment and Export bundle writes a "
                  "file with keys, tokens and your home path redacted, ready to attach to an issue.", "diagnostics",
                  "plumbcenter diagnostics"),
         ]),
]


def get_tour(tour_id: str) -> Optional[Tour]:
    return next((t for t in TOURS if t.id == tour_id.strip().lower()), None)


def as_text(tours: Optional[List[Tour]] = None) -> str:
    """Plain-text rendering used by `plumbcenter guide` and the MCP resource."""
    out: List[str] = []
    for tour in tours or TOURS:
        out += [f"{tour.title} ({tour.id})", tour.summary, ""]
        for n, step in enumerate(tour.steps, 1):
            out.append(f"  {n}. {step.title}")
            out.append(f"     {step.body}")
            out.append(f"     Desktop: {step.page.capitalize()} page" + (f"   CLI: {step.cli}" if step.cli else ""))
        out.append("")
    return "\n".join(out)


def as_dict() -> List[Dict]:
    return [{"id": t.id, "title": t.title, "summary": t.summary, "steps": [s._asdict() for s in t.steps]}
            for t in TOURS]
