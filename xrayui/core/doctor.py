"""One check that names the reason nothing works, and one button to fix it.

The order of the checks is the order of the answers: a machine with no
default route has no tunnel to blame either, so the first true finding wins
and the rest are never asked. Every field of Facts is None when nothing was
measured, and a None is never read as a failure or as a success -- an
unmeasured field answers CANNOT_TELL, and the doctor only claims what a
probe actually answered.

Qt-free and English; the dialog translates its own sentences.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Facts:
    """What the probes answered. None = not checked or could not be checked."""

    default_route: bool | None = None
    connected: bool | None = None
    guard_holding: bool | None = None     # the kill switch blocks with no tunnel
    xray_alive: bool | None = None
    server_reachable: bool | None = None  # plain TCP to the server; None for UDP
    direct_internet: bool | None = None
    tunnel_ok: bool | None = None
    dns_ok: bool | None = None
    clock_skew_s: float | None = None
    sub_expired: bool | None = None
    sub_quota_used_up: bool | None = None
    site: str | None = None
    site_owner: str | None = None         # "direct" | "block" | "server" | "main"
    site_ok: bool | None = None


@dataclass(frozen=True)
class Finding:
    """One verdict: what is wrong (a code) and what to do about it (an
    action, or "none" when the sentence is the whole answer)."""

    code: str
    action: str


CLOCK_TOLERANCE_S = 90.0  # a TLS certificate is not wrong by less than this


def diagnose(facts: Facts) -> Finding:
    """The first finding that applies, in the order the checks are listed.

    Pure, and reads no probe twice: a None is neither a failure nor a
    success, so only a measured False starts a finding and a measured True
    can close one.
    """
    if facts.default_route is False:
        return Finding("NO_NETWORK", "none")
    if facts.guard_holding is True:
        return Finding("GUARD_HOLDS", "reconnect")
    if facts.connected is False:
        return Finding("NOT_CONNECTED", "connect")
    if facts.xray_alive is False:
        return Finding("CORE_DEAD", "reconnect")
    if facts.sub_expired is True or facts.sub_quota_used_up is True:
        return Finding("SUB_ENDED", "open_subscription")
    if (facts.clock_skew_s is not None and abs(facts.clock_skew_s) > CLOCK_TOLERANCE_S
            and facts.tunnel_ok is not True):
        return Finding("CLOCK_WRONG", "none")
    if facts.server_reachable is False:
        if facts.direct_internet is True:
            return Finding("SERVER_DOWN", "switch_server")
        if facts.direct_internet is False:
            return Finding("NO_INTERNET", "none")
        return Finding("SERVER_OR_INTERNET", "switch_server")
    if facts.server_reachable is True and facts.tunnel_ok is False:
        return Finding("TUNNEL_DEAD", "switch_server")
    if facts.site is not None and facts.site_owner is not None:
        owner, ok = facts.site_owner, facts.site_ok
        if owner == "block":
            return Finding("SITE_BLOCKED", "open_routes")
        if facts.dns_ok is False:
            return Finding("DNS_BAD", "reconnect")
        if owner == "direct":
            if ok is False:
                return Finding("SITE_DIRECT", "send_through_tunnel")
        else:  # a server's own route, or the main tunnel's
            if ok is False:
                if facts.tunnel_ok is True and facts.dns_ok is not False \
                        and facts.server_reachable is not False:
                    return Finding("SITE_REFUSES", "try_other_server")
                # Anything still unmeasured above is not proof of a refusal.
    if facts.dns_ok is False:
        return Finding("DNS_BAD", "reconnect")
    if facts.site is not None:
        return Finding("SITE_OK", "none") if facts.site_ok is True \
            else Finding("CANNOT_TELL", "retry")
    if facts.tunnel_ok is True and facts.dns_ok is not False:
        return Finding("ALL_OK", "speed_test")
    return Finding("CANNOT_TELL", "retry")


# The codes that say something is wrong. CANNOT_TELL is not one: it is the
# answer when a check did not run, not a fault found.
FAILURES = frozenset({
    "NO_NETWORK", "GUARD_HOLDS", "NOT_CONNECTED", "CORE_DEAD", "SUB_ENDED",
    "CLOCK_WRONG", "SERVER_DOWN", "NO_INTERNET", "SERVER_OR_INTERNET",
    "TUNNEL_DEAD", "SITE_BLOCKED", "SITE_DIRECT", "SITE_REFUSES", "DNS_BAD",
})
