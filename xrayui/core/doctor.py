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

from dataclasses import dataclass, replace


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

# Every probe in the order it runs: (Facts field, the plain English label the
# dialog shows). The order is the order of diagnose() -- the cheap answers
# first, so a finding is certain before the slow probes run.
STEPS: tuple[tuple[str, str], ...] = (
    ("default_route", "Your network"),
    ("connected", "sushTun"),
    ("guard_holding", "The kill switch"),
    ("xray_alive", "The tunnel process"),
    ("sub_expired", "Your subscription"),
    ("clock_skew_s", "Your clock"),
    ("server_reachable", "Your server"),
    ("direct_internet", "Your internet"),
    ("tunnel_ok", "The tunnel"),
    ("dns_ok", "Your DNS"),
)

# The codes that stop the run: a finding already certain, or the check closed
# on its own. NOT_CONNECTED stops too -- nothing behind it can be measured
# while there is no tunnel. SITE_OK and ALL_OK are the closed cases; a
# CANNOT_TELL in the middle only means "ask again later", never "stop".
_SETTLED = frozenset({"SITE_OK", "ALL_OK", "NOT_CONNECTED"})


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


def _mark(value: object) -> str:
    """One probe answer as the step list reads it: a False is bad, a True an
    ok, anything else (including None) unknown."""
    if value is False:
        return "bad"
    if value is True:
        return "ok"
    return "unknown"


def site_host(text: str) -> str:
    """The host of a pasted site, or "" when there is none.

    A pasted URL keeps its host: the user, the port, the path and the query
    are all dropped, exactly as siteroutes._normalise does -- so what the
    doctor probes is what the routing rules match.
    """
    from .siteroutes import normalise_domains

    found = normalise_domains([text])
    if not found:
        return ""
    return found[0].removeprefix("domain:")


def run(probes: dict, site: str | None, on_step=None,
        cancel=None) -> tuple[Facts, Finding]:
    """Measure in order and diagnose: (Facts, Finding).

    *probes* maps a STEPS field name to a zero-argument callable. Each one is
    called, its answer stored, and the step reported before and after it; a
    probe that raises is None, never a crash. The run stops when *cancel* is
    set or when a finding is already certain -- and when there is a site, the
    site's own probe and owner come after the rest, so their answer is read
    against everything measured.
    """
    facts = Facts(site=site or None)
    for index, (name, label) in enumerate(STEPS):
        if cancel is not None and cancel.is_set():
            break
        probe = probes.get(name)
        if probe is None:
            continue
        if on_step is not None:
            on_step(label, "running")
        try:
            value = probe()
        except Exception:
            value = None
        facts = replace(facts, **{name: value})
        if on_step is not None:
            on_step(label, _mark(value))
        # Stop once the finding is certain: everything left would only
        # measure things this finding already explains. The last step of the
        # list never stops early -- its answer is the last one to have.
        if index == len(STEPS) - 1:
            break
        if diagnose(facts).code in _SETTLED:
            break
    if facts.site is not None:
        facts = _site_answer(probes, facts, on_step, cancel)
    return facts, diagnose(facts)


def _site_answer(probes: dict, facts: Facts, on_step, cancel) -> Facts:
    """The site's own probe and whose site it is: `site_ok` and `site_owner`.

    Both come from the caller's probes under the names "site_ok" and
    "site_owner"; a missing or raising one leaves the field None, so an
    unmeasured site is never called refused or fine.
    """
    for name in ("site_ok", "site_owner"):
        if cancel is not None and cancel.is_set():
            break
        probe = probes.get(name)
        if probe is None:
            continue
        if on_step is not None:
            on_step(_SITE_LABELS[name], "running")
        try:
            value = probe()
        except Exception:
            value = None
        facts = replace(facts, **{name: value})
        if on_step is not None:
            # site_owner is a word, not an answer: only site_ok has a mark.
            on_step(_SITE_LABELS[name], _mark(value) if isinstance(value, bool)
                    else "unknown")
    return facts


_SITE_LABELS = {"site_ok": "That site", "site_owner": "Who owns that site"}
