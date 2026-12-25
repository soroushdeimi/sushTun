"""One check that names the reason nothing works, and one button to fix it.

The rules are walked in order and the first that applies wins. A None field
was not measured: never a failure, never a success. Qt-free and English; the
dialog translates its own sentences.
"""
from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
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
    """What is wrong (a code) and what to do about it (an action, or "none")."""

    code: str
    action: str


CLOCK_TOLERANCE_S = 90.0  # a TLS certificate is not wrong by less than this


def _is_true(value: object) -> bool:
    return value is True


def _is_false(value: object) -> bool:
    return value is False


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _clock_is_right(value: object) -> bool:
    return _is_number(value) and abs(value) <= CLOCK_TOLERANCE_S


def _clock_is_wrong(value: object) -> bool:
    return _is_number(value) and abs(value) > CLOCK_TOLERANCE_S


# A rule reads fields left to right and stops early, so it only waits for what
# can still change its answer.
def _no_route(facts: Facts) -> bool:
    return facts.default_route is False


def _guard_holds(facts: Facts) -> bool:
    return facts.guard_holding is True


def _not_connected(facts: Facts) -> bool:
    return facts.connected is False


def _core_dead(facts: Facts) -> bool:
    return facts.xray_alive is False


def _subscription_ended(facts: Facts) -> bool:
    return facts.sub_expired is True or facts.sub_quota_used_up is True


def _clock_wrong(facts: Facts) -> bool:
    # a site adds a fourth round of probes, so there a good tunnel is read first
    if facts.site and facts.tunnel_ok is True:
        return False
    return _clock_is_wrong(facts.clock_skew_s) and facts.tunnel_ok is not True


def _server_down(facts: Facts) -> bool:
    return facts.server_reachable is False and facts.direct_internet is True


def _no_internet(facts: Facts) -> bool:
    return facts.server_reachable is False and facts.direct_internet is False


def _server_or_internet(facts: Facts) -> bool:
    return facts.server_reachable is False and facts.direct_internet is None


def _tunnel_dead(facts: Facts) -> bool:
    return facts.server_reachable is True and facts.tunnel_ok is False


def _dns_bad(facts: Facts) -> bool:
    return facts.dns_ok is False


def _site_blocked(facts: Facts) -> bool:
    return facts.site_owner == "block"


def _site_goes_direct_and_closed(facts: Facts) -> bool:
    return facts.site_owner == "direct" and facts.site_ok is False


def _site_refuses(facts: Facts) -> bool:
    """The site says no through a server while tunnel, DNS and server are fine."""
    return facts.site_owner not in (None, "direct", "block") \
        and facts.site_ok is False and facts.tunnel_ok is True \
        and facts.dns_ok is not False and facts.server_reachable is not False


def _site_is_fine(facts: Facts) -> bool:
    return facts.site_ok is True


def _everything_ok(facts: Facts) -> bool:
    return facts.tunnel_ok is True and facts.dns_ok is not False


_RULES: tuple[tuple[Callable[[Facts], bool], Finding], ...] = (
    (_no_route, Finding("NO_NETWORK", "none")),
    (_guard_holds, Finding("GUARD_HOLDS", "reconnect")),
    (_not_connected, Finding("NOT_CONNECTED", "connect")),
    (_core_dead, Finding("CORE_DEAD", "reconnect")),
    (_subscription_ended, Finding("SUB_ENDED", "open_subscription")),
    (_clock_wrong, Finding("CLOCK_WRONG", "none")),
    (_server_down, Finding("SERVER_DOWN", "switch_server")),
    (_no_internet, Finding("NO_INTERNET", "none")),
    (_server_or_internet, Finding("SERVER_OR_INTERNET", "switch_server")),
    (_tunnel_dead, Finding("TUNNEL_DEAD", "switch_server")),
    (_site_blocked, Finding("SITE_BLOCKED", "open_routes")),
    (_dns_bad, Finding("DNS_BAD", "reconnect")),
    (_site_goes_direct_and_closed, Finding("SITE_DIRECT", "send_through_tunnel")),
    (_site_refuses, Finding("SITE_REFUSES", "try_other_server")),
    (_site_is_fine, Finding("SITE_OK", "none")),
    (_everything_ok, Finding("ALL_OK", "speed_test")),
)

# (field, label, good answer); the order is the order the probes are queued.
STEPS: tuple[tuple[str, str, Callable[[object], bool]], ...] = (
    ("default_route", "Your network", _is_true),
    ("connected", "sushTun", _is_true),
    ("guard_holding", "The kill switch", _is_false),
    ("xray_alive", "The tunnel process", _is_true),
    ("sub_expired", "Your subscription", _is_false),
    ("clock_skew_s", "Your clock", _clock_is_right),
    ("server_reachable", "Your server", _is_true),
    ("direct_internet", "Your internet", _is_true),
    ("tunnel_ok", "The tunnel", _is_true),
    ("dns_ok", "Your DNS", _is_true),
)

