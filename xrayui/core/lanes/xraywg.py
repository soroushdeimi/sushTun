"""The lanes inside Xray: one outbound and one rule each, of both kinds.

A WireGuard lane runs inside Xray itself: the core already has a WireGuard
outbound (core/outbounds/wireguard.py) and our TUN already receives the
traffic, so a lane needs no new interface, no driver and no `wg` tool. An
OpenVPN lane cannot -- it is a client that makes its own device -- so its
outbound is a plain `freedom` one pinned to that device. Either way it is one
extra outbound tagged `lane-<uid>`, plus one routing rule sending the lane's
ranges to it.

Nothing here may stop the main connection: a bad record, a bad .conf or an
endpoint that will not resolve drops that lane and says why in plain words.

The private key and the preshared key never appear in a warning, a log line, an
exception text or a repr.
"""
from __future__ import annotations

import ipaddress
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Protocol

from . import plan as plan_mod
from . import store as store_mod
from . import wgconf

# The placeholder every other direct-dialling outbound binds with: render.
# _apply_iface_alias substitutes it for the live interface alias.
IFACE = "__IFACE__"

Resolve = Callable[[str], str]


@dataclass
class WgLane:
    """One WireGuard lane, ready to render."""

    uid: str = ""
    name: str = ""
    tag: str = ""
    routes: list[str] = field(default_factory=list)
    # Peer index -> the address its endpoint host resolved to. A peer with no
    # endpoint is dropped with a warning, and its ranges with it.
    endpoints: dict[int, str] = field(default_factory=dict)
    conf: wgconf.WgConf | None = None
    address: list[str] = field(default_factory=list)
    mtu: int | None = None
    # Things true of this lane that are not problems and not warnings: a DNS
    # line the lane ignores, a range the planner refused. For the UI to show
    # on the record, never for the connection log.
    notes: list[str] = field(default_factory=list)

    def __repr__(self) -> str:
        # The keys stay out: this object ends up in a log line sooner or later.
        return (f"WgLane(uid={self.uid!r}, name={self.name!r}, tag={self.tag!r}, "
                f"routes={self.routes!r}, endpoints={self.endpoints!r}, "
                f"mtu={self.mtu!r})")


class Lane(Protocol):
    """What the two kinds of lane share, so render can take both: the outbound
    is tagged `tag`, the routing rule sends `routes` to it, and the addresses
    that stay on the physical uplink are `server_ips` -- a WireGuard lane's
    resolved endpoints, an OpenVPN lane's resolved remotes.

    `device` is the interface Xray binds an OpenVPN lane's outbound to: the
    device openvpn itself makes. A WireGuard lane has no such device and binds
    to the uplink like every other direct-dialling outbound, so it carries the
    empty string.
    """

    uid: str
    name: str
    tag: str
    routes: list[str]
    server_ips: list[str]
    device: str


def wants_of(record: store_mod.LaneRecord) -> list[str]:
    """The ranges a record asks for: its own, and for a WireGuard record with
    none, the AllowedIPs of its stored profile. Empty when it has neither.
    assemble.py plans with this and prepares with it too, so the file is
    parsed twice -- nothing here is cached, by design."""
    if record.wants:
        return list(record.wants)
    text = _profile_text(record)
    if not text:
        return []
    conf = wgconf.parse(text, name=record.name)
    return [str(net) for peer in conf.peers for net in peer.allowed_ips]


def _profile_text(record: store_mod.LaneRecord) -> str:
    return (str(record.profile.get("conf", ""))
            if isinstance(record.profile, dict) else "")


