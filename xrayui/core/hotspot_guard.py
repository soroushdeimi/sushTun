"""Hotspot protection: what the devices on the hotspot may reach.

A shared hotspot lets every joined device reach everything the host can,
including the rest of the home network. This blocks ranges, ports, sites and
single devices for those clients only, in a table of its own
(`inet sushtun_hotspot`) so no other table is ever touched.

The rules match traffic arriving *from* the hotspot interface, on FORWARD (what
a client sends on into the tunnel) and on INPUT (what a client sends to this
computer). Every chain opens with `iifname != "<ap>" return`, so traffic the
host starts itself is never matched and only guests are ever blocked. A blocked
device is dropped first, before the DHCP and DNS accepts, or it would be let
back in by them.

Sites are not nft's business: nft cannot match the *name* a device asked for,
so dnsmasq answers them. NetworkManager's shared dnsmasq reads
`/etc/NetworkManager/dnsmasq-shared.d/*.conf`, and one `address=/site/` line
there makes it answer "no such name" for that site and its subdomains. The
guest's own DNS (53 and 853) is then dropped, so it has to use ours.

Off by default, and Linux only: on Windows the Mobile Hotspot NATs its clients
and it is unproven that Windows Firewall sees that traffic, so the section is
hidden there rather than claimed. Without nft there is no fallback -- the rules
are refused, not translated into iptables.

Everything here is Qt-free and English; the UI translates the message strings
later.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import proc

# Our own table, created and deleted whole so one `nft -f -` replaces it
# atomically: if the new table is refused, the old one is still there.
TABLE = "sushtun_hotspot"
# Priority -5: ahead of the other tables' forward rules, which is what makes
# the block hold whatever else is installed.
PRIORITY = -5

# The private ranges a guest must not reach, plus link-local and the
# carrier-grade range. The hotspot's own subnet and this computer's uplink
# subnets are not here: they are read from the running machine and added.
LAN_V4 = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
          "100.64.0.0/10")
LAN_V6 = ("fc00::/7", "fe80::/10")

# dnsmasq's DHCP server on the hotspot interface: client 68 -> server 67 for
# IPv4, 547 -> 546 for IPv6.
DHCP_PORTS = (67, 547)
# What a device does when it looks up a name: plain DNS is dnsmasq on this
# computer, which then asks the host resolver (hotspot.py, the shared-mode
# section). 853 is DNS over TLS, which a device may run itself.
DNS_PORT = 53
DOT_PORT = 853

# The dnsmasq config NetworkManager's shared mode reads, and our own file in
# it. Written root-owned and atomically; only this file is ever touched.
SITES_DIR = "/etc/NetworkManager/dnsmasq-shared.d"
SITES_FILE = "sushtun-guard.conf"

# dnsmasq's lease file for a shared connection: one line per lease,
# `<expiry> <mac> <ip> <hostname|*> <client-id|*>`, plus one `duid` line per
# client that never gave a name.
LEASE = "/var/lib/NetworkManager/dnsmasq-{iface}.leases"

# Every protocol a port line may name. "tcp" and "udp" each fill their own set;
# leaving the suffix off fills both, whichever the address family.
PROTO_BOTH = "tcp,udp"
PROTOS = ("tcp", "udp", PROTO_BOTH)

# An nft interface name: no quote, no space, at most 15 characters.
IFACE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")
# A site name as dnsmasq writes it: letters, digits, hyphen and dots. No
# quote, no `#`, no newline -- this goes into a root-owned config file.
SITE_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")
_MAC_HEX = "0123456789abcdefABCDEF"


class GuardError(Exception):
    """The protection could not be installed, or has no tool to install on."""


# -- reading the setting -----------------------------------------------------

def lines(cfg: dict, key: str) -> list[str]:
    """A list setting's non-empty, stripped lines, in the order given.

    Public because the page reads its own lists through it: one parser for the
    setting and for what the user typed, so what is saved is what is checked.
    A setting holds a list; a page holds one text box, whose lines are passed
    as `{"v": text}`.
    """
    values = cfg.get(key)
    if isinstance(values, str):
        return [ln.strip() for ln in values.splitlines() if ln.strip()]
    if not isinstance(values, list):
        return []
    return [str(v).strip() for v in values if str(v).strip()]


def _devices(cfg: dict) -> list[dict]:
    """{"mac": lower-case MAC, "name": the name the user gave} per device."""
    out = []
    for item in cfg.get("devices") or []:
        if not isinstance(item, dict):
            continue
        mac = str(item.get("mac") or "").strip().lower()
        if mac:
            out.append({"mac": mac, "name": str(item.get("name") or "").strip()})
    return out


def macs(cfg: dict) -> list[str]:
    """The MAC addresses in the setting, in the order given."""
    return [d["mac"] for d in _devices(cfg)]


def _net(text: str):
    """A network line, or None when it is not one."""
    try:
        return ipaddress.ip_network(str(text).strip(), strict=False)
    except ValueError:
        return None


def _port(text: str) -> tuple[str, int, int] | None:
    """"25", "6881-6889", "443/udp" -> (protocol, first, last), or None."""
    spec, _, proto = text.partition("/")
    proto = proto.strip().lower()
    if proto not in ("", *PROTOS):
        return None
    if "-" in spec:
        low, _, high = spec.partition("-")
    else:
        low, high = spec, ""
    if not (low.strip().isascii() and low.strip().isdigit()
            and (not high.strip() or (high.strip().isascii() and high.strip().isdigit()))):
        return None
    first = int(low)
    last = int(high) if high.strip() else first
    return (proto or PROTO_BOTH), first, last


def site_names(cfg: dict) -> list[str]:
    """The blocked sites as dnsmasq writes them, in the order given.

    A name with anything the config file cannot hold -- a space, a quote, a `#`
    -- is dropped rather than escaped: it would break the whole file, and the
    check has already named it. An international name is written as punycode,
    which is what dnsmasq matches anyway.

    Protection off means no sites: dnsmasq must not keep answering a name the
    guest is allowed to reach again.
    """
    if cfg.get("enabled") is not True:
        return []
    out: list[str] = []
    for text in lines(cfg, "domains"):
        name = text.strip().lower().rstrip(".")
        try:
            name = name.encode("idna").decode("ascii")
        except (UnicodeError, ValueError):
            pass  # not encodable: the check below names it
        if SITE_RE.match(name) and name not in out:
            out.append(name)
    return out


# -- problem(cfg): why it cannot be saved ------------------------------------
# Each message is one line naming the bad line, so the page can mark it with
# the reason. The first one found is what gets shown.

def _bad(text: str, reason: str) -> str:
    return f"'{text}' is {reason}"


def _range_problem(text: str, gateway: str) -> str | None:
    net = _net(text)
    if net is None:
        return _bad(text, "not an address range such as 192.0.2.0/24")
    if net.prefixlen == 0:
        return _bad(text, "the whole internet, so everything would be blocked")
    if gateway:
        own = _net(gateway)
        if own is not None and net.overlaps(own):
            return _bad(text, f"a range covering the hotspot's own network {gateway}")
    return None


def _port_problem(text: str) -> str | None:
    parsed = _port(text)
    if parsed is None:
        return _bad(text, "not a port such as 25 or 6881-6889, optionally /tcp or /udp")
    _proto, first, last = parsed
    if first > last:
        return _bad(text, "a range whose two ports are the wrong way around")
    if not 1 <= first <= last <= 65535:
        return _bad(text, "a number between 1 and 65535")
    return None


def _domain_problem(text: str) -> str | None:
    name = text.strip().lower()
    if not name or any(ch.isspace() for ch in name) or "#" in name or "/" in name:
        return _bad(text, "not a site name such as example.com")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return None if "." in name else _bad(text, "not a site name such as example.com")
    return _bad(text, "an address, not a site name; put addresses in the range list")


def _mac_problem(text: str) -> str | None:
    parts = text.replace("-", ":").split(":")
    if len(parts) != 6 or not all(len(p) == 2 and all(c in _MAC_HEX for c in p)
                                  for p in parts):
        return _bad(text or "(no address)", "not a MAC address such as aa:bb:cc:dd:ee:ff")
    return None


def _device_problem(item) -> str | None:
    if not isinstance(item, dict):
        return _bad(str(item), "not a device with a MAC address and a name")
    return _mac_problem(str(item.get("mac") or "").strip())


def problem(cfg: dict, gateway: str = "") -> str | None:
    """Why the protection can't be saved, naming the bad line, or None.

    `gateway` is the hotspot's own subnet, so a range that swallows it (and
    therefore the devices it must still serve) is refused with an explanation.
    An empty list, even with every switch off, is not a problem: the page says
    "nothing is blocked yet" instead.
    """
    for text in lines(cfg, "ranges"):
        why = _range_problem(text, gateway)
        if why:
            return why
    for text in lines(cfg, "ports"):
        why = _port_problem(text)
        if why:
            return why
    for text in lines(cfg, "domains"):
        why = _domain_problem(text)
        if why:
            return why
    for item in cfg.get("devices") or []:
        why = _device_problem(item)
        if why:
            return why
    return None


def line_problem(key: str, text: str, gateway: str = "") -> tuple[str, str] | None:
    """Why the first bad line of one list is bad, as (the line, the reason).

    The page marks each list on its own, so it needs the reason for a line the
    user is looking at rather than the first bad line of the whole setting.
    """
    check = {"ranges": _range_problem, "ports": _port_problem,
             "domains": _domain_problem}[key]
    for line in str(text).splitlines():
        if not line.strip():
            continue
        why = (check(line, gateway) if key == "ranges" else check(line))
        if not why:
            continue
        bad, _sep, reason = why.partition("' is ")
        return bad.strip("'"), reason
    return None


def cleaned(cfg: dict) -> dict:
    """The setting with every list cleaned and deduplicated, in the order given.

    A line the checks refuse is left out, so what is saved is exactly what the
    rules are built from.
    """
    out = dict(cfg)
    ranges: list[str] = []
    for text in lines(cfg, "ranges"):
        net = _net(text)
        if net is not None and str(net) not in ranges:
            ranges.append(str(net))
    ports: list[str] = []
    for text in lines(cfg, "ports"):
        if text not in ports:
            ports.append(text)
    domains = site_names({**cfg, "domains": lines(cfg, "domains")})
    devices: list[dict] = []
    seen: set[str] = set()
    for device in _devices(cfg):
        if device["mac"] in seen:
            continue
        seen.add(device["mac"])
        devices.append(device)
    out.update(ranges=ranges, ports=ports, domains=domains, devices=devices)
    return out


def blocks_nothing(cfg: dict) -> bool:
    """Is the protection on with nothing in any list and block_lan off?"""
    cfg = cleaned(cfg)
    return bool(cfg.get("enabled")) and not bool(cfg.get("block_lan")) and not any(
        lines(cfg, key) for key in ("ranges", "ports", "domains")) and not macs(cfg)


# -- the rules ----------------------------------------------------------------

def _set(name: str, kind: str, elements: list[str], *, interval: bool = True) -> str:
    """One named set, or "" when it has nothing in it.

    An empty `elements = { }` is refused by nftables, so a set is only written
    when there is something to put in it -- and then only with the rules that
    use it.
    """
    if not elements:
        return ""
    flags = "flags interval; auto-merge; " if interval else ""
    return (f"\tset {name} {{ type {kind}; {flags}elements = "
            f"{{ {', '.join(elements)} }} }}")


def _lan_nets(ap_subnet: str, lan_subnets, version: int) -> list[str]:
    """What block_lan drops: the private ranges, plus the hotspot's own subnet
    and this computer's uplink subnets, whether private or public -- the host's
    services live on those."""
    out = list(LAN_V4 if version == 4 else LAN_V6)
    for text in [ap_subnet, *(lan_subnets or [])]:
        net = _net(text)
        if net is not None and net.version == version and str(net) not in out:
            out.append(str(net))
    return out


def _user_nets(cfg: dict, version: int) -> list[str]:
    return [str(net) for net in (_net(t) for t in lines(cfg, "ranges"))
            if net is not None and net.version == version]


def _port_sets(cfg: dict) -> tuple[list[str], list[str]]:
    """(tcp ports, udp ports) as nft writes them, both families together.

    The sets are `inet_service`, so one entry covers IPv4 and IPv6 alike; a
    port written without a protocol goes into both.
    """
    tcp: list[str] = []
    udp: list[str] = []
    for text in lines(cfg, "ports"):
        parsed = _port(text)
        if parsed is None:
            continue
        _proto, first, last = parsed
        entry = str(first) if first == last else f"{first}-{last}"
        for target, protos in ((tcp, ("tcp", PROTO_BOTH)), (udp, ("udp", PROTO_BOTH))):
            if parsed[0] in protos and entry not in target:
                target.append(entry)
    return tcp, udp


def build_script(cfg: dict, ap_iface: str, ap_subnet: str = "", lan_subnets=()) -> str:
    """One nft table of our own, or "" when protection is off.

    `ap_iface` is the hotspot interface; `ap_subnet` is its IPv4 subnet and
    `lan_subnets` the subnets of this computer's own networks. Both come from
    the running machine: the addresses are NetworkManager's, not ours.
    """
    cfg = cleaned(cfg)
    ap = str(ap_iface or "").strip()
    if not ap:
        return ""
    if not IFACE_RE.match(ap):
        raise GuardError(f"'{ap}' is not an interface name nft can use")
    if not bool(cfg.get("enabled")):
        return ""

    blocked_lan = bool(cfg.get("block_lan"))
    lan4 = _lan_nets(ap_subnet, lan_subnets, 4) if blocked_lan else []
    lan6 = _lan_nets(ap_subnet, lan_subnets, 6) if blocked_lan else []
    user4, user6 = _user_nets(cfg, 4), _user_nets(cfg, 6)
    devices = macs(cfg)
    sites = site_names(cfg)
    tcp_ports, udp_ports = _port_sets(cfg)

    sets = [s for s in (
        _set("lan4", "ipv4_addr", lan4),
        _set("lan6", "ipv6_addr", lan6),
        _set("user4", "ipv4_addr", user4),
        _set("user6", "ipv6_addr", user6),
        _set("macs", "ether_addr", devices, interval=False),
        _set("tports", "inet_service", tcp_ports),
        _set("uports", "inet_service", udp_ports),
    ) if s]

    def rule(text: str) -> str:
        return f"\t\t{text}"

    forward = [rule(f'iifname != "{ap}" return')]
    if devices:
        forward.append(rule("ether saddr @macs drop"))
    if user4:
        forward.append(rule("ip daddr @user4 drop"))
    if lan4:
        forward.append(rule("ip daddr @lan4 drop"))
    if lan6:
        forward.append(rule("ip6 daddr @lan6 drop"))
    if user6:
        forward.append(rule("ip6 daddr @user6 drop"))
    if tcp_ports:
        forward.append(rule("tcp dport @tports drop"))
    if udp_ports:
        forward.append(rule("udp dport @uports drop"))
    if sites:
        # Make the guest use our DNS: dnsmasq is what answers the site names.
        forward.append(rule(f"meta l4proto {{ tcp, udp }} th dport "
                            f"{{ {DNS_PORT}, {DOT_PORT} }} drop"))

    inbound = [rule(f'iifname != "{ap}" return')]
    if devices:
        inbound.append(rule("ether saddr @macs drop"))
    inbound += [
        rule(f"udp dport {{ {DHCP_PORTS[0]}, {DHCP_PORTS[1]} }} accept"),
        rule(f"meta l4proto {{ tcp, udp }} th dport {DNS_PORT} accept"),
        rule("icmpv6 type { nd-router-solicit, nd-neighbor-solicit, "
             "nd-neighbor-advert } accept"),
        rule("ct state established,related accept"),
    ]
    if blocked_lan:
        # Everything else a guest sends to this computer is then dropped too.
        # Without block_lan only the devices and the ports are blocked, so the
        # chain ends at the accepts above.
        inbound.append(rule("drop"))
    if tcp_ports and not blocked_lan:
        inbound.append(rule("tcp dport @tports drop"))
    if udp_ports and not blocked_lan:
        inbound.append(rule("udp dport @uports drop"))

    script = [f"table inet {TABLE} {{"]
    script += [f"\tdelete table inet {TABLE}"] if is_active() else []
    script += sets
    script += ["\tchain forward {",
               f"\t\ttype filter hook forward priority {PRIORITY}; policy accept;"]
    script += forward + ["\t}", "\tchain input {",
                         f"\t\ttype filter hook input priority {PRIORITY}; "
                         "policy accept;"]
    script += inbound + ["\t}", "}"]
    return "\n".join(script) + "\n"


# -- install / remove ---------------------------------------------------------

def supported() -> bool:
    return shutil.which("nft") is not None


def is_active() -> bool:
    """Is our table loaded right now?"""
    return supported() and proc.run(["nft", "list", "table", "inet", TABLE]).returncode == 0


def install(cfg: dict, ap_iface: str, ap_subnet: str = "", lan_subnets=()) -> None:
    """Replace the table in one atomic `nft -f -`. Raises GuardError.

    One load, never a separate delete first: if the new table is refused, the
    old one is still there and the guest keeps the protection it had. When
    there is nothing left to block the table is removed instead, so turning the
    protection off takes its rules down with it.
    """
    script = build_script(cfg, ap_iface, ap_subnet, lan_subnets)
    if not script:
        # Protection off, or nothing in it: the table goes, or a guest of the
        # last time keeps the rules it was given under. With no interface there
        # is no hotspot to protect, and nothing to take down either.
        if str(ap_iface or "").strip():
            remove()
        return
    if not supported():
        raise GuardError("needs nftables")
    result = proc.run(["nft", "-f", "-"], stdin=script)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        raise GuardError(detail[-1] if detail else "nft refused the rules")


def remove() -> None:
    """Delete the table and the site file. Idempotent; neither is an error."""
    if supported():
        proc.run(["nft", "delete", "table", "inet", TABLE])
    remove_sites()


def sites_path(directory: str | Path = SITES_DIR) -> Path:
    return Path(directory) / SITES_FILE


def write_sites(cfg: dict, directory: str | Path = SITES_DIR) -> Path | None:
    """dnsmasq's config for the blocked sites, or None when there are none.

    Written atomically and mode 0644, so dnsmasq -- which runs as nobody -- can
    read it, and this is the only file in that directory we ever touch. A list
    that is now empty removes the file instead of leaving it behind.
    """
    names = site_names(cfg)
    path = sites_path(directory)
    if not names:
        path.unlink(missing_ok=True)
        return None
    text = ("# Written by sushTun for the hotspot; do not edit.\n"
            + "".join(f"address=/{name}/\n" for name in names))
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    # dnsmasq skips a file whose name starts with "." or ends with "~" (man
    # dnsmasq, conf-dir), so a half-written temp file here is never loaded.
    fd, tmp = tempfile.mkstemp(prefix=f".{SITES_FILE}", suffix=".tmp~",
                               dir=str(directory))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp, 0o644)
        Path(tmp).replace(path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def remove_sites(directory: str | Path = SITES_DIR) -> None:
    """Delete our own config file, and nothing else in that directory."""
    sites_path(directory).unlink(missing_ok=True)


# -- joined devices -----------------------------------------------------------

def _lease_devices(ap_iface: str) -> list[dict]:
    """dnsmasq's lease file: `<expiry> <mac> <ip> <hostname|*> <client-id|*>`.

    A client that never gave a name has "*" in the hostname field, and a
    `duid` line holds a client id instead of an address, so a line that is not
    five fields is not a lease and is skipped rather than guessed at.
    """
    try:
        text = Path(LEASE.format(iface=ap_iface)).read_text(encoding="utf-8",
                                                        errors="replace")
    except OSError:
        return []
    out: list[dict] = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 5:
            continue
        _expiry, mac, ip, name, _client_id = fields
        out.append({"name": "" if name == "*" else name, "ip": ip, "mac": mac.lower()})
    return out


def _neigh_devices(ap_iface: str) -> list[dict]:
    """Everything the kernel has a working neighbour entry for.

    An entry the kernel never got an answer for (FAILED, INCOMPLETE) is a
    guess, not a device, and is left out.
    """
    result = proc.run(["ip", "-j", "neigh", "show", "dev", ap_iface])
    if result.returncode != 0:
        return []
    try:
        entries = json.loads(result.stdout or "[]")
    except ValueError:
        return []
    out = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not entry.get("lladdr"):
            continue
        if str(entry.get("state", "")).upper() in ("FAILED", "INCOMPLETE"):
            continue
        out.append({"name": "", "ip": str(entry.get("dst") or ""),
                    "mac": str(entry["lladdr"]).lower()})
    return out


def devices(ap_iface: str) -> list[dict]:
    """The devices on the hotspot: {name, ip, mac}, the lease file first."""
    out = _lease_devices(ap_iface)
    seen = {d["mac"] for d in out}
    for device in _neigh_devices(ap_iface):
        if device["mac"] not in seen:
            seen.add(device["mac"])
            out.append(device)
    return out


def named(cfg: dict) -> dict[str, str]:
    """The name the user gave each blocked MAC, so a device can be labelled."""
    return {d["mac"]: d["name"] for d in _devices(cfg) if d["name"]}