# Everything a run can ask; site_owner is a word, so it has no good answer.
_SITE_FIELDS = ("site_owner", "site_ok")
_ASKED = (
    *STEPS[:5],
    ("sub_quota_used_up", "Your data", _is_false),
    *STEPS[5:],
    ("site_owner", "Where that site goes", None),
    ("site_ok", "That site", _is_true),
)
STEP_LABELS = tuple(label for _name, label, _good in _ASKED)

# {field: asked only if one of these answered True, else it is None}
_NEEDS: dict[str, tuple[str, ...]] = {
    "xray_alive": ("connected",),
    "server_reachable": ("connected",),
    "tunnel_ok": ("connected",),
    "dns_ok": ("connected",),
    "site_ok": ("connected",),
    "clock_skew_s": ("direct_internet", "tunnel_ok"),
}

MAX_WORKERS = 4
RUN_BUDGET_S = 12.0
PROBE_TIMEOUT_S = 6.0
_TICK_S = 0.05          # how often a waiting run looks at cancel
_CANCEL_GRACE_S = 0.05  # probes about to answer still count
_STARTED = object()
_CANNOT_TELL = Finding("CANNOT_TELL", "retry")


class _Pending(Exception):
    """A rule read a field whose probe has not answered yet."""


class _View:
    """Facts that refuse to be read where an answer is still on its way."""

    def __init__(self, facts: Facts, waiting: set[str]) -> None:
        self._facts = facts
        self._waiting = waiting

    def __getattr__(self, name: str):
        if name in self._waiting:
            raise _Pending
        return getattr(self._facts, name)


def certain(view) -> Finding | None:
    """The finding no later answer can change, or None. One walk: O(rules)."""
    try:
        for applies, finding in _RULES:
            if applies(view):
                return finding
    except _Pending:
        return None
    return _CANNOT_TELL


def diagnose(facts: Facts) -> Finding:
    """The first rule that applies to these facts. O(rules)."""
    return certain(facts)


FAILURES = frozenset({
    "NO_NETWORK", "GUARD_HOLDS", "NOT_CONNECTED", "CORE_DEAD", "SUB_ENDED",
    "CLOCK_WRONG", "SERVER_DOWN", "NO_INTERNET", "SERVER_OR_INTERNET",
    "TUNNEL_DEAD", "SITE_BLOCKED", "SITE_DIRECT", "SITE_REFUSES", "DNS_BAD",
})


def _mark(value: object, good: Callable[[object], bool] | None) -> str:
    """ "ok", "bad", "unknown" (not measured), or "" for a step with no mark."""
    if good is None:
        return ""
    measured = _is_number(value) if good is _clock_is_right else isinstance(value, bool)
    if not measured:
        return "unknown"
    return "ok" if good(value) else "bad"


def site_host(text: str) -> str:
    """The host of a pasted site as the routing rules see it, or ""."""
    from .siteroutes import normalise_domains

    found = normalise_domains([text])
    return found[0].removeprefix("domain:") if found else ""


def _work(probes: dict, jobs: queue.SimpleQueue, events: queue.SimpleQueue,
          dropped: Callable[[], bool]) -> None:
    while (name := jobs.get()) is not None and not dropped():
        events.put((name, _STARTED))
        try:
            value = probes[name]()
        except Exception:
            value = None  # a probe that raises answers nothing
        events.put((name, value))


