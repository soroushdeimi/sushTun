"""Places: what a network means to this person (home, work, a cafe).

A place remembers one network and what should happen there: which server to
use, and whether to connect by itself, block the internet when the tunnel
drops, or put the OS firewall on. Nothing here renders a config; the connect
path asks `effective()` for the settings the place adds, and everything else
about a connection stays exactly as the user set it.

Pure functions plus a settings shape -- no Qt, no commands. The system read
that finds the current network lives in `current()` below.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from dataclasses import dataclass

from . import proc
from ._net_common import Interface

KINDS = ("home", "work", "public")
# Per-command read timeout (seconds). The whole read must stay under 2 s.
_TIMEOUT_S = 2.0
# How many "not now" answers are kept: a network the user declined is not
# asked about again, but a list that grows forever would ask again one day.
_MAX_SKIPPED = 50


@dataclass
class Network:
    """The physical network right now. `kind` is wifi | wired | other, and
    `ssid` is "" when the system hides the Wi-Fi name from apps."""

    kind: str
    ssid: str
    gateway_mac: str
    iface: str


def _normalise_mac(mac: str) -> str:
    """A gateway MAC in one shape: lowercase, colon-separated, two hex digits
    per group. Anything else is "" so the caller can treat it as unknown."""
    digits = "".join(c for c in (mac or "").lower() if c in "0123456789abcdef")
    if len(digits) != 12:
        return ""
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2))


def _normalise_ssid(ssid: str) -> str:
    """The Wi-Fi name as one shape: trimmed. Case is kept -- two networks may
    differ only in it."""
    return (ssid or "").strip()


def current() -> Network | None:
    """The PHYSICAL network right now, also while the tunnel holds the default
    route. Never raises, and never slower than _TIMEOUT_S per command.

    macOS: the gateway from the project's own detect path, its MAC from the
    neighbor table; the system hides the Wi-Fi name from apps without the
    location permission, so ssid "" is normal. Windows: Get-NetNeighbor and
    the connection profile name in one PowerShell call. Linux: `ip neigh`,
    and the name from nmcli or iw when they are there.
    """
    try:
        read = {"darwin": _current_mac, "win32": _current_windows}.get(
            sys.platform, _current_linux)
        return read()
    except Exception:  # a missing tool or a wedged helper: the place is unknown
        return None


def _text(cmd: list[str]) -> str:
    """A read-only command's output, whatever its exit code: macOS' `arp`
    prints what it found on stdout and still exits 1 for a missing entry.
    A timeout or a missing tool gives "" instead."""
    try:
        return proc.run(cmd, timeout=_TIMEOUT_S).stdout
    except (subprocess.TimeoutExpired, OSError):
        return ""


def _current_mac() -> Network | None:
    iface = _mac_detect()
    if iface is None:
        return None
    return Network(_mac_kind(iface.alias), _mac_ssid(iface.alias),
                   _mac_neighbor_mac(iface.gateway), iface.alias)


def _mac_detect() -> Interface | None:
    from ._net_posix import detect_interface

    return detect_interface()


def _mac_kind(iface: str) -> str:
    """wifi | wired | other. netview already reads the hardware-port table and
    knows which card is Wi-Fi; the place only needs it to say "Wi-Fi" or
    "cable" in a sentence, so a table it cannot read gives "other"."""
    from .netview import snapshot

    for entry in snapshot().ifaces:
        if entry.name == iface:
            return "wifi" if entry.kind == "wifi" else "wired"
    return "other"


def _mac_ssid(iface: str) -> str:
    """The joined Wi-Fi name, from the same summary the system's own Wi-Fi
    menu reads. It hides the name from an app without the location
    permission, so "" is a normal answer, not a failure."""
    out = _text(["ipconfig", "getsummary", iface])
    for line in out.splitlines():
        key, _, value = line.strip().partition(":")
        if key.strip() == "SSID" and value.strip():
            return value.strip()
    return ""


def _mac_neighbor_mac(gateway: str) -> str:
    """The gateway's own MAC, from the neighbor table.

    macOS' `arp` answers either way: `arp -an` for the whole table
    ("? (192.168.1.1) at aa:bb:cc:dd:ee:ff on en0 ifscope [ethernet]") or
    `arp -n <address>` for one entry ("192.168.1.1 (192.168.1.1) at
    aa:bb:cc:dd:ee:ff on en0"). A missing entry is the words "-- no entry",
    which is not a MAC. Both forms carry the MAC after the word "at"."""
    out = _text(["arp", "-an"]) or _text(["arp", "-n", gateway])
    for line in out.splitlines():
        parts = line.split()
        if "at" not in parts:
            continue
        at = parts.index("at")
        if at + 1 < len(parts) and (not gateway or gateway in line):
            return parts[at + 1]
    return ""


_WINDOWS_PS = """
$iface = $env:IFACE
$mac = ''
$gw = (Get-NetRoute -InterfaceAlias $iface -DestinationPrefix '0.0.0.0/0' `
        -ErrorAction SilentlyContinue | Sort-Object RouteMetric |
        Select-Object -First 1).NextHop
if ($gw) {
  $n = Get-NetNeighbor -InterfaceAlias $iface -IPAddress $gw -ErrorAction SilentlyContinue |
        Select-Object -First 1
  if ($n) { $mac = $n.LinkLayerAddress }
}
$profile = (Get-NetConnectionProfile -InterfaceAlias $iface -ErrorAction SilentlyContinue |
            Select-Object -First 1).Name
'{0}|{1}|{2}' -f $mac, $profile, $iface
"""


def _current_windows() -> Network | None:
    """Get-NetNeighbor and the connection profile name in ONE PowerShell
    call, as the task asks. The profile name is Windows' own name for the
    network ("Home", "Cafe"), which is the Wi-Fi name here."""
    iface = _windows_alias()
    if not iface:
        return None
    env = {"IFACE": iface}
    try:
        result = proc.powershell(_WINDOWS_PS, env=env, timeout=_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    mac, _, rest = result.stdout.partition("|")
    ssid, _, name = rest.partition("|")
    return Network(_windows_kind(name.strip()), ssid.strip(), mac.strip(),
                   name.strip() or iface)


def _windows_alias() -> str:
    from .network import detect_interface

    iface = detect_interface()
    return iface.alias if iface else ""


def _windows_kind(profile: str) -> str:
    # The connection profile name says nothing about the cable or the radio,
    # so the kind comes from the adapter's own description instead.
    from .netview import _windows_kind as kind_of

    for name, description in _windows_adapters():
        if name == profile:
            return "wifi" if kind_of("up", description, name) == "wifi" else "wired"
    return "other"


def _windows_adapters() -> list[tuple[str, str]]:
    """(adapter name, description) from one PowerShell call. NOT VERIFIED:
    no Windows machine to run Get-NetAdapter on, so the text is reasoned
    from the cmdlet's own documented properties."""
    try:
        result = proc.powershell(_ADAPTERS_PS, timeout=_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError):
        return []
    if result.returncode != 0:
        return []
    return [tuple(line.split("|", 1)) for line in result.stdout.splitlines()
            if "|" in line]


_ADAPTERS_PS = """
Get-NetAdapter -ErrorAction SilentlyContinue | ForEach-Object {
  '{0}|{1}' -f $_.Name, $_.InterfaceDescription
}
"""


def _current_linux() -> Network | None:
    iface = _linux_detect()
    if iface is None:
        return None
    return Network(_linux_kind(iface.alias), _linux_ssid(iface.alias),
                   _linux_neighbor_mac(iface.gateway, iface.alias), iface.alias)


def _linux_detect() -> Interface | None:
    from ._net_posix import detect_interface

    return detect_interface()


def _linux_kind(iface: str) -> str:
    from .netview import snapshot

    for entry in snapshot().ifaces:
        if entry.name == iface:
            return "wifi" if entry.kind == "wifi" else "wired"
    return "other"


def netview_iface(name: str, label: str, kind: str):
    """A netview.Iface for a test's fake snapshot: the only place the read
    needs one, so the tests do not import netview to build it."""
    from .netview import Iface

    return Iface(name=name, label=label, kind=kind, up=True, ipv4="", ipv6="",
                 mtu=0, dns=[], is_ours=False)


def _linux_ssid(iface: str) -> str:
    """The joined Wi-Fi name: NetworkManager's own answer first, then
    `iwgetid` when there is no NetworkManager. Both are read-only, and both
    are absent on a wired-only machine, which gives ""."""
    for cmd in (["iwgetid", "-r"], ["nmcli", "-t", "-f", "ACTIVE,SSIF", "device", "wifi"]):
        for line in _text(cmd).splitlines():
            value = line.rpartition(":")[2].strip() if cmd[0] == "nmcli" else line.strip()
            if value:
                return value
    return ""


def _linux_neighbor_mac(gateway: str, iface: str) -> str:
    """The gateway's MAC from `ip neigh`, whose line reads
    "192.168.1.1 dev wlp2s0 lladdr aa:bb:cc:dd:ee:ff REACHABLE". A neighbor
    with no address yet ("incomplete", "failed") has no lladdr to read."""
    for line in _text(["ip", "neigh"]).splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0] == gateway and "lladdr" in parts:
            at = parts.index("lladdr")
            if at + 1 < len(parts):
                return parts[at + 1]
    return ""


def fingerprint(net: Network | None) -> str | None:
    """A short hash of the network's own identity, or None when it has no
    gateway MAC (a phone hotspot often has none): then the place is unknown.
    The MAC and the Wi-Fi name are never logged, only hashed."""
    if net is None:
        return None
    mac = _normalise_mac(net.gateway_mac)
    if not mac:
        return None
    ssid = _normalise_ssid(net.ssid)
    text = mac if not ssid else f"{mac}|{ssid}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def match(items, fp: str | None) -> dict | None:
    """The place that knows `fp`, or None. Broken items from a hand-edited
    settings file are skipped, not raised on."""
    if not fp or not isinstance(items, list):
        return None
    for item in items:
        if isinstance(item, dict) and fp in (item.get("networks") or []):
            return item
    return None


def _flag(settings: dict, section: str) -> bool:
    """The user's own setting for one protection (killswitch / firewall)."""
    value = (settings or {}).get(section)
    return isinstance(value, dict) and value.get("enabled") is True


def defaults(kind: str) -> dict:
    """What a new place of *kind* starts with. Public means "connect by
    itself, and block the internet if the tunnel drops"; the others turn
    nothing on."""
    base = {"auto_connect": False, "killswitch": False, "firewall": False}
    if kind == "public":
        base["auto_connect"] = True
        base["killswitch"] = True
    return base


def effective(settings: dict, place: dict | None) -> dict:
    """A NEW settings dict: the place's own choices over the user's. The
    input is never touched.

    SAFETY RULE: a place can only add protection. A switch the place turns on
    is on; a switch the place leaves off keeps whatever the user chose, so a
    stranger's router pretending to be home can never turn a protection off.
    """
    out = {**(settings or {})}
    if not isinstance(place, dict):
        return out
    killswitch = _flag(settings, "killswitch") or place.get("killswitch") is True
    firewall = _flag(settings, "firewall") or place.get("firewall") is True
    out["killswitch"] = {**(out.get("killswitch") or {}), "enabled": killswitch}
    out["firewall"] = {**(out.get("firewall") or {}), "enabled": firewall}
    if place.get("auto_connect") is True:
        startup = {**(out.get("startup") or {}), "auto_connect": True}
        out["startup"] = startup
    uid = place.get("profile_uid")
    if isinstance(uid, str) and uid:
        out["place_server"] = uid
    return out


def remember(items, fp: str | None, name: str, kind: str) -> list[dict]:
    """A new list with *fp* known as the place *name*/*kind*. A network
    belongs to one place only: it leaves whichever place held it before."""
    kept = [item for item in (items or [])
            if not (isinstance(item, dict) and fp and fp in (item.get("networks") or []))]
    if not fp:
        return kept
    # A place id only has to be unique among the places; the highest one in
    # use plus one keeps it stable after a Forget.
    used = [int(item["id"]) for item in kept if str(item.get("id", "")).isdigit()]
    new = {"id": str((max(used) + 1) if used else 1), "name": name, "kind": kind,
           "networks": [fp], **defaults(kind)}
    return [*kept, new]


def forget(items, place_id) -> list[dict]:
    """A new list without the place *place_id*. The others keep their ids."""
    return [item for item in (items or [])
            if not (isinstance(item, dict) and str(item.get("id")) == str(place_id))]


def _skipped(settings: dict) -> list[str]:
    value = (settings or {}).get("places_skipped")
    return [s for s in value if isinstance(s, str)] if isinstance(value, list) else []


def decide(prev_fp: str | None, fp: str | None, settings: dict,
           connected: bool) -> str:
    """What to do about the network in *fp*: "none", "ask" or "apply".

    "none" when there is nothing to decide -- no network, nothing changed, or
    the user already answered "not now" for it. "ask" for a network this
    computer has never seen. "apply" for a known one, which only matters
    while connected: a place's server and switches are what a new connect
    uses."""
    if not fp or fp == prev_fp:
        return "none"
    if fp in _skipped(settings):
        return "none"
    known = match((settings or {}).get("places"), fp) is not None
    if known:
        return "apply" if connected else "none"
    return "ask"


def mark_skipped(items: list[str], fp: str | None) -> list[str]:
    """A new "not now" list with *fp* added, newest first, at most 50."""
    if not fp:
        return list(items or [])
    kept = [s for s in (items or []) if s != fp]
    return [fp, *kept][:_MAX_SKIPPED]
