"""Brand mark and app monogram tiles (QPainter), plus Lucide glyphs from plumbnote-common."""

from __future__ import annotations

from typing import Dict, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from plumbnote_common.qt import icon as lucide_icon

from .theme import BRAND_ACCENT

# Two-letter monogram + catalogue colour per app (600-level shades: white text stays >= 3:1).
APP_VISUALS: Dict[str, Tuple[str, str, str]] = {
    "plumbcheck": ("Pc", "#0284c7", "#79ccf3"),
    "plumbcode": ("Cd", "#4f46e5", "#a5b4fc"),
    "plumbdoctor": ("Dr", "#059669", "#6ee7b7"),
    "plumbgate": ("Gt", "#d97706", "#fcd34d"),
    "plumbscout": ("Sc", "#db2777", "#f9a8d4"),
    "plumbstudio": ("St", "#7c3aed", "#c4b5fd"),
    "plumbbridge": ("Br", "#0d9488", "#5eead4"),
}


def make_brand_pixmap(size: int = 40) -> QPixmap:
    """Render the PlumbCenter brand icon (rounded tile + geometric plumb-bob)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    rect = QRectF(1, 1, size - 2, size - 2)
    radius = size * 0.24
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#0d2233"))
    grad.setColorAt(1.0, QColor("#153a54"))
    p.setBrush(grad)
    p.setPen(QPen(QColor(BRAND_ACCENT), max(1.2, size * 0.045)))
    p.drawRoundedRect(rect, radius, radius)

    # Plumb-bob diamond + vertical line
    cx = size / 2.0
    pen = QPen(QColor(BRAND_ACCENT), max(1.5, size * 0.065), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(cx, size * 0.18), QPointF(cx, size * 0.36))

    path = QPainterPath()
    path.moveTo(cx, size * 0.34)
    path.lineTo(size * 0.72, size * 0.56)
    path.lineTo(cx, size * 0.82)
    path.lineTo(size * 0.28, size * 0.56)
    path.closeSubpath()
    p.setBrush(QColor(BRAND_ACCENT))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(path)

    # Inner highlight dot
    p.setBrush(QColor("#0d2233"))
    p.drawEllipse(QPointF(cx, size * 0.56), size * 0.075, size * 0.075)
    p.end()
    return pm


def make_brand_icon() -> QIcon:
    """Return a multi-resolution QIcon for the application window."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(make_brand_pixmap(sz))
    return icon


def make_app_tile(app_id: str, size: int = 44) -> QPixmap:
    """A flat rounded monogram tile in the app's catalogue colour (HiDPI-sharp)."""
    code, c1, _c2 = APP_VISUALS.get(app_id.lower(), (app_id[:2].title(), "#3b82f6", BRAND_ACCENT))
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(dpr)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    rect = QRectF(0, 0, size, size)
    radius = size * 0.22
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(c1))
    p.drawRoundedRect(rect, radius, radius)

    font = QFont("Inter")
    font.setPixelSize(max(10, int(size * 0.38)))
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    p.setPen(QColor("#ffffff"))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, code)
    p.end()
    return pm


# Sidebar / toolbar glyphs: bundled Lucide icons (ISC) from plumbnote-common.
NAV_ICONS: Dict[str, str] = {
    "apps": "layout-grid",
    "processes": "square-terminal",
    "providers": "key-round",
    "updates": "arrow-down-to-line",
    "settings": "settings",
    "diagnostics": "stethoscope",
    "theme_dark": "moon",
    "theme_light": "sun",
    "theme_system": "monitor",
}


def make_nav_icon(kind: str, color: str, size: int = 16) -> QIcon:
    """A Lucide icon for a sidebar key (or any bundled Lucide name) in ``color``."""
    return lucide_icon(NAV_ICONS.get(kind, kind), color, size)