def prepare(record: store_mod.LaneRecord, routes: list[str],
            problems: list[plan_mod.Problem], server_ips: list[str],
            resolve: Resolve | None = None
            ) -> tuple[WgLane | None, str, list[str]]:
    """One record as one lane, or None with the reason it was dropped.

    `routes` are the prefixes the planner gave this record and `problems` its
    own share of what the planner said: the one call for every lane lives in
    assemble.py, so nothing here plans anything. `server_ips` are the
    addresses that stay on the physical uplink, and `resolve` turns an
    endpoint host into an address.

    The record is built from its own stored profile (`LaneRecord.profile`),
    never from the user's file: the file may have moved or changed, and the
    parsed profile is what the lane runs.

    The third element is the lane's own notes: things true of it that are
    neither a problem nor a warning (a DNS line it ignores, a range the plan
    refused, a peer skipped for having no endpoint). They go on the record
    for the UI, never into the connection log.
    """
    notes: list[str] = []
    if not record.enabled:
        return None, "", notes
    if record.kind != "wireguard":
        return None, f"{record.name}: only WireGuard lanes run inside Xray", notes
    if record.mode != "split":
        return None, (f"{record.name}: use it as the main server instead -- a "
                      "full lane would take the whole default route"), notes
    text = _profile_text(record)
    if not text:
        return None, f"{record.name}: it has no stored profile", notes
    conf = wgconf.parse(text, name=record.name)
    if not conf.peers:
        return None, f"{record.name}: the profile has no [Peer]", notes
    for problem in conf.problems:
        # A problem of one record names that record, never another's.
        notes.append(problem if problem.startswith(record.name)
                     else f"{record.name}: {problem}")
    if conf.dns:
        # Domain names behind the lane are out of scope: Xray's own resolver
        # answers them, so a DNS = line here would do nothing. A note on the
        # record, not a warning on every connect.
        notes.append("the DNS line in the profile is ignored; name lookups "
                     "stay with Xray's resolver")

    wants = wants_of(record)
    if not wants:
        return None, f"{record.name}: it asks for no range", notes

    endpoints: dict[int, str] = {}
    for index, peer in enumerate(conf.peers):
        host = peer.endpoint_host
        if not host:
            # A peer with no endpoint cannot be dialled, so it goes with its
            # ranges -- and the note says what is missing, not that a name
            # failed to resolve.
            notes.append("a peer has no endpoint"
                         + (f" ({', '.join(str(n) for n in peer.allowed_ips)})"
                            if peer.allowed_ips else "")
                         + "; it and its ranges are skipped")
            continue
        # A literal endpoint needs no resolver; a name does, and a name that
        # will not resolve drops the peer rather than rendering an outbound
        # Xray could not dial.
        ip = _resolve(host, resolve)
        if ip is not None:
            endpoints[index] = ip
        else:
            notes.append(f"{host} did not resolve; that peer is skipped")
    if not endpoints:
        first = conf.peers[0]
        if not first.endpoint_host:
            return None, (f"{record.name}: a peer has no endpoint"
                          + (f" ({', '.join(str(n) for n in first.allowed_ips)})"
                             if first.allowed_ips else "")), notes
        return None, f"{record.name}: {first.endpoint_host} did not resolve", notes

    refused = len(wants) - len(routes)
    if refused > 0:
        # Partly refused: the lane runs with what is left, and the note says
        # which range went, rather than losing it in silence.
        notes.append("; ".join(p.text for p in problems) if problems
                     else f"{refused} of {len(wants)} ranges were refused")

    addresses = [str(addr) for addr in conf.address]
    lane = WgLane(uid=record.uid, name=record.name,
                  tag=f"lane-{record.uid}",
                  routes=list(routes),
                  endpoints=endpoints, conf=conf, address=addresses,
                  mtu=conf.mtu)
    lane.notes = notes
    return lane, "", notes


def _resolve(host: str, resolve: Resolve | None) -> str | None:
    """An endpoint host to an address, or None when it will not resolve. A
    literal is returned as it is; a name goes through the resolver, and a name
    that will not resolve drops the lane."""
    bare = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    try:
        ipaddress.ip_address(bare)
        return bare
    except ValueError:
        pass
    try:
        return (resolve or _default_resolve)(host)
    except OSError:
        return None


def _default_resolve(host: str) -> str:
    """The resolver the exits use: getaddrinfo, which knows IPv6 as well as
    IPv4. gethostbyname knows only IPv4 and has no time limit."""
    import socket

    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            for _family, _type, _proto, _canon, addr in socket.getaddrinfo(
                    host, None, family):
                return addr[0]
        except OSError:
            continue
    raise OSError(f"{host} did not resolve")


def outbound(tag: str, conf: wgconf.WgConf,
             endpoints: dict[int, str] | None = None,
             port: int | None = None) -> dict:
    """The Xray outbound for one lane, tagged `tag`.

    Built the way core/outbounds/wireguard.py builds one: `noKernelTun` (our
    TUN already receives the traffic), every peer with its own resolved
    endpoint, allowedIPs, preshared key and keepalive, and the
    bound-to-the-uplink sockopt the other direct-dialling outbounds use.

    `endpoints` maps a peer index to the address its host resolved to; a peer
    with no entry has no endpoint and is dropped with its ranges.
    """
    peers = conf.peers
    if not peers:
        raise ValueError("a WireGuard lane needs at least one peer")
    resolved = endpoints or {}
    out_peers: list[dict] = []
    for index, peer in enumerate(peers):
        host = resolved.get(index)
        if not host:
            continue
        out_peer: dict = {
            "endpoint": f"{_bracket(host)}:{peer.endpoint_port or port or 51820}",
            "publicKey": _base64(peer.public_key_hex),
            "allowedIPs": [str(net) for net in peer.allowed_ips],
        }
        if peer.preshared_key_hex:
            out_peer["preSharedKey"] = _base64(peer.preshared_key_hex)
        if peer.keepalive:
            out_peer["keepAlive"] = peer.keepalive
        out_peers.append(out_peer)
    if not out_peers:
        raise ValueError("a WireGuard lane needs a peer with an endpoint")
    settings: dict = {
        "secretKey": _base64(conf.private_key_hex),
        "peers": out_peers,
        "mtu": conf.mtu or 1420,
        "noKernelTun": True,
        # Gone from the new core (ignored there); the legacy core reads it.
        "domainStrategy": "ForceIP",
    }
    if conf.address:
        settings["address"] = [str(addr) for addr in conf.address]
    return {"tag": tag, "protocol": "wireguard", "settings": settings,
            "streamSettings": {"sockopt": {"interface": IFACE}}}


