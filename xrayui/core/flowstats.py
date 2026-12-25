"""How fast each line of the Routes map is, from Xray's own counters."""
from __future__ import annotations


def parse(data) -> dict[str, tuple[int, int]]:
    """outbound tag -> (up, down) bytes, from a `statsquery` answer."""
    out: dict[str, list[int]] = {}
    for stat in (data.get("stat") if isinstance(data, dict) else None) or []:
        parts = str(stat.get("name", "")).split(">>>")
        if len(parts) != 4 or parts[0] != "outbound" or parts[2] != "traffic":
            continue
        try:
            value = int(stat.get("value", 0) or 0)
        except (TypeError, ValueError):
            continue
        pair = out.setdefault(parts[1], [0, 0])
        if parts[3] == "uplink":
            pair[0] += value
        elif parts[3] == "downlink":
            pair[1] += value
    return {tag: (up, down) for tag, (up, down) in out.items()}


class Rates:
    """Mbit/s per outbound tag, between two readings."""

    def __init__(self) -> None:
        self._last: dict[str, int] = {}
        self._at: float | None = None

    def update(self, outbounds: dict[str, tuple[int, int]], now: float) -> dict[str, float]:
        totals = {tag: up + down for tag, (up, down) in outbounds.items()}
        last, at = self._last, self._at
        self._last, self._at = totals, now
        if at is None or now <= at:
            return {}
        # A counter that went back belongs to a new Xray: no speed yet.
        return {tag: max(0, total - last[tag]) * 8 / (now - at) / 1e6
                for tag, total in totals.items() if tag in last}

    def reset(self) -> None:
        self._last, self._at = {}, None