def run(probes: dict, site: str | None, on_step=None,
        cancel=None) -> tuple[Facts, Finding]:
    """Ask the probes until one finding is certain: (Facts, Finding).

    At most MAX_WORKERS daemon threads drain one queue, and the rules are
    walked again after each answer: O(probes * rules). *on_step*(label, mark)
    is only ever called on the calling thread, before run() returns.
    """
    facts = Facts(site=site or None)

    def cancelled() -> bool:
        return cancel is not None and cancel.is_set()

    if cancelled():
        return facts, diagnose(facts)

    names = [name for name, _label, _good in _ASKED
             if probes.get(name) is not None and (site or name not in _SITE_FIELDS)]
    labels = {name: (label, good) for name, label, good in _ASKED}
    waiting = set(names)
    blocked = [name for name in names if name in _NEEDS]
    started: set[str] = set()
    answered: dict[str, object] = {}
    jobs: queue.SimpleQueue = queue.SimpleQueue()
    events: queue.SimpleQueue = queue.SimpleQueue()
    stop = threading.Event()

    def release() -> None:
        """Queue what its prerequisite allows; the rest is answered None."""
        moved = True
        while moved:
            moved = False
            for name in list(blocked):
                if any(answered.get(need) is True for need in _NEEDS[name]):
                    jobs.put(name)
                elif waiting.isdisjoint(_NEEDS[name]):
                    waiting.discard(name)
                else:
                    continue
                blocked.remove(name)
                moved = True

    def take(timeout: float) -> None:
        nonlocal facts
        try:
            name, value = events.get(timeout=max(0.0, timeout))
        except queue.Empty:
            return
        label, good = labels[name]
        if value is _STARTED:
            started.add(name)
            mark = "running"
        else:
            started.discard(name)
            waiting.discard(name)
            answered[name] = value
            facts = replace(facts, **{name: value})
            mark = _mark(value, good)
            release()
        if on_step is not None:
            on_step(label, mark)

    for name in names:
        if name not in _NEEDS:
            jobs.put(name)
    release()
    threads = min(MAX_WORKERS, len(names))
    deadline = _now() + RUN_BUDGET_S
    try:
        for index in range(threads):
            threading.Thread(
                target=_work, name=f"doctor-{index}", daemon=True,
                args=(probes, jobs, events, lambda: stop.is_set() or cancelled()),
            ).start()
        while certain(_View(facts, waiting)) is None and _now() < deadline:
            if cancelled():
                stop.set()
                grace = _now() + _CANCEL_GRACE_S
                while started and _now() < grace:
                    take(grace - _now())
                break
            take(min(_TICK_S, deadline - _now()))
    finally:
        stop.set()  # whatever is still queued is dropped
        for _ in range(threads):
            jobs.put(None)
    return facts, diagnose(facts)


def _now() -> float:
    return time.monotonic()


# -- the real probes ----------------------------------------------------------

_UDP_PROTOCOLS = ("hysteria", "hysteria2", "wireguard")
_UDP_NETWORKS = ("hysteria", "kcp", "quic")


@dataclass
class Context:
    """What the probes read; the main window fills it. A None leaves its probes out."""

    is_connected: Callable[[], bool] | None = None       # Connection.is_connected
    guard_held: Callable[[], bool] | None = None         # Connection.guard_held
    killswitch_active: Callable[[], bool] | None = None  # Connection.killswitch_active
    xray_running: Callable[[], bool] | None = None       # xray.is_running / is_xray_running
    alias: Callable[[], str | None] | None = None        # State.alias
    profile: object | None = None                        # the Profile in use or selected
    subscriptions: Callable[[], list] | None = None      # SubscriptionStore.list
    get_profile: Callable[[str], object] | None = None   # ProfileStore.get
    site_routes: list | None = None                      # settings["site_routes"]
    routing: dict | None = None                          # settings["routing"]
    site: str = ""                                       # site_host() of what was typed


def check(context: Context, site: str, on_step=None, cancel=None) -> tuple[Facts, Finding]:
    """run() with the real probes for *context* and the typed *site*."""
    host = site_host(site)
    probes = default_probes(replace(context, site=host))
    return run(probes, host or None, on_step, cancel)


def default_probes(context: Context) -> dict[str, Callable[[], object]]:
    """{Facts field: probe}, each giving up after PROBE_TIMEOUT_S."""
    probes: dict[str, Callable[[], object]] = {
        "default_route": _has_default_route,
        "direct_internet": lambda: _direct_internet(context.alias),
        "tunnel_ok": _tunnel_carries,
        "dns_ok": _names_resolve,
        "clock_skew_s": _clock_skew,
    }
    if context.is_connected:
        probes["connected"] = context.is_connected
        probes["guard_holding"] = lambda: _guard(context)
    if context.xray_running:
        probes["xray_alive"] = context.xray_running
    if _has_tcp_port(context.profile):
        probes["server_reachable"] = lambda: _tcp_answers(context.profile)
    if context.subscriptions and context.profile:
        probes["sub_expired"] = lambda: _sub_expired(_usage(context))
        probes["sub_quota_used_up"] = lambda: _quota_used_up(_usage(context))
    if context.site:
        probes["site_owner"] = lambda: _owner_of_site(context)
        url = f"https://{context.site}/"
        probes["site_ok"] = lambda: _site_opens(url)
    return {name: _bounded(probe) for name, probe in probes.items()}


def _bounded(probe: Callable[[], object]) -> Callable[[], object]:
    return lambda: _within(PROBE_TIMEOUT_S, probe)


def _within(seconds: float, call: Callable[[], object], late: object = None) -> object:
    """call()'s answer, None if it raises, *late* if it takes too long."""
    box: list = []

    def work() -> None:
        try:
            box.append(call())
        except Exception:
            box.append(None)

    thread = threading.Thread(target=work, name="doctor-probe", daemon=True)
    thread.start()
    thread.join(seconds)
    return box[0] if box else late


