"""Ready-made site groups: the groups a user drags onto a line of the map.

The matchers themselves live in sitepresets_data.py, built from the community
domain lists and our own extra AI sites; this module is the small record the
rest of the app reads them through, so nothing outside this package ever
names a list file. Plain dataclasses, no Qt: the UI task comes later.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import sitepresets_data

# The order the groups are offered in, AI first: it is the group the task
# names first, and the UI's job later.
_ORDER = ("ai", "youtube", "instagram", "telegram", "github")


@dataclass(frozen=True)
class Preset:
    """One ready-made group: its key, its name, and what it covers."""

    key: str
    name: str
    domains: tuple[str, ...]
    ips: tuple[str, ...]


PRESETS: tuple[Preset, ...] = tuple(
    Preset(key=key, name=name,
           domains=sitepresets_data.DOMAINS[key],
           ips=sitepresets_data.IPS.get(key, ()))
    for key, name in zip(
        _ORDER,
        ("AI sites", "YouTube", "Instagram", "Telegram", "GitHub"),
        strict=True,
    )
)


def get(key: str) -> Preset | None:
    """The group of one key, or None for a key nothing knows."""
    for preset in PRESETS:
        if preset.key == key:
            return preset
    return None
