"""The contract between the Routes page and the map widget.

Qt-free dataclasses only: `routes_state.build()` fills a `MapState`, the
window hands it to `RouteMap.set_state()`. Nothing here knows about pixels,
signals or the connection -- that is `route_map.py`'s job and `main_window`'s.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteLine:
    key: str            # stable: "main", "direct", "block", "vpn:<iface>", "lane:<uid>", "proxy:<port>"
    role: str           # "main" | "lane" | "direct" | "block" | "external" | "proxy"
    name: str           # shown at the end, already translated
    caption: str        # shown on the line
    detail: str = ""    # small text under the name
    color: str = ""     # "accent" | "purple" | "warn" | "pink" | "indigo" | "teal" | "muted"
    country: str = ""   # ISO code for the flag, or ""
    state: str = "up"   # "up" | "off" | "connecting" | "retrying" | "failed" | "blocked"
    full: str = ""      # full text for tooltip and accessible name
    note: str = ""      # why the line is not up, in one sentence, already translated


@dataclass(frozen=True)
class MapState:
    phase: str          # "first_run" | "off" | "connecting" | "connected" | "broken"
    lines: tuple[RouteLine, ...]   # already in drawing order, exactly one role "main" unless first_run
    hotspot_on: bool = False
    hotspot_detail: str = ""       # "3 devices"
