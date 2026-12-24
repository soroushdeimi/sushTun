"""Parse a WireGuard .conf: peers, AllowedIPs, DNS, MTU, keys, and what we drop.

Pure, like the rest of core/lanes: no socket, no wireguard-go, no process. A
.conf comes from whoever wrote the profile, so everything is validated here and
anything the lane does not understand is reported in `dropped` rather than run.
Keys never appear in repr() or in a log line: a caller has to ask for the hex
form on purpose.
"""
from __future__ import annotations

import base64
import binascii
import ipaddress
from dataclasses import dataclass, field


def _b64_key(raw: str) -> str | None:
    """A 32-byte base64 key, or None. Raises nothing: a .conf from a stranger
    holds anything."""
    try:
        decoded = base64.b64decode(raw.strip(), validate=True)
    except (binascii.Error, ValueError):
        return None
    return decoded.hex() if len(decoded) == 32 else None


def _peer_key(peer: Peer) -> str:
    """The identity of a peer section, for the duplicate-key check. Empty when
    the file gave no usable public key."""
    return peer.public_key_hex


def is_valid_key(raw: str) -> bool:
    """A WireGuard key: 32 bytes, base64."""
    return _b64_key(raw) is not None


def _cidr(raw: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        return ipaddress.ip_network(raw.strip(), strict=False)
    except ValueError:
        return None


@dataclass
class Peer:
    public_key: str = ""
    public_key_hex: str = ""
    preshared_key: str = ""
    preshared_key_hex: str = ""
    endpoint: str = ""
    endpoint_host: str = ""
    endpoint_port: int | None = None
    allowed_ips: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = field(
        default_factory=list)
    keepalive: int | None = None


@dataclass
class WgConf:
    name: str = ""
    private_key_hex: str = ""
    address: list[ipaddress.IPv4Interface | ipaddress.IPv6Interface] = field(
        default_factory=list)
    dns: list[str] = field(default_factory=list)
    mtu: int | None = None
    table: str = "off"
    fwmark: int | None = None
    peers: list[Peer] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    dropped: list[tuple[str, str]] = field(default_factory=list)

    # Keys stay out of repr(): a .conf holds the private key, and this object
    # ends up in a log line and a traceback sooner or later.
    def __repr__(self) -> str:
        return (f"WgConf(name={self.name!r}, addresses={len(self.address)}, "
                f"peers={len(self.peers)}, mtu={self.mtu!r}, "
                f"dns={self.dns!r}, table={self.table!r})")


def _split_value(line: str) -> tuple[str, str] | None:
    """`Key = value` -> (key, value). Returns None for a line with no '='."""
    if "=" not in line:
        return None
    key, _, value = line.partition("=")
    key = key.strip()
    return (key, value.strip()) if key else None


def parse(text: str, name: str = "") -> WgConf:
    """Parse a WireGuard .conf. Never raises: a bad value is a `problems` entry,
    an unusable section is a `dropped` entry."""
    conf = WgConf(name=name)
    section = ""
    peer: Peer | None = None
    # <inline> blocks: a base64 PrivateKey is one line in practice, but a
    # hand-edited file can wrap it, so collect until the closing tag.
    inline: list[str] = []
    inline_tag = ""

    for raw_line in text.splitlines():
        line = raw_line.lstrip("﻿").strip()
        if not line or line.startswith(("#", ";")):
            continue

        if line.startswith("["):
            # A "]" always ends the section name; anything after it is a
            # comment, never part of the name ("[Peer]  # first peer").
            name_text = line[1:].split("]", 1)[0]
            section = name_text.split("#", 1)[0].split(";", 1)[0].strip().lower()
            if section in ("interface", "peer"):
                # A finished peer goes into the list first: a file with two
                # [Peer] sections has two peers, not one that overwrote the
                # first.
                if peer is not None:
                    conf.peers.append(peer)
                peer = Peer() if section == "peer" else None
            else:
                if peer is not None:
                    conf.peers.append(peer)
                peer = None
                conf.dropped.append((section or name_text.strip(), "unknown section"))
            continue

        if inline_tag:
            if line.startswith(f"</{inline_tag}"):
                conf.problems.extend(_inline_errors(inline_tag, inline))
                inline, inline_tag = [], ""
            else:
                inline.append(line)
            continue

        if line.startswith("<") and line.endswith(">"):
            inline_tag = line[1:-1].strip()
            inline = []
            continue

        pair = _split_value(line)
        if pair is None:
            conf.dropped.append((line, "no key = value"))
            continue
        key, value = pair
        low = key.lower()

        if section == "interface":
            _interface_option(conf, key, low, value)
        elif section == "peer":
            assert peer is not None
            _peer_option(conf, peer, key, low, value)
        elif section:
            conf.dropped.append((key, f"inside [{section}]"))

    if peer is not None:
        conf.peers.append(peer)
    # Same public key twice: the kernel would refuse it, so say so instead.
    seen: set[str] = set()
    for item in conf.peers:
        ident = _peer_key(item)
        if ident and ident in seen:
            conf.problems.append("the same peer public key appears twice")
        seen.add(ident)
    return conf


def _inline_errors(tag: str, body: list[str]) -> list[str]:
    """An inline block that holds nothing to read."""
    if not "".join(body):
        return [f"empty <{tag}> block"]
    return []


def _interface_option(conf: WgConf, key: str, low: str, value: str) -> None:
    if low == "privatekey":
        hexed = _b64_key(value)
        if hexed is None:
            conf.problems.append(f"{key}: not a 32-byte base64 key")
        else:
            conf.private_key_hex = hexed
        return
    if low == "address":
        for item in (p.strip() for p in value.split(",")):
            if not item:
                continue
            try:
                conf.address.append(ipaddress.ip_interface(item))
            except ValueError:
                conf.problems.append(f"Address: {item!r} is not an address/prefix")
        return
    if low == "dns":
        conf.dns.extend(p.strip() for p in value.split(",") if p.strip())
        return
    if low == "mtu":
        conf.mtu = _int(value, conf, key)
        return
    if low == "table":
        conf.table = value
        return
    if low == "fwmark":
        conf.fwmark = _int(value, conf, key)
        return
    if low in ("preup", "postup", "predown", "postdown"):
        # Never kept: they run a command as root, and this module is pure.
        conf.dropped.append((key, "script hook: never run here"))
        return
    conf.dropped.append((key, "unknown interface option"))


def _peer_option(conf: WgConf, peer: Peer, key: str, low: str, value: str) -> None:
    if low == "publickey":
        hexed = _b64_key(value)
        if hexed is None:
            conf.problems.append(f"{key}: not a 32-byte base64 key")
        else:
            peer.public_key = value.strip()
            peer.public_key_hex = hexed
        return
    if low == "presharedkey":
        hexed = _b64_key(value)
        if hexed is None:
            conf.problems.append(f"{key}: not a 32-byte base64 key")
        else:
            peer.preshared_key = value.strip()
            peer.preshared_key_hex = hexed
        return
    if low == "endpoint":
        peer.endpoint = value.strip()
        host, sep, port = value.rpartition(":")
        if not sep:
            # A bare host: no port in the file at all.
            peer.endpoint_host = value.strip("[]")
            conf.problems.append(f"Endpoint: {value!r} has no port")
        elif port.isdigit():
            peer.endpoint_host = host.strip("[]")
            peer.endpoint_port = int(port)
        elif ":" in host:
            # An IPv6 literal in brackets with no port: "[2001:db8::1]".
            peer.endpoint_host = host.strip("[]")
            conf.problems.append(f"Endpoint: {value!r} has no port")
        else:
            conf.problems.append(f"Endpoint: {value!r} has no port")
        return
    if low == "allowedips":
        for item in (p.strip() for p in value.split(",")):
            if not item:
                continue
            net = _cidr(item)
            if net is None:
                conf.problems.append(f"AllowedIPs: {item!r} is not a CIDR")
            elif net not in peer.allowed_ips:
                peer.allowed_ips.append(net)
        return
    if low == "persistentkeepalive":
        peer.keepalive = _int(value, conf, key)
        return
    if low in ("preup", "postup", "predown", "postdown"):
        conf.dropped.append((key, "script hook: never run here"))
        return
    conf.dropped.append((key, "unknown peer option"))


def _int(value: str, conf: WgConf, key: str) -> int | None:
    try:
        return int(value.strip())
    except ValueError:
        conf.problems.append(f"{key}: {value!r} is not a number")
        return None


def full_tunnel(peer: Peer) -> bool:
    """True when this peer takes everything: one of 0.0.0.0/0 or ::/0."""
    return any(net.prefixlen == 0 for net in peer.allowed_ips)


def is_full_tunnel(conf: WgConf) -> bool:
    """True when any peer of this .conf is a full tunnel."""
    return any(full_tunnel(p) for p in conf.peers)


def allowed_cidrs(conf: WgConf, index: int = 0) -> list[str]:
    """The AllowedIPs of one peer as CIDR strings, in file order."""
    if not 0 <= index < len(conf.peers):
        return []
    return [str(net) for net in conf.peers[index].allowed_ips]
