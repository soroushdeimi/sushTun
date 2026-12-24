"""Which route belongs to which lane. Pure: no route is added, no interface
touched. The caller owns the system; this module only decides.

The rules, all of them from the plan's own inputs:
  - longest prefix wins, so a /24 beats a /16 it sits inside;
  - a prefix two lanes both want is a problem naming both, and the lower
    priority one does not get it;
  - at most one full lane: everything else is split. A full lane always gets
    the IPv4 halves, and the IPv6 halves when it wants any IPv6;
  - a lane's own server address, another lane's server, and the main
    connection's server never go into a lane -- they would loop the tunnel
    back into itself;
  - the LAN is only taken when the lane asks for it (`allow_lan`);
  - a route another VPN owns is left alone and reported;
  - IPv4 and IPv6 are planned separately, and the output has no duplicates.

Every problem is a `Problem`, not only text: code, lane, prefix and the other
lane or device, so the UI can translate each one instead of matching strings.

`server_ips` are the addresses that must stay on the physical uplink. They go
into `Plan.bypass` as host addresses (/32, /128) and win by longest prefix, so
a big lane prefix is never split to cut one out.
"""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field

# The full tunnel, expressed the way core/network.py does it: two /1 routes
# beat the physical /0 by longest-prefix match. `DEFAULT_SPLIT` on Windows is
# the same two halves as (dest, mask) tuples and `_net_posix.add_default_routes`
# writes them as "0.0.0.0/1" and "128.0.0.0/1"; the IPv6 halves are
# `KILLSWITCH_V6_SPLIT`'s "::/1" and "8000::/1". The caller turns a CIDR into
# whatever argv its platform wants.
FULL_V4 = ("0.0.0.0/1", "128.0.0.0/1")
FULL_V6 = ("::/1", "8000::/1")

_MODES = ("split", "full")

# The problem codes. Each one is a distinct thing the user can act on, so the
# UI translates the code and fills in the names from `lane`, `prefix` and
# `other` rather than parsing a sentence.
BAD_MODE = "bad-mode"
BAD_CIDR = "bad-cidr"
TOO_MANY_FULL = "too-many-full"
DEMOTE_FULL = "demote-full"
FOREIGN_DEFAULT = "foreign-default"
FOREIGN_PREFIX = "foreign-prefix"
FOREIGN_INSIDE = "foreign-inside"
SPLIT_WANTS_DEFAULT = "split-wants-default"
SHARED_PREFIX = "shared-prefix"
LAN_NOT_ASKED = "lan-not-asked"
OWN_SERVER = "own-server"
OTHER_SERVER = "other-server"
SERVER_IN_BYPASS = "server-in-bypass"


@dataclass
class Lane:
    uid: str = ""
    kind: str = ""          # "wireguard" | "openvpn"
    name: str = ""
    wants: list[str] = field(default_factory=list)
    mode: str = "split"
    priority: int = 0
    allow_lan: bool = False
    # The lane's own server address. It is never routed into, or the tunnel
    # would carry traffic to itself.
    server_ip: str = ""


@dataclass
class ForeignRoute:
    """A route another VPN already owns, so a problem can name it."""

    prefix: str = ""
    device: str = ""


@dataclass
class Route:
    """One route of the plan: a prefix and the lane that owns it."""

    prefix: str = ""
    lane: str = ""          # the lane uid
    family: int = 4

    def __str__(self) -> str:
        return self.prefix


@dataclass
class Problem:
    """One thing the user should hear about, as data.

    `code` is what the UI translates; `lane` is the uid it is about; `prefix`
    is the route it concerns; `other` names the other lane or the foreign
    device; `text` is the English sentence, kept for a log and for a UI that
    has no translation yet.
    """

    code: str = ""
    lane: str = ""
    prefix: str = ""
    other: str = ""
    text: str = ""


@dataclass
class Plan:
    routes: list[Route] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    bypass: list[str] = field(default_factory=list)

    def for_lane(self, uid: str) -> list[Route]:
        return [r for r in self.routes if r.lane == uid]


