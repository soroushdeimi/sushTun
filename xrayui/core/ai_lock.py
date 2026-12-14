"""AI lock interface (core/ai_lock.py) — stubs only; implementation is later."""
from __future__ import annotations

from . import settings


class AiLockError(Exception):
    pass


def supported() -> bool:
    raise NotImplementedError


def is_enabled() -> bool:
    return bool((settings.load().get("firewall") or {}).get("ai_lock"))


def is_active() -> bool:
    raise NotImplementedError


def enable() -> None:
    raise NotImplementedError


def disable() -> list[str]:
    raise NotImplementedError


def apply_saved() -> None:
    raise NotImplementedError


def tunnel_up(tun_alias: str, server_ips) -> None:
    raise NotImplementedError


def tunnel_down() -> None:
    raise NotImplementedError


def refresh() -> int:
    raise NotImplementedError