def _has_default_route() -> bool | None:
    from . import netview

    snap = netview.snapshot()
    if netview.default_route(snap.routes, snap.ifaces) is not None:
        return True
    return None if snap.errors else False


def _guard(context: Context) -> bool:
    """The protection is up and there is no tunnel behind it."""
    from . import firewall

    if context.is_connected():
        return False
    return any(flag() for flag in (context.guard_held, context.killswitch_active) if flag) \
        or firewall.is_active()


def _has_tcp_port(profile) -> bool:
    from . import serverless

    if profile is None or not profile.address or serverless.is_only(profile):
        return False
    if profile.protocol == "masque" and profile.masque_http_version == "h3":
        return False
    return profile.protocol not in _UDP_PROTOCOLS and profile.network not in _UDP_NETWORKS


def _tcp_answers(profile) -> bool:
    from . import metrics

    result = metrics.tcp_connect_delay(profile.address, profile.port, attempts=1, timeout=3.0)
    return result["min"] is not None


def _direct_internet(alias: Callable[[], str | None] | None) -> bool | None:
    """The internet past the tunnel, through a core bound to the real interface."""
    from . import leakcheck, network

    name = alias() if alias else None
    if not name:
        interface = network.detect_interface()
        name = interface.alias if interface else None
    if not name:
        return None
    return leakcheck._run_real_ip_probe(name, timeout=2.5) is not None


def _tunnel_carries() -> bool:
    from . import health

    return health.probe(timeout=3.0)


def _names_resolve() -> bool:
    """The system resolver answers; one that hangs counts as broken."""
    import socket
    from urllib.parse import urlsplit

    from . import health

    def resolve() -> bool:
        try:
            return bool(socket.getaddrinfo(urlsplit(health.PROBE_URLS[0]).hostname, 443))
        except OSError:
            return False

    return _within(5.0, resolve, late=False)


def _clock_skew() -> float:
    """Local time minus the server's Date header, over plain HTTP so a wrong
    clock cannot break the very request that measures it."""
    from email.utils import parsedate_to_datetime

    from . import geo_exit, health

    url = health.PROBE_URLS[0].replace("https://", "http://", 1)
    with geo_exit.build_opener(None).open(url, timeout=5.0) as resp:
        return time.time() - parsedate_to_datetime(resp.headers["Date"]).timestamp()


def _site_opens(url: str) -> bool:
    """Any HTTP answer below 500; a redirect counts and is not followed."""
    import http.client
    import urllib.error
    import urllib.request

    from . import tls

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect,
        urllib.request.HTTPSHandler(context=tls.https_context()))
    try:
        with opener.open(url, timeout=5.0):
            return True
    except urllib.error.HTTPError as exc:
        return exc.code < 500
    except (OSError, ValueError, http.client.HTTPException):
        return False


def _usage(context: Context):
    """The quota and expiry of the server's subscription, or None."""
    uid = context.profile.uid
    return next((sub.usage for sub in context.subscriptions() if uid in sub.profile_uids),
                None)


def _sub_expired(usage) -> bool | None:
    return usage.days_left <= 0 if usage and usage.expire > 0 else None


def _quota_used_up(usage) -> bool | None:
    return usage.remaining == 0 if usage and usage.total > 0 else None


def _matches(matcher: str, host: str) -> bool:
    """One Xray domain matcher; geosite: and ext: lists cannot be read here."""
    import re

    kind, _, value = matcher.partition(":")
    if kind == "domain":
        return host == value or host.endswith("." + value)
    if kind == "full":
        return host == value
    if kind == "keyword":
        return value in host
    if kind == "regexp":
        try:
            return re.search(value, host) is not None
        except re.error:
            return False
    return False


def _owner_of_site(context: Context) -> str:
    """Where the saved rules send the site: the site routes, then routing."""
    from . import routing, sitepresets, siteroutes

    host, items = context.site, context.site_routes or []
    found = siteroutes.owner(items, site=host)
    if found is None:
        for item in items:
            if not isinstance(item, dict) or item.get("enabled", True) is False:
                continue
            matchers = siteroutes.normalise_domains(item.get("domains"))
            for key in item.get("presets") or []:
                preset = sitepresets.get(key)
                matchers += preset.domains if preset else ()
            if any(_matches(matcher, host) for matcher in matchers):
                found = (item.get("target", "server"), item.get("profile_uid") or "")
                break
    if found is not None:
        target, uid = found
        if target == "server" and context.get_profile and not context.get_profile(uid):
            return "block"  # a deleted server's sites go nowhere
        return target
    for rule in routing.build_rules(context.routing or {}):
        if rule.get("port") or rule.get("protocol") or rule.get("network") == "udp":
            continue
        if any(_matches(matcher, host) for matcher in rule.get("domain", ())):
            return "main" if rule["outboundTag"] == "proxy" else rule["outboundTag"]
    return "main"
