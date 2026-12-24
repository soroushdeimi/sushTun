"""Stroke-style SVG icons for the sidebar UI, rendered via QtSvg and tinted
to the palette.  Path data is copied from the mockup at 16×16, stroke-width
1.6, round caps/joins -- the same look as the mockup's inline <svg> glyphs.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .theme import TEXT

# Each entry is the <svg> body (paths/shapes only, no wrapper) at a 16×16
# viewBox, taken from the mockup verbatim.
_PATHS: dict[str, str] = {
    "servers": (
        '<rect x="2.5" y="3" width="11" height="4" rx="1"/>'
        '<rect x="2.5" y="9" width="11" height="4" rx="1"/>'
        '<path d="M5 5h.01M5 11h.01"/>'
    ),
    "subscriptions": '<path d="M3 4h10M3 8h10M3 12h6"/>',
    "routing": (
        '<circle cx="8" cy="8" r="5.5"/>'
        '<path d="M2.5 8h11M8 2.5c1.8 1.6 2.6 3.4 2.6 5.5S9.8 11.9 8 13.5'
        'M8 2.5C6.2 4.1 5.4 5.9 5.4 8s.8 3.9 2.6 5.5"/>'
    ),
    "dns": (
        '<path d="M8 2v12M4 5h7.5l1.5 1.5L11.5 8H4zM12 9H4.5L3 10.5 4.5 12H12z"/>'
    ),
    "activity": '<path d="M2 8.5h2.5l1.5-4 2.5 7 1.5-3H14"/>',
    "network": (
        '<circle cx="8" cy="3.5" r="1.8"/>'
        '<circle cx="3.5" cy="12.5" r="1.8"/>'
        '<circle cx="12.5" cy="12.5" r="1.8"/>'
        '<path d="M8 5.3v3.2M8 8.5 4.6 11M8 8.5 11.4 11"/>'
    ),
    "hotspot": (
        '<path d="M2.5 6.5a8 8 0 0 1 11 0M4.5 8.8a5 5 0 0 1 7 0'
        'M6.6 11a2 2 0 0 1 2.8 0"/>'
    ),
    "settings": (
        '<circle cx="8" cy="8" r="2.2"/>'
        '<path d="M8 1.8v1.6M8 12.6v1.6M1.8 8h1.6M12.6 8h1.6'
        'M3.6 3.6l1.1 1.1M11.3 11.3l1.1 1.1M3.6 12.4l1.1-1.1M11.3 4.7l1.1-1.1"/>'
    ),
    "shield-check": (
        '<path d="M8 1.8 13 3.6v4c0 3.1-2.1 5.4-5 6.6C5.1 13 3 10.7 3 7.6v-4z"/>'
        '<path d="m5.8 8 1.6 1.6L10.4 6.4"/>'
    ),
    "bolt": '<path d="M9 2 4 9h4l-1 5 5-7H8z"/>',
    "leaf": '<path d="M3 13c0-6 4-9 10-10-.5 6-3.5 10-10 10zM3 13l5-5"/>',
    "anti-filter": '<path d="M6 3 3 8l3 5M10 3l3 5-3 5"/>',
    "search": (
        '<circle cx="7" cy="7" r="4.2"/>'
        '<path d="m10.2 10.2 3 3"/>'
    ),
    "chevron-down": '<path d="M5 6.5 8 9.5l3-3"/>',
    "chevron-right": '<path d="m6 4 4 4-4 4"/>',
    "ellipsis": (
        '<circle cx="3" cy="8" r="1.2"/><circle cx="8" cy="8" r="1.2"/>'
        '<circle cx="13" cy="8" r="1.2"/>'
    ),
    "close": '<path d="M4 4l8 8M12 4l-8 8"/>',
    "refresh": (
        '<path d="M13 8A5 5 0 1 1 11.5 4.3M13 2v3.5h-3.5"/>'
    ),
    "pencil": '<path d="M11 2.5 13.5 5 5.5 13H3v-2.5z"/>',
    "arrow-up": '<path d="M4 10l4-4 4 4"/>',
    "arrow-down": '<path d="M4 6l4 4 4-4"/>',
    "plus": '<path d="M8 3v10M3 8h10"/>',
    "check": '<path d="M3.5 8.5 6.5 11.5 12.5 5.5"/>',
    "archive": '<path d="M2.5 3.5h11v3h-11zM3.5 6.5v6h9v-6M6.5 9h3"/>',
    "language": '<path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z"/>',
    "chains": (
        '<rect x="1.5" y="5.5" width="8" height="5" rx="2.5"/>'
        '<rect x="6.5" y="5.5" width="8" height="5" rx="2.5"/>'
    ),
    "routes": (
        '<circle cx="3.5" cy="12" r="1.6"/><circle cx="12.5" cy="4" r="1.6"/>'
        '<path d="M3.5 10.4V9a3 3 0 0 1 3-3H9L11 4.6M6 6q2.4 0 3.5 2.5L11 11"/>'
        '<circle cx="12.5" cy="12" r="1.6"/>'
    ),
    # -- the site tickets (the design's own marks at 16x16) ------------------
    # Filled marks, drawn with fill/stroke of their own: the stroke-width 1.6
    # of the line icons above would hollow them out.
    "youtube": (
        '<rect x="0" y="2.5" width="16" height="11" rx="3" fill="#ff453a"/>'
        '<path d="M6 5v6l5-3Z" fill="#fff"/>'
    ),
    "instagram": (
        '<rect x="1.5" y="1.5" width="13" height="13" rx="4" stroke="#ff375f"/>'
        '<circle cx="8" cy="8" r="3" stroke="#ff375f"/>'
        '<path d="M12 4h.1" stroke="#ff375f"/>'
    ),
    "telegram": (
        '<path d="M1 7 15 1 12 15 6 10l6-6-8 5Z" stroke="#64d2ff" '
        'fill="#64d2ff"/>'
    ),
    "github": (
        '<path d="M5 4 1 8l4 4m6-8 4 4-4 4M9 2 7 14" stroke="#f5f5f7"/>'
    ),
    "grip": '<path d="M6 3h.1M10 3h.1M6 8h.1M10 8h.1M6 13h.1M10 13h.1" '
            'stroke-width="2.2"/>',
    "undo": '<path d="M6 3 2 7l4 4M2 7h7a5 5 0 0 1 5 5v1"/>',
    "clock": '<circle cx="8" cy="8" r="6"/><path d="M8 4v4l3 2"/>',
}

# Backward-compat aliases so existing callers (e.g. connection_header.py)
# keep working after the rename.
_ALIASES: dict[str, str] = {
    "connected": "shield-check",
    "edit": "pencil",
    "up": "arrow-up",
    "down": "arrow-down",
    "low-usage": "leaf",
    "test": "bolt",
}

_SCALES = (1, 1.25, 1.5, 1.75, 2, 2.5, 3)

_cache: dict[tuple[str, str, int], QIcon] = {}


def _svg(name: str, color: str) -> str:
    body = _PATHS[name]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" '
        f'fill="none" stroke="{color}" stroke-width="1.6" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


def icon(name: str, color: str | None = None, size: int = 16) -> QIcon:
    """A tinted QIcon for *name* (see ``_PATHS``), cached by (name, color, size).
    Raises ``KeyError`` for unknown icon names."""
    resolved = _ALIASES.get(name, name)
    if resolved not in _PATHS:
        raise KeyError(f"unknown icon {name!r}")
    if color is None:
        color = TEXT
    key = (resolved, color, size)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    renderer = QSvgRenderer(_svg(resolved, color).encode("utf-8"))
    result = QIcon()
    # One pixmap per common display scale, so a scaled screen gets an exact
    # render instead of a stretched 1x one.
    for scale in _SCALES:
        edge = round(size * scale)
        pixmap = QPixmap(QSize(edge, edge))
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        result.addPixmap(pixmap)
    _cache[key] = result
    return result