def _network(raw: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        return ipaddress.ip_network(raw.strip(), strict=False)
    except ValueError:
        return None


def _host(raw: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """A server address as a host route: /32 or /128, never a whole prefix."""
    try:
        return ipaddress.ip_address(raw.strip().strip("[]"))
    except ValueError:
        return None


def _is_default(net) -> bool:
    """A /0, or one of the /1 and /2 halves a default is split into. Another
    VPN's default is not something a split lane can take from it."""
    return net.prefixlen in (0, 1, 2)


def _lan_covered(net, lan_nets: list) -> bool:
    return any(other.version == net.version and net.subnet_of(other)
               for other in lan_nets)


def plan(lanes: list[Lane], lan_subnets: list[str] | None = None,
         foreign_routes: list[ForeignRoute] | None = None,
         server_ips: list[str] | None = None) -> Plan:
    """Decide which prefix belongs to which lane.

    `lan_subnets` are the LAN ranges a lane must ask for to take.
    `foreign_routes` are the routes another VPN already owns.
    `server_ips` are the addresses that stay on the physical uplink.

    Deterministic: the output is sorted by (family, prefix length, prefix) and
    holds no duplicate.
    """
    out = Plan()
    lan_nets = [n for n in (_network(s) for s in (lan_subnets or [])) if n is not None]
    foreign = [f for f in (foreign_routes or []) if _network(f.prefix) is not None]

    # Every address that must stay out of the tunnels, as a host route. The
    # main connection's server and each lane's own server are the same thing
    # to the plan: a /32 or /128 that beats any lane prefix.
    hosts: dict[str, ipaddress.IPv4Address | ipaddress.IPv6Address] = {}
    for raw in list(server_ips or []):
        addr = _host(raw)
        if addr is not None:
            hosts[str(addr)] = addr
    for lane in lanes:
        addr = _host(lane.server_ip)
        if addr is not None:
            hosts[str(addr)] = addr
    for addr in hosts.values():
        out.bypass.append(str(addr))

    known = [lane for lane in lanes if lane.mode in _MODES]
    for lane in lanes:
        if lane.mode not in _MODES:
            out.problems.append(Problem(
                code=BAD_MODE, lane=lane.uid,
                text=f"{_name(lane)}: mode {lane.mode!r} is not split or full"))

    full_lanes = [lane for lane in known if lane.mode == "full"]
    # The lanes that stay full: only the highest priority one when there are
    # several. The caller's Lane objects are never mutated, so planning the
    # same lanes twice gives the same answer.
    keep_full = set(id(lane) for lane in full_lanes)
    if len(full_lanes) > 1:
        names = ", ".join(_name(lane) for lane in full_lanes)
        out.problems.append(Problem(
            code=TOO_MANY_FULL, lane=full_lanes[0].uid,
            text=f"{len(full_lanes)} full lanes ({names}); "
                 "only one can carry the default route"))
        for lane in sorted(full_lanes, key=lambda x: (-x.priority, x.uid))[1:]:
            keep_full.discard(id(lane))
            out.problems.append(Problem(
                code=DEMOTE_FULL, lane=lane.uid, other=full_lanes[0].uid,
                text=f"{_name(lane)}: demoted to split"))

    # A foreign default refuses a full lane: two defaults cannot share the
    # table. Checked once per device, and once per full lane.
    foreign_defaults = {f.device for f in foreign if _is_default(_network(f.prefix))}

    # A prefix two lanes want, per family. Collected once so a tie is a single
    # problem naming both, not one per lane.
    claims: dict[tuple[int, str], list[Lane]] = {}
    for lane in known:
        for raw in lane.wants:
            net = _network(raw)
            if net is None:
                out.problems.append(Problem(
                    code=BAD_CIDR, lane=lane.uid, prefix=raw,
                    text=f"{_name(lane)}: {raw!r} is not a CIDR"))
                continue
            claims.setdefault((net.version, str(net)), []).append(lane)

    reported: dict[tuple[int, str], int] = {}
    # Devices already reported for owning a default route, mapped to the lane
    # it was reported for: one line per lane and cause, never per prefix.
    foreign_seen: dict[str, str] = {}
    for lane in known:
        own = _host(lane.server_ip)
        for raw in lane.wants:
            net = _network(raw)
            if net is None:
                continue

            # A prefix that *is* a server address is dropped: the server is
            # reached on the physical uplink, not through the tunnel it lives
            # behind. Its own server first, then any other lane's, then the
            # caller's server_ips.
            if own is not None and own.version == net.version:
                if net.prefixlen == own.max_prefixlen and own in net:
                    out.problems.append(Problem(
                        code=OWN_SERVER, lane=lane.uid, prefix=str(net),
                        text=f"{_name(lane)}: {net} is its own server address"))
                    continue
            if _another_server(net, hosts, lane, out):
                continue

            # A split lane asking for the default is asking for the wrong
            # mode: the default belongs to a full lane alone.
            if lane.mode == "split" and _is_default(net):
                out.problems.append(Problem(
                    code=SPLIT_WANTS_DEFAULT, lane=lane.uid, prefix=str(net),
                    text=f"{_name(lane)}: {net} is the default route; "
                         "choose full"))
                continue

            claimants = claims.get((net.version, str(net)), [])
            if len(claimants) > 1:
                winner = min(claimants, key=lambda x: (-x.priority, x.uid))
                key = (net.version, str(net))
                if key not in reported:
                    reported[key] = 1
                    losers = sorted((x for x in claimants if x is not winner),
                                    key=lambda x: (-x.priority, x.uid))
                    out.problems.append(Problem(
                        code=SHARED_PREFIX, lane=losers[0].uid if losers else lane.uid,
                        prefix=str(net), other=winner.uid,
                        text=f"{net} is wanted by "
                             f"{' and '.join(sorted(_name(c) for c in claimants))};"
                             + "; ".join(f"{_name(x)} (priority {x.priority})"
                                         " does not get it" for x in losers)))
                if winner is not lane:
                    continue

            if _lan_covered(net, lan_nets):
                if not lane.allow_lan:
                    out.problems.append(Problem(
                        code=LAN_NOT_ASKED, lane=lane.uid, prefix=str(net),
                        text=f"{_name(lane)}: {net} is on the LAN and the lane"
                             " did not ask for it (allow_lan)"))
                    continue

            # A full lane's own default (0.0.0.0/0, or a /1 or /2 part of it)
            # is the default it already gets; writing it as a route too would
            # duplicate it, and the foreign-default report for this lane is
            # made once in the loop below. Skipping it before _foreign() is
            # what stops the lane being told twice.
            if lane.mode == "full" and _is_default(net):
                continue

            if _foreign(net, foreign, out, foreign_seen):
                continue

            out.routes.append(Route(prefix=str(net), lane=lane.uid,
                                    family=net.version))

    # Full lanes: the two /1 halves per family, once each. The IPv4 halves
    # always; the IPv6 halves when the lane wants any IPv6. A lane refused the
    # default by a foreign VPN gets none of them.
    for lane in known:
        if lane.mode != "full" or id(lane) not in keep_full:
            continue
        if foreign_defaults:
            device = ", ".join(sorted(foreign_defaults))
            out.problems.append(Problem(
                code=FOREIGN_DEFAULT, lane=lane.uid, other=device,
                text=f"{_name(lane)}: {device} already owns a default route, "
                     "so this lane is refused the default"))
            continue
        for prefix in FULL_V4:
            out.routes.append(Route(prefix=prefix, lane=lane.uid, family=4))
        if _wants_v6(lane):
            for prefix in FULL_V6:
                out.routes.append(Route(prefix=prefix, lane=lane.uid, family=6))

    out.routes = _dedup(out.routes)
    out.routes.sort(key=lambda r: (r.family, _prefixlen(r.prefix), r.prefix, r.lane))
    out.bypass = sorted(set(out.bypass), key=_host_sort_key)
    return out


def _name(lane: Lane) -> str:
    return lane.name or lane.uid


def _another_server(net, hosts: dict, lane: Lane, out: Plan) -> bool:
    """True when `net` is exactly another lane's server, or an address the
    caller put in server_ips. Both are reached on the physical uplink, so the
    lane loses the prefix and hears why."""
    for text, addr in hosts.items():
        if addr.version != net.version:
            continue
        if net.prefixlen != addr.max_prefixlen or addr not in net:
            continue
        owner = next((x for x in (lane, ) if _host(x.server_ip) == addr), None)
        if owner is not None and owner is lane:
            continue  # reported as OWN_SERVER above
        out.problems.append(Problem(
            code=OTHER_SERVER, lane=lane.uid, prefix=text,
            other=owner.uid if owner is not None else "",
            text=f"{_name(lane)}: {text} is a server address and stays on "
                 "the physical uplink"))
        return True
    return False


def _host_sort_key(text: str):
    addr = ipaddress.ip_address(text)
    return (addr.version, addr)


def _wants_v6(lane: Lane) -> bool:
    """A lane plans IPv6 only when it asked for an IPv6 range."""
    return any((_network(raw) or _V6_ANY).version == 6 for raw in lane.wants)


def _wants_v4(lane: Lane) -> bool:
    return any((_network(raw) or _V4_ANY).version == 4 for raw in lane.wants)


_V4_ANY = ipaddress.ip_network("0.0.0.0/0")
_V6_ANY = ipaddress.ip_network("::/0")


def _foreign(net, foreign: list[ForeignRoute], out: Plan,
             seen: dict[str, str]) -> bool:
    """True when this prefix belongs to another VPN and we leave it alone.

    A foreign default (/0, or its /1 and /2 halves) is not something a split
    lane can take, so it is reported once per lane rather than once per
    prefix -- `seen` maps a device to the lane it was reported for. A full
    lane is not reported here at all: the loop that gives it its default
    reports it once, with every device named. A foreign prefix equal to ours,
    or one containing ours, is dropped and reported; a foreign prefix inside
    ours wins on its own and is reported.
    """
    for item in foreign:
        other = _network(item.prefix)
        if other is None or other.version != net.version:
            continue
        if _is_default(other):
            if item.device not in seen:
                seen[item.device] = str(net)
                out.problems.append(Problem(
                    code=FOREIGN_DEFAULT, other=item.device,
                    text=f"{item.device} already owns a default route; this "
                         "lane keeps its own prefixes"))
            continue
        if net == other or net.subnet_of(other):
            out.problems.append(Problem(
                code=FOREIGN_PREFIX, prefix=str(net), other=item.device,
                text=f"{net} belongs to {item.device}; it is left alone"))
            return True
        if other.subnet_of(net):
            out.problems.append(Problem(
                code=FOREIGN_INSIDE, prefix=str(net), other=item.device,
                text=f"{other} on {item.device} is inside {net} and wins on "
                     "its own"))
    return False


def _prefixlen(prefix: str) -> int:
    net = _network(prefix)
    return net.prefixlen if net is not None else 0


def _dedup(routes: list[Route]) -> list[Route]:
    seen: set[tuple[int, str]] = set()
    out: list[Route] = []
    for route in routes:
        key = (route.family, route.prefix)
        if key in seen:
            continue
        seen.add(key)
        out.append(route)
    return out
