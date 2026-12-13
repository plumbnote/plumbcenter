"""PlumbCenter's theme: the shared Plumbnote design system with PlumbCenter's accent.

Tokens, stylesheet, fonts and icons live in ``plumbnote_common`` so every Plumb app looks
the same; this module only binds them to PlumbCenter (app id, accent) and keeps the names
the rest of the GUI already uses.
"""

from __future__ import annotations

from plumbnote_common import design
from plumbnote_common.design import Palette as ThemeTokens   # noqa: F401  (old name, same fields)
from plumbnote_common.qt import build_stylesheet as _shared_stylesheet
from plumbnote_common.qt import resolve_theme

APP_ID = "plumbcenter"
BRAND_ACCENT = design.APP_ACCENTS[APP_ID][0]
THEMES = ("dark", "light", "system")


def normalize_theme(name) -> str:
    """A stored preference: "dark", "light" or "system"; anything else is "dark"."""
    value = str(name or "").strip().lower()
    return value if value in THEMES else "dark"


def get_tokens(theme_name: str = "dark") -> ThemeTokens:
    """The palette for a theme preference ("system" follows the OS)."""
    return design.palette(resolve_theme(normalize_theme(theme_name)), APP_ID)


def build_stylesheet(theme_name: str = "dark") -> str:
    """The application QSS for a theme preference."""
    return _shared_stylesheet(get_tokens(theme_name))