def ovpn_outbound(lane) -> dict:
    """The Xray outbound of an OpenVPN lane, tagged `lane.tag`.

    A plain `freedom` outbound pinned to the device openvpn made
    (`streamSettings.sockopt.interface`): the traffic is already inside that
    device, so the core must not wrap it in another tunnel of its own. The
    interface is the lane's own device, never the `__IFACE__` placeholder every
    direct-dialling outbound binds with: that one becomes the physical uplink.
    """
    return {"tag": lane.tag, "protocol": "freedom",
            "settings": {"finalRules": [{"action": "allow"}]},
            "streamSettings": {"sockopt": {"interface": lane.device}}}


def _base64(hex_key: str) -> str:
    """A key stored as hex back to the base64 Xray wants."""
    import base64

    return base64.b64encode(bytes.fromhex(hex_key)).decode()


def _bracket(host: str) -> str:
    """An IPv6 address in brackets: "2001:db8::1:51820" would read as one
    address with the port glued to it."""
    try:
        ipaddress.IPv6Address(host)
    except ValueError:
        return host
    return host if host.startswith("[") else f"[{host}]"


def rules_of(cfg: dict, wg: Iterable[Lane], ovpn: Iterable[Lane]) -> None:
    """One routing rule per range of every lane of both kinds, sorted
    together and longest prefix first.

    The rules must go before every user rule (render inserts them in the same
    slot as the DNS and exit rules), so "private ranges go direct"
    (`geoip:private`) cannot take a lane's range away from it. Every rule of
    every lane is sorted together, longest prefix first, so a /24 lane beats a
    /16 lane that contains it.

    Both lists are the lanes that really have an outbound in the config: a rule
    naming a tag that is not there is a config Xray refuses to start.
    """
    built: list[tuple[int, str, str, str]] = []
    for lane in wg:
        for prefix in lane.routes:
            built.append((-_prefixlen(prefix), lane.uid, prefix, lane.tag))
    for lane in ovpn:
        for prefix in lane.routes:
            built.append((-_prefixlen(prefix), lane.uid, prefix, lane.tag))
    # The lane uid breaks a tie, so the order does not depend on the record
    # order.
    for _neg, _uid, prefix, tag in sorted(built):
        cfg.setdefault("routing", {}).setdefault("rules", []).append(
            {"type": "field", "ip": [prefix], "outboundTag": tag})


def apply(cfg: dict, lanes: list[WgLane]) -> tuple[list[str], list[WgLane]]:
    """One outbound per WireGuard lane; return the warnings and the lanes that
    really got one. A lane whose profile is gone or whose outbound would not be
    built has no outbound, so it gets no rule either."""
    warnings: list[str] = []
    built: list[WgLane] = []
    for lane in lanes:
        if lane.conf is None:
            warnings.append(f"{lane.name}: the profile is gone")
            continue
        try:
            cfg.setdefault("outbounds", []).append(
                outbound(lane.tag, lane.conf, lane.endpoints))
        except ValueError as exc:
            warnings.append(f"{lane.name}: {exc}")
            continue
        built.append(lane)
    return warnings, built


def apply_all(cfg: dict, lanes: list[Lane]) -> list[str]:
    """Both kinds in one call: an outbound per WireGuard lane, an outbound per
    OpenVPN lane that has ranges, and every rule of both in one sort. Returns
    the warnings.

    A lane whose outbound could not be built is skipped there AND here: its
    rules would name a tag that is not in the config.
    """
    wireguard: list[WgLane] = []
    openvpn: list = []
    for lane in lanes:
        if isinstance(lane, WgLane):
            wireguard.append(lane)
        else:
            openvpn.append(lane)
    warnings, built = apply(cfg, wireguard)
    # A rule names its outbound, so only the lanes that got one are passed on.
    running = [lane for lane in openvpn if lane.routes]
    for lane in running:
        cfg.setdefault("outbounds", []).append(ovpn_outbound(lane))
    rules_of(cfg, built, running)
    return warnings


def _prefixlen(prefix: str) -> int:
    try:
        return ipaddress.ip_network(prefix, strict=False).prefixlen
    except ValueError:
        return 0
