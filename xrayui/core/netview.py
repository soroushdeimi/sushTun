"""Read-only network picture: who owns which route, and what a tunnel would clash with.

Everything here only READS the system. The parsers are pure functions over
command text so a test can fake every command; `snapshot()` runs them per OS
through proc.run/proc.powershell with timeouts, and a command that fails gives
a partial snapshot plus an entry in `errors` -- never an exception.
"""
from __future__ import annotations

import ipaddress
import json
import subprocess
import sys
from dataclasses import dataclass

from . import proc
from ._net_common import TUN_NAME
from ._net_posix import (
    _MAC_OLD_SPLIT,
    KILLSWITCH_SPLIT,
    KILLSWITCH_TABLE,
    KILLSWITCH_V6_SPLIT,
    MAC_SPLIT,
)
from .network import DEFAULT_SPLIT

# Read-only command timeouts (seconds). Generous: these are local system calls,
# but a wedged helper must not hold the page open forever.
_TIMEOUT_S = 10.0

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

# The tunnel device on macOS is tun2socks' utun; the /2 split routes run over
# it (see _net_posix.mac_add_split_routes). Reused, not retyped.
from .tun2socks import DEVICE as _TUN_DEVICE  # noqa: E402


# Prefixes sushTun itself owns, as networks. The tunnel's split routes plus the
# kill switch blackholes (both are ours: the blackhole only exists because of
# us, and only wins once our tunnel route is gone).
def _our_prefixes() -> set[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    out: set = set()
    for dest, mask in DEFAULT_SPLIT:  # Windows/Linux /1 pair
        out.add(ipaddress.ip_network(f"{dest}/{mask.count('1')}"))
    for prefix in KILLSWITCH_SPLIT:  # Linux/macOS /1 pair
        out.add(ipaddress.ip_network(prefix))
    for prefix in MAC_SPLIT:  # macOS /2 quad
        out.add(ipaddress.ip_network(prefix))
    for prefix in KILLSWITCH_V6_SPLIT:  # v6 blackholes
        out.add(ipaddress.ip_network(prefix))
    for prefix in _MAC_OLD_SPLIT:  # an older macOS build's split
        out.add(ipaddress.ip_network(prefix))
    return out


OUR_PREFIXES = _our_prefixes()


# -- the data classes ---------------------------------------------------------

@dataclass
class Iface:
    """One network interface. `kind` is wifi|ethernet|vpn|virtual|loopback|other."""

    name: str
    label: str
    kind: str
    up: bool
    ipv4: str
    ipv6: str
    mtu: int
    dns: list[str]
    is_ours: bool


@dataclass
class Route:
    """One route. `owner` is sushtun|vpn|system; `blocked` marks a blackhole."""

    dest: str
    gateway: str
    iface: str
    metric: int
    owner: str
    blocked: bool = False


@dataclass
class Snapshot:
    """A read-only picture of the network at one moment."""

    ifaces: list[Iface]
    routes: list[Route]
    default_iface: str
    warnings: list[str]
    errors: list[str]


# -- owner ---------------------------------------------------------------------

def owner_of(dest: str, iface: str, kind: str = "") -> str:
    """Who carries a route, decided by the DEVICE and its KIND, not the prefix:
    our tunnel device -> sushtun; any other interface of kind vpn -> vpn; the
    rest system. (The blackhole and table-5170 rules live in _build_routes,
    which has the route row.)"""
    if iface in (TUN_NAME, _TUN_DEVICE):
        return "sushtun"
    if kind == "vpn":
        return "vpn"
    return "system"


def _as_network(dest: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    """A destination string to a network. 'default' is the v4 default; a bare
    address becomes a host route (/32 or /128)."""
    if dest == "default":
        return ipaddress.ip_network("0.0.0.0/0")
    try:
        if "/" in dest:
            return ipaddress.ip_network(dest, strict=False)
        return ipaddress.ip_network(f"{dest}/32" if ":" not in dest else f"{dest}/128")
    except ValueError:
        return None


def _is_default(dest: str) -> bool:
    net = _as_network(dest)
    return net is not None and net.prefixlen == 0


def _is_default_or_half(dest: str) -> bool:
    """A default or one of its halves (/0 or /1): the one rule conflicts() and
    page_warnings() share for "another VPN owns the default"."""
    net = _as_network(dest)
    return net is not None and net.prefixlen <= 1


# -- Linux parsers (ip -j ...) -------------------------------------------------

def parse_ip_addr(text: str) -> list[dict]:
    """One dict per link from `ip -j -d addr show`: name, kind, up, mtu, ipv4,
    ipv6. The kind comes from linkinfo.info_kind when present (it tells
    wireguard, tun, bridge, veth and docker apart), else from link_type.

    Malformed JSON (a wrapper script, an error page) yields nothing, never a
    traceback -- the same leniency _net_posix._loads_list uses.
    """
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    out: list[dict] = []
    if not isinstance(data, list):
        return []
    for link in data:
        if not isinstance(link, dict):
            continue
        name = link.get("ifname") or ""
        if not name:
            continue
        flags = set(link.get("flags") or [])
        ipv4 = ipv6 = ""
        for info in link.get("addr_info") or []:
            if not isinstance(info, dict):
                continue
            if info.get("family") == "inet" and not ipv4:
                ipv4 = info.get("local", "")
            elif info.get("family") == "inet6" and not ipv6:
                ipv6 = info.get("local", "")
        info_kind = ""
        linkinfo = link.get("linkinfo")
        if isinstance(linkinfo, dict):
            info_kind = str(linkinfo.get("info_kind") or "")
        out.append({
            "name": name,
            "kind": _kind_from_link(info_kind, link.get("link_type", ""), name),
            "up": "UP" in flags and link.get("operstate") != "DOWN",
            "mtu": int(link.get("mtu") or 0),
            "ipv4": ipv4,
            "ipv6": ipv6,
        })
    return out


# The info_kind / link_type values that mean a tunnel device.
_VPN_KINDS = {"wireguard", "tun", "tap", "gre", "gretap", "ipsec", "vti",
              "sit", "vtun", "none"}
_VIRTUAL_KINDS = {"bridge", "veth", "docker", "dummy", "macvlan", "vlan", "vrf",
                  "bond"}


def _kind_from_link(info_kind: str, link_type: str, name: str) -> str:
    if link_type == "loopback" or name in ("lo", "lo0"):
        return "loopback"
    kind = info_kind or link_type
    if kind in _VPN_KINDS:
        return "vpn"
    if kind in _VIRTUAL_KINDS:
        return "virtual"
    if kind == "ether" or link_type == "ether":
        return "wifi" if name.startswith(("wl", "wlan")) else "ethernet"
    return "other"


# Route types that are kernel bookkeeping, not destinations worth showing.
_DROP_ROUTE_TYPES = {"local", "broadcast", "multicast", "anycast"}


def parse_ip_route(text: str) -> list[dict]:
    """One dict per route from `ip -j route show table all` (or its -6 form):
    dest, gateway, iface, metric, type, table. Local/broadcast/multicast/anycast
    routes are dropped; a blackhole is kept and marked."""
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    out: list[dict] = []
    if not isinstance(data, list):
        return []
    for route in data:
        if not isinstance(route, dict):
            continue
        dest = route.get("dst")
        if not dest:
            continue
        rtype = str(route.get("type") or "unicast")
        if rtype in _DROP_ROUTE_TYPES:
            continue
        # Multipath routes keep the gateway on each nexthop; take the first.
        gateway = route.get("gateway", "")
        if not gateway:
            for hop in route.get("nexthops") or []:
                if isinstance(hop, dict) and hop.get("gateway"):
                    gateway = hop["gateway"]
                    break
        out.append({
            "dest": dest,
            "gateway": gateway,
            "iface": route.get("dev", ""),
            "metric": int(route.get("metric") or 0),
            "type": rtype,
            "table": str(route.get("table") or ""),
        })
    return out


def parse_resolvectl_dns(text: str) -> dict[str, list[str]]:
    """{link name: [servers]} from `resolvectl dns` ("Link 2 (eth0): 1.1.1.1")."""
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("Link ") or "(" not in stripped or "):" not in stripped:
            continue
        name = stripped.split("(", 1)[1].split(")", 1)[0].strip()
        servers = [w for w in stripped.split("):", 1)[1].split() if _is_ip(w)]
        if name:
            out[name] = servers
    return out


def _is_ip(word: str) -> bool:
    try:
        ipaddress.ip_address(word)
    except ValueError:
        return False
    return True


# -- macOS parsers -------------------------------------------------------------

def parse_ifconfig(text: str) -> list[dict]:
    """One dict per interface from `ifconfig`: name, kind, up, mtu, ipv4, ipv6.

    The block header line carries flags and the MTU; the indented lines carry
    the addresses. A utun counts as a VPN only when it has an IPv4 address or a
    non-link-local IPv6 one; otherwise it is virtual. An interface with no
    address still appears (down/virtual).
    """
    out: list[dict] = []
    current: dict | None = None
    for line in text.splitlines():
        if line and not line[0].isspace():
            # A new interface block: "en0: flags=8863<UP,...> mtu 1500"
            head = line.split(":", 1)[0]
            flags = _flags_from_ifconfig(line)
            mtu = _mtu_from_ifconfig(line)
            current = {
                "name": head,
                "flags": flags,
                "up": "UP" in flags and "RUNNING" in flags,
                "mtu": mtu,
                "ipv4": "",
                "ipv6": "",
            }
            out.append(current)
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("inet "):
            addr = stripped.split()[1]
            if not current["ipv4"]:
                current["ipv4"] = addr
        elif stripped.startswith("inet6 "):
            addr = stripped.split()[1].split("%", 1)[0]
            if not current["ipv6"]:
                current["ipv6"] = addr
    for row in out:
        row["kind"] = _kind_from_mac_name(
            row["name"], row.pop("flags"), row["ipv4"], row["ipv6"])
    return out


def _flags_from_ifconfig(line: str) -> set[str]:
    start = line.find("<")
    end = line.find(">", start)
    if start < 0 or end < 0:
        return set()
    return set(line[start + 1:end].split(","))


def _mtu_from_ifconfig(line: str) -> int:
    # "en0: flags=... mtu 1500": the MTU is the token after "mtu".
    tokens = line.split()
    for i, token in enumerate(tokens):
        if token == "mtu" and i + 1 < len(tokens) and tokens[i + 1].isdigit():
            return int(tokens[i + 1])
        if token.startswith("mtu=") and token[4:].isdigit():
            return int(token[4:])
    return 0


def _kind_from_mac_name(name: str, flags: set[str], ipv4: str,
                        ipv6: str) -> str:
    if name in ("lo0",):
        return "loopback"
    if name.startswith("utun"):
        # A utun is a VPN only when it carries a real address; the system keeps
        # utun0..n up with link-local addresses only, and those are virtual.
        if ipv4 or (ipv6 and not ipv6.startswith("fe80::")):
            return "vpn"
        return "virtual"
    if name.startswith("en"):
        # Wi-Fi is the only "en" that is wireless; a real Wi-Fi interface on
        # macOS is en0/en1 with an airPort. The hardware-port list is the
        # reliable source, so this is a fallback for a bare ifconfig.
        return "wifi" if "RUNNING" in flags and name == "en0" else "ethernet"
    if name.startswith(("bridge", "gif", "stf", "anpi", "ap1", "llw", "awdl",
                        "pktp")):
        return "virtual"
    return "other"


def parse_netstat_routes(text: str) -> list[dict]:
    """One dict per route from `netstat -rn`: dest, gateway, iface, metric,
    flags.

    Columns: Destination, Gateway, Flags, Netif, [Expire]. The destination may
    be the short macOS form ('0/2', '128.0/2', '127', '169.254'); it is
    expanded to a full CIDR. The v4 and v6 sections are told apart by their
    'Internet:' / 'Internet6:' markers. The flags ride along so the caller can
    skip the interface-scoped (I) routes.
    """
    out: list[dict] = []
    family = 4
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == "Internet:":
            family = 4
            continue
        if stripped == "Internet6:":
            family = 6
            continue
        if not stripped or stripped.startswith(("Routing", "Destination")):
            continue
        toks = line.split()
        if len(toks) < 4:
            continue
        dest, gateway, flags, iface = toks[0], toks[1], toks[2], toks[3]
        net = _mac_dest_network(dest, family)
        out.append({
            "dest": net if net else dest,
            "gateway": gateway,
            "iface": iface,
            "metric": 0,
            "flags": flags,
        })
    return out


def _mac_dest_network(dest: str, family: int) -> str:
    """Expand a netstat destination to a CIDR string ('0/2' -> '0.0.0.0/2')."""
    if dest == "default":
        return "0.0.0.0/0" if family == 4 else "::/0"
    addr, _, plen = dest.partition("/")
    # A v6 zone ('fe80::%lo0') is not part of the network.
    addr = addr.split("%", 1)[0]
    if family == 4:
        # The short form ('0/2', '128.0/2', '127', '192.168.1') pads the
        # missing octets with zeros. Without an explicit prefix it is a network
        # with the natural classful mask; with one ('0/2') the prefix stays.
        parts = addr.split(".")
        if len(parts) < 4 and all(p.isdigit() for p in parts):
            if not plen:
                plen = str(8 * len(parts))
            addr = ".".join(parts + ["0"] * (4 - len(parts)))
    try:
        if plen:
            net = ipaddress.ip_network(f"{addr}/{plen}", strict=False)
        else:
            net = ipaddress.ip_network(
                f"{addr}/32" if family == 4 else f"{addr}/128", strict=False)
        return str(net)
    except ValueError:
        return ""


def parse_scutil_dns(text: str) -> list[str]:
    """Nameservers of the first `scutil --dns` resolver block that has a usable
    one. Reuses the project's own parser (core/_net_posix) rather than
    retyping its rules."""
    from ._net_posix import parse_scutil_dns as _parse
    return _parse(text)


def parse_hardware_ports(text: str) -> dict[str, str]:
    """{device: hardware port} from `networksetup -listallhardwareports`
    ("Hardware Port: Wi-Fi" / "Device: en0")."""
    out: dict[str, str] = {}
    port = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Hardware Port:"):
            port = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("Device:"):
            device = stripped.split(":", 1)[1].strip()
            if device and port:
                out[device] = port
    return out


# -- Windows parser (one PowerShell call, JSON) --------------------------------

def parse_windows_json(text: str) -> dict:
    """The JSON object one PowerShell call returns: adapters, addresses,
    routes, dns. A wrapper that printed an error page instead yields {}."""
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


_WINDOWS_PS = """
$ErrorActionPreference = 'SilentlyContinue'
$adapters = @(Get-NetAdapter | ForEach-Object {
  @{ Name = $_.Name; InterfaceIndex = $_.ifIndex; Status = $_.Status;
     LinkSpeed = $_.LinkSpeed; InterfaceDescription = $_.InterfaceDescription }
})
$addresses = @(Get-NetIPAddress | ForEach-Object {
  @{ InterfaceIndex = $_.InterfaceIndex; IPAddress = $_.IPAddress;
     PrefixLength = $_.PrefixLength; AddressFamily = [string]$_.AddressFamily }
})
$routes = @(Get-NetRoute | ForEach-Object {
  @{ DestinationPrefix = $_.DestinationPrefix; NextHop = $_.NextHop;
     InterfaceIndex = $_.ifIndex; RouteMetric = [string]$_.RouteMetric;
     InterfaceAlias = $_.InterfaceAlias }
})
$dns = @(Get-DnsClientServerAddress | ForEach-Object {
  @{ InterfaceIndex = $_.InterfaceIndex; InterfaceAlias = $_.InterfaceAlias;
     ServerAddresses = @($_.ServerAddresses) }
})
@{ adapters = $adapters; addresses = $addresses; routes = $routes; dns = $dns } |
  ConvertTo-Json -Depth 5 -Compress
"""


def _windows_kind(status: str, description: str, name: str) -> str:
    if "loopback" in description.lower() or name == "Loopback":
        return "loopback"
    if "tunnel" in description.lower() or "wan miniport" in description.lower():
        return "vpn"
    lowered = description.lower()
    if "wi-fi" in lowered or "wireless" in lowered or "802.11" in lowered:
        return "wifi"
    if "ethernet" in lowered or "gb" in lowered or "nic" in lowered:
        return "ethernet"
    if "virtual" in lowered or "hyper" in lowered or "vmware" in lowered:
        return "virtual"
    return "other"


def _as_list(value) -> list:
    """ConvertTo-Json turns a one-item list into a bare object; accept both."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def parse_windows_snapshot(text: str) -> tuple[list[dict], list[dict], dict[str, list[str]]]:
    """(ifaces, routes, dns-by-alias) from the Windows JSON blob."""
    data = parse_windows_json(text)
    if not data:
        return [], [], {}
    adapters = {a.get("InterfaceIndex"): a for a in _as_list(data.get("adapters"))
                if isinstance(a, dict)}
    dns_by_alias: dict[str, list[str]] = {}
    for entry in _as_list(data.get("dns")):
        if not isinstance(entry, dict):
            continue
        alias = entry.get("InterfaceAlias") or ""
        servers = [s for s in _as_list(entry.get("ServerAddresses")) if s]
        if alias:
            dns_by_alias.setdefault(alias, []).extend(servers)
    addrs_by_index: dict[int, dict] = {}
    for addr in _as_list(data.get("addresses")):
        if not isinstance(addr, dict):
            continue
        index = addr.get("InterfaceIndex")
        family = str(addr.get("AddressFamily") or "")
        # [string]$_.AddressFamily prints "IPv4"/"IPv6"; the numeric form is
        # accepted too.
        if index is None or family not in ("2", "23", "IPv4", "IPv6"):
            continue
        slot = addrs_by_index.setdefault(index, {"ipv4": "", "ipv6": ""})
        key = "ipv4" if family in ("2", "IPv4") else "ipv6"
        if addr.get("IPAddress") and not slot[key]:
            slot[key] = addr["IPAddress"]
    ifaces: list[dict] = []
    for index, adapter in adapters.items():
        name = adapter.get("Name") or ""
        description = adapter.get("InterfaceDescription") or ""
        status = (adapter.get("Status") or "").lower()
        slot = addrs_by_index.get(index, {})
        ifaces.append({
            "name": name,
            "label": name,
            "kind": _windows_kind(status, description, name),
            "up": status == "up",
            "mtu": 0,
            "ipv4": slot.get("ipv4", ""),
            "ipv6": slot.get("ipv6", ""),
            "dns": dns_by_alias.get(name, []),
            "is_ours": name == TUN_NAME,
        })
    routes: list[dict] = []
    for route in _as_list(data.get("routes")):
        if not isinstance(route, dict):
            continue
        dest = route.get("DestinationPrefix") or ""
        if not dest:
            continue
        iface = route.get("InterfaceAlias") or ""
        metric = route.get("RouteMetric")
        try:
            metric_int = int(metric) if metric not in (None, "") else 0
        except (TypeError, ValueError):
            metric_int = 0
        routes.append({
            "dest": dest,
            "gateway": route.get("NextHop") or "",
            "iface": iface,
            "metric": metric_int,
        })
    return ifaces, routes, dns_by_alias


# -- the snapshot --------------------------------------------------------------

def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return proc.run(cmd, timeout=_TIMEOUT_S)


def snapshot() -> Snapshot:
    """The whole picture: interfaces, routes, the default interface, warnings
    and errors. A command that fails (non-zero, timeout, missing) leaves that
    part empty and adds a note to `errors`; it never raises."""
    errors: list[str] = []
    warnings: list[str] = []
    if IS_WIN:
        return _windows_snapshot(errors, warnings)
    if IS_MAC:
        return _macos_snapshot(errors, warnings)
    return _linux_snapshot(errors, warnings)


def _linux_snapshot(errors: list[str], warnings: list[str]) -> Snapshot:
    links = _text(["ip", "-j", "-d", "addr", "show"], errors)
    routes_v4 = _text(["ip", "-j", "route", "show", "table", "all"], errors)
    routes_v6 = _text(["ip", "-j", "-6", "route", "show", "table", "all"], errors)
    dns = _text(["resolvectl", "dns"], errors)
    parsed = parse_ip_addr(links)
    dns_by_name = parse_resolvectl_dns(dns)
    ifaces = [_linux_iface(row, dns_by_name) for row in parsed]
    kinds = {i.name: i.kind for i in ifaces}
    routes = _build_routes(parse_ip_route(routes_v4) + parse_ip_route(routes_v6),
                           kinds)
    default = _default_iface(routes, ifaces)
    return Snapshot(ifaces, routes, default, warnings, errors)


def _linux_iface(row: dict, dns_by_name: dict[str, list[str]]) -> Iface:
    return Iface(
        name=row["name"], label=row["name"], kind=row["kind"], up=row["up"],
        ipv4=row["ipv4"], ipv6=row["ipv6"], mtu=row["mtu"],
        dns=dns_by_name.get(row["name"], []), is_ours=row["name"] == TUN_NAME)


def _macos_snapshot(errors: list[str], warnings: list[str]) -> Snapshot:
    ifaces_text = _text(["ifconfig"], errors)
    routes_text = _text(["netstat", "-rn"], errors)
    dns_text = _text(["scutil", "--dns"], errors)
    ports_text = _text(["networksetup", "-listallhardwareports"], errors)
    parsed = parse_ifconfig(ifaces_text)
    ports = parse_hardware_ports(ports_text)
    scutil_dns = parse_scutil_dns(dns_text)
    ifaces = [_mac_iface(row, ports, scutil_dns) for row in parsed]
    kinds = {i.name: i.kind for i in ifaces}
    # The interface-scoped (I flag) routes are the system's per-utun defaults
    # and link-local rows: noise for this page. Skip them entirely.
    rows = [r for r in parse_netstat_routes(routes_text) if "I" not in r["flags"]]
    routes = _build_routes(rows, kinds)
    default = _default_iface(routes, ifaces)
    return Snapshot(ifaces, routes, default, warnings, errors)


def _mac_iface(row: dict, ports: dict[str, str], scutil_dns: list[str]) -> Iface:
    name = row["name"]
    label = ports.get(name, name)
    # scutil --dns is global on macOS; the uplink's resolvers are the ones to
    # show on the uplink interface.
    dns = scutil_dns if row["kind"] in ("wifi", "ethernet") else []
    return Iface(
        name=name, label=label, kind=row["kind"], up=row["up"],
        ipv4=row["ipv4"], ipv6=row["ipv6"], mtu=row["mtu"], dns=dns,
        is_ours=name in (TUN_NAME, _TUN_DEVICE))


def _windows_snapshot(errors: list[str], warnings: list[str]) -> Snapshot:
    text = _text_ps(_WINDOWS_PS, errors)
    ifaces_raw, routes_raw, _dns = parse_windows_snapshot(text)
    ifaces = [Iface(name=f["name"], label=f["label"], kind=f["kind"], up=f["up"],
                    ipv4=f["ipv4"], ipv6=f["ipv6"], mtu=f["mtu"], dns=f["dns"],
                    is_ours=f["is_ours"]) for f in ifaces_raw]
    kinds = {i.name: i.kind for i in ifaces}
    routes = _build_routes(routes_raw, kinds)
    default = _default_iface(routes, ifaces)
    return Snapshot(ifaces, routes, default, warnings, errors)


def _text(cmd: list[str], errors: list[str]) -> str:
    """Run a read-only command; a failure leaves the text empty and notes it."""
    try:
        result = _run(cmd)
    except (subprocess.TimeoutExpired, OSError) as exc:
        errors.append(f"{cmd[0]}: {exc}")
        return ""
    if result.returncode != 0:
        errors.append(f"{cmd[0]}: exit {result.returncode}")
        return ""
    return result.stdout


def _text_ps(script: str, errors: list[str]) -> str:
    try:
        result = proc.powershell(script, timeout=_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError) as exc:
        errors.append(f"powershell: {exc}")
        return ""
    if result.returncode != 0:
        errors.append(f"powershell: exit {result.returncode}")
        return ""
    return result.stdout


def _build_routes(rows: list[dict], kinds: dict[str, str] | None = None) -> list[Route]:
    """Assign an owner to every parsed route row. Duplicates (the same dest on
    two devices) are kept: they are the clash the page must warn about.

    `kinds` maps an interface name to its kind, so a route on a vpn-kind
    interface is another VPN's. A blackhole on one of our split prefixes, or any
    route in the Linux uplink table (KILLSWITCH_TABLE), is ours.
    """
    kinds = kinds or {}
    out: list[Route] = []
    for row in rows:
        dest = row["dest"]
        net = _as_network(dest)
        iface = row.get("iface", "")
        kind = kinds.get(iface, "")
        blocked = row.get("type") == "blackhole"
        owner = _owner_for(dest, iface, kind, row)
        out.append(Route(
            dest=dest if net is None else str(net),
            gateway=row.get("gateway", ""),
            iface=iface,
            metric=int(row.get("metric") or 0),
            owner=owner,
            blocked=blocked,
        ))
    return out


def _owner_for(dest: str, iface: str, kind: str, row: dict) -> str:
    """The owner rule of _build_routes: our device, then a blackhole on one of
    our split prefixes or any route in the Linux uplink table (KILLSWITCH_TABLE),
    then any vpn-kind interface, else the system."""
    if iface in (TUN_NAME, _TUN_DEVICE):
        return "sushtun"
    if str(row.get("table") or "") == str(KILLSWITCH_TABLE):
        return "sushtun"
    if row.get("type") == "blackhole":
        net = _as_network(dest)
        if net is not None and net in OUR_PREFIXES:
            return "sushtun"
    return owner_of(dest, iface, kind)


def default_route(routes: list[Route], ifaces: list[Iface]) -> Route | None:
    """The route carrying the default traffic, by longest-prefix match for a
    probe address (1.1.1.1); ties break by the lowest metric, so a kill-switch
    blackhole at a high metric never beats the real route beside it. A tunnel
    that covers the whole space with /1 or /2 routes wins over the physical /0
    even when the /0 sits on a lower metric. None when no route matches."""
    best: Route | None = None
    best_len = -1
    for route in routes:
        net = _as_network(route.dest)
        if net is None or net.version != 4 or route.iface in ("lo0", "lo", "1"):
            continue
        if not net.overlaps(ipaddress.ip_network("1.1.1.1/32")):
            continue
        if (net.prefixlen > best_len
                or (net.prefixlen == best_len
                    and (best is None or route.metric < best.metric))):
            best, best_len = route, net.prefixlen
    return best


def _default_iface(routes: list[Route], ifaces: list[Iface]) -> str:
    winner = default_route(routes, ifaces)
    return winner.iface if winner else ""


# -- conflicts -----------------------------------------------------------------

@dataclass
class Problem:
    """One clash between what a tunnel wants and what the system already has."""

    kind: str  # vpn-overlap | lan-overlap | second-default
    prefix: str  # the wanted CIDR that clashes
    iface: str  # the interface holding the clashing route
    detail: str = ""


def conflicts(snap: Snapshot, wanted: list[str]) -> list[Problem]:
    """Typed problems for the CIDRs a tunnel wants (kept for the lanes work).

    - second-default: the clashing route is a default owned by another VPN.
    - vpn-overlap: the wanted prefix overlaps another VPN's route.
    - lan-overlap: the wanted prefix overlaps the on-link prefix of an up
      physical interface, and the wanted prefix is not itself a default.

    A route sushTun owns never counts as a clash against itself. IPv4 is
    compared with IPv4 and IPv6 with IPv6 only. Each (kind, interface) is
    reported once.
    """
    problems: list[Problem] = []
    seen: set[tuple[str, str]] = set()
    lan = _lan_networks(snap)
    for raw in wanted:
        want = _as_network(raw)
        if want is None:
            continue
        is_default = want.prefixlen <= 2
        for route in snap.routes:
            have = _as_network(route.dest)
            if have is None or have.version != want.version:
                continue
            if not _overlaps(want, have):
                continue
            if route.owner == "sushtun":
                continue  # our own route, not a clash
            if route.owner == "vpn" and _is_default_or_half(route.dest):
                kind = "second-default"
            elif route.owner == "vpn":
                kind = "vpn-overlap"
            elif not is_default and _in_any(lan, want):
                kind = "lan-overlap"
            else:
                continue
            key = (kind, route.iface)
            if key in seen:
                continue
            seen.add(key)
            problems.append(Problem(kind, str(want), route.iface,
                                    _owner_word(route.owner)))
    return problems


def page_warnings(snap: Snapshot) -> list[Problem]:
    """What the Network page warns about on a normal machine: nothing.

    - second-default: a foreign vpn interface owns a default (/0 or halves).
    - lan-overlap: a foreign VPN's route overlaps the LAN.
    - vpn-overlap: two foreign VPNs carry the same prefix.
    """
    problems: list[Problem] = []
    lan = _lan_networks(snap)
    for route in snap.routes:
        if route.owner != "vpn":
            continue
        net = _as_network(route.dest)
        if net is None:
            continue
        if _is_default_or_half(route.dest):
            problems.append(Problem("second-default", str(net), route.iface,
                                    _owner_word(route.owner)))
        elif _in_any(lan, net):
            problems.append(Problem("lan-overlap", str(net), route.iface,
                                    _owner_word(route.owner)))
    # Two foreign VPNs carrying the same prefix.
    by_dest: dict[str, list[str]] = {}
    for route in snap.routes:
        if route.owner == "vpn":
            by_dest.setdefault(route.dest, []).append(route.iface)
    for dest, ifaces in by_dest.items():
        unique = list(dict.fromkeys(ifaces))
        if len(unique) > 1:
            problems.append(Problem("vpn-overlap", dest, unique[1],
                                    _owner_word("vpn")))
    return _dedupe(problems)


def _dedupe(problems: list[Problem]) -> list[Problem]:
    seen: set[tuple[str, str, str]] = set()
    out: list[Problem] = []
    for p in problems:
        key = (p.kind, p.prefix, p.iface)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _owner_word(owner: str) -> str:
    return {"vpn": "VPN", "sushtun": "sushTun", "system": "system"}.get(owner, owner)


def lan_networks(snap: Snapshot) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """The on-link prefixes of the machine's uplink: the subnets a new tunnel
    would reach over the same wire.

    An uplink is an up interface of kind wifi or ethernet, OR the interface
    holding the physical default route whatever its kind -- a bridge, a bond,
    a vlan, a veth. One real machine was on 172.17.0.0/16 through a veth
    of kind "virtual", and a lane asking for that range was accepted without
    a word. A VPN's interface and ours are never the uplink: a tunnel carries
    what it is given, it is not the wire.
    """
    uplink = {i.name for i in snap.ifaces
              if i.up and i.kind in ("wifi", "ethernet")}
    default = default_route(snap.routes, snap.ifaces)
    if default is not None and default.owner == "system":
        uplink.add(default.iface)
    out: list = []
    for route in snap.routes:
        if route.iface not in uplink:
            continue
        # On-link: no gateway, or a link-local one (link#N on macOS).
        if route.gateway and not route.gateway.startswith("link#"):
            continue
        net = _as_network(route.dest)
        if net is None or not net.is_private:
            continue
        if net.prefixlen < 8:
            continue
        out.append(net)
    return out


# The old private name, for anything that still calls it.
_lan_networks = lan_networks


def _overlaps(a, b) -> bool:
    return a.overlaps(b)


def _in_any(lan: list, want) -> bool:
    return any(want.overlaps(net) for net in lan)
