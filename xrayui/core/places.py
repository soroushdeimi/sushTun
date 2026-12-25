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
import re
import socket
import subprocess
import sys
import time
from dataclasses import dataclass

from . import proc
from ._net_common import Interface

KINDS = ("home", "work", "public")
# Per-command read timeout (seconds) for the small system tools. The whole
# read stays under 2 s on a machine that answers.
_TIMEOUT_S = 2.0
# ...and a PowerShell start of its own, which can take longer than that on a
# cold machine. This runs off the UI thread, so it may wait.
_PS_TIMEOUT_S = 8.0
# How many "not now" answers are kept: a network the user declined is not
# asked about again, but a list that grows forever would ask again one day.
_MAX_SKIPPED = 50
# What macOS prints instead of the Wi-Fi name when the location permission is
# missing. It is a value, not a name, so it reads as no name at all.
_REDACTED = "<redacted>"
# The wait after the one UDP packet that makes the system resolve the
# gateway (seconds), and the port that packet is sent to: discard, so nobody
# has to be listening.
_ARP_WAIT_S = 0.3
_DISCARD_PORT = 9
# macOS hides the neighbour table from a program without the Local Network
# permission, so `scutil`'s service dictionary is read instead of poking it.
IS_MAC = sys.platform == "darwin"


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
    per group. Anything else is "" so the caller can treat it as unknown.

    Groups are split on ":" or "-" and each is padded, because macOS prints
    them without the leading zero ("0:1c:42:0:0:8") and Windows prints them
    with dashes: the same router must give the same fingerprint either way."""
    text = (mac or "").strip()
    groups = [g for g in re.split(r"[:\-]", text) if g] if re.search(r"[:\-]", text) else []
    if groups:
        if len(groups) == 6 and all(re.fullmatch(r"[0-9a-fA-F]{1,2}", g) for g in groups):
            return ":".join(g.lower().zfill(2) for g in groups)
        return ""
    # One unbroken run of twelve hex digits, which is also a valid shape.
    return f"{text.lower()[:2]}:" + ":".join(text.lower()[i:i + 2]
                                            for i in range(2, 12, 2)) \
        if re.fullmatch(r"[0-9a-fA-F]{12}", text) else ""


def _normalise_ssid(ssid: str) -> str:
    """The Wi-Fi name as one shape: trimmed, and macOS' hidden-name marker
    read as no name at all. Case is kept -- two networks may differ in it."""
    text = (ssid or "").strip()
    return "" if text == _REDACTED else text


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
                   _mac_neighbor_mac(iface.gateway, iface.alias), iface.alias)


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


def _mac_neighbor_mac(gateway: str, iface: str = "") -> str:
    """The gateway's own MAC.

    macOS hides the neighbour table from a program without the Local Network
    permission, so `arp` comes back empty there however many entries the
    terminal sees; `scutil`'s service dictionary carries the same address
    with no permission at all, and that is the first choice. `arp` is the
    second, on every system.

    macOS' `arp` answers either way: `arp -an` for the whole table
    ("? (192.168.1.1) at aa:bb:cc:dd:ee:ff on en0 ifscope [ethernet]") or
    `arp -n <address>` for one entry ("192.168.1.1 (192.168.1.1) at
    aa:bb:cc:dd:ee:ff on en0"). A missing entry is the words "-- no entry",
    which is not a MAC. Both forms carry the MAC after the word "at".

    On Linux and Windows the table is simply still empty right after joining
    a network, and that is exactly when the place is needed: one UDP packet
    to the gateway's discard port (9) makes the system resolve it, then a
    short wait and one more read. macOS never pokes: a socket there could
    open the permission question."""
    if IS_MAC:
        return _scutil_mac(gateway, iface) or _arp_mac(gateway)
    mac = _arp_mac(gateway)
    if mac or not gateway:
        return mac
    _poke(gateway)
    time.sleep(_ARP_WAIT_S)
    return _arp_mac(gateway)


def _arp_mac(gateway: str) -> str:
    out = _text(["arp", "-an"]) or _text(["arp", "-n", gateway])
    # The address is compared as the parenthesised token, so the gateway
    # 192.168.1.1 is not matched by a neighbour at 192.168.1.10.
    for line in out.splitlines():
        parts = line.split()
        if "at" not in parts:
            continue
        at = parts.index("at")
        if at + 1 < len(parts) and f"({gateway})" in line:
            return parts[at + 1]
    return ""


def _poke(gateway: str) -> None:
    """One UDP byte at the gateway's discard port: no answer is expected, the
    point is only to make the system learn where the gateway is."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(_ARP_WAIT_S)
            sock.connect((gateway, _DISCARD_PORT))
            sock.send(b"\0")
    except OSError:
        pass  # a gateway that will not answer is still a gateway


# The list call, then every `show`, all in ONE scutil script on stdin: a
# machine with six services costs one process, not seven.
_LIST_SCRIPT = "list State:/Network/Service/.*/IPv4"


def _scutil_script(keys: list[str]) -> str:
    """The whole read as one scutil script: the list call, then every show."""
    return "\n".join([_LIST_SCRIPT, *(f"show {key}" for key in keys)])


def _scutil_mac(gateway: str, iface: str) -> str:
    """The gateway's MAC from scutil's service dictionary, which needs no
    permission at all -- the neighbour table itself is hidden from a program
    without the Local Network permission.

    The block whose InterfaceName is the physical interface carries
    ARPResolvedIPAddress and ARPResolvedHardwareAddress; the address must be
    the gateway itself, because another service (a utun) resolves a different
    one. Two scutil calls happen: the first to name the services, the second
    to show all of them at once."""
    keys = _scutil_keys()
    if not keys:
        return ""
    for block in _scutil_blocks(_scutil(_scutil_script(keys))):
        if block.get("InterfaceName") != iface:
            continue
        if block.get("ARPResolvedIPAddress") != gateway:
            continue
        return block.get("ARPResolvedHardwareAddress", "")
    return ""


def _scutil_blocks(text: str) -> list[dict]:
    """The top-level dictionaries of scutil's output as {key: value}.

    A nested "<array> {" or "<dictionary> {" opens on a line that also holds
    a key, so the depth counter counts every opening brace and reads only the
    lines at one level of the outer dictionary -- where InterfaceName and the
    two ARPResolved keys sit."""
    blocks: list[dict] = []
    current: dict[str, str] | None = None
    depth = 0
    for line in text.splitlines():
        stripped = line.strip()
        opens = stripped.count("{")
        closes = stripped.count("}")
        if opens and depth == 0:
            current = {}
        if current is not None and depth == 1 and " : " in stripped \
                and not stripped.endswith(("{",)):
            key, _, value = stripped.partition(" : ")
            if value.strip():
                current[key.strip()] = value.strip()
        depth += opens - closes
        if depth <= 0 and current is not None:
            blocks.append(current)
            current = None
            depth = 0
    return blocks


def _scutil_keys() -> list[str]:
    """The service keys of `list State:/Network/Service/.*/IPv4`, which scutil
    prints as "  subKey [0] = State:/Network/Service/<uuid>/IPv4"."""
    out = _scutil("list State:/Network/Service/.*/IPv4")
    keys = []
    for line in out.splitlines():
        _, sep, value = line.strip().partition(" = ")
        if sep and value.strip().startswith("State:/Network/Service/"):
            keys.append(value.strip())
    return keys


def _scutil(script: str) -> str:
    """One scutil call with the whole script on stdin."""
    try:
        result = proc.run(["scutil"], timeout=_TIMEOUT_S, stdin=script + "\n")
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return result.stdout if result.returncode == 0 else ""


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
        result = proc.powershell(_WINDOWS_PS, env=env, timeout=_PS_TIMEOUT_S)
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
        result = proc.powershell(_ADAPTERS_PS, timeout=_PS_TIMEOUT_S)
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


def _linux_ssid(_iface: str) -> str:
    """The joined Wi-Fi name: `iwgetid` first, then NetworkManager, whose
    active row is the one that starts with "yes:". A name may itself contain
    an escaped colon ("\\:"), so only the first colon splits the row. Both
    tools are read-only and both are absent on a wired-only machine, which
    gives ""."""
    out = _text(["iwgetid", "-r"])
    if out.strip():
        return out.strip()
    for line in _text(["nmcli", "-t", "-f", "DEVICE,STATE,SSID", "device", "wifi"]).splitlines():
        device, _, rest = line.partition(":")
        state, _, ssid = rest.partition(":")
        if state.strip() == "connected" and ssid.strip():
            return ssid.strip().replace("\\:", ":")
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
    """A short hash of the gateway MAC, or None when there is none (a phone
    hotspot may have none): then the place is unknown.

    The MAC alone is the identity. macOS hands the Wi-Fi name over sometimes
    and hides it ("<redacted>") other times, so hashing the name too would
    give the same home two fingerprints; the name is only a suggestion for
    the place's name. Neither is ever logged."""
    if net is None:
        return None
    mac = _normalise_mac(net.gateway_mac)
    if not mac:
        return None
    return hashlib.sha256(mac.encode("utf-8")).hexdigest()[:16]


def _networks_of(item) -> list:
    """One item's networks as a list. "networks" is a list of fingerprints;
    a string there is one long fingerprint, not a set to search inside."""
    value = item.get("networks") if isinstance(item, dict) else None
    return value if isinstance(value, list) else []


def match(items, fp: str | None) -> dict | None:
    """The place that knows `fp`, or None. Broken items from a hand-edited
    settings file are skipped, not raised on."""
    if not fp or not isinstance(items, list):
        return None
    for item in items:
        if fp in _networks_of(item):
            return item
    return None


def by_id(items, place_id: str) -> dict | None:
    """The place with that id, or None. O(places)."""
    if not place_id or not isinstance(items, list):
        return None
    return next((item for item in items if isinstance(item, dict)
                 and str(item.get("id")) == place_id), None)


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


def remember(items, fp: str | None, name: str, kind: str,
             place_id: str | None = None) -> list[dict]:
    """A new list with *fp* known as a place.

    With *place_id* the network joins that existing place and nothing else in
    it changes -- its name, its kind and the user's own switches stay. Without
    one a new place is added, and a network belongs to one place only: it
    leaves whichever place held it before, and only that network does, so a
    place holding other networks keeps them and its switches."""
    kept = [item for item in (items or []) if isinstance(item, dict)]
    if not fp:
        return kept
    target = str(place_id) if place_id is not None else ""
    out: list[dict] = []
    joined = False
    for item in kept:
        if target and str(item.get("id")) == target:
            # Joining: only the networks list grows, nothing else changes.
            joined = True
            networks = _networks_of(item)
            out.append(item if fp in networks else {**item, "networks": [*networks, fp]})
            continue
        # A network belongs to one place only: it leaves whichever place held
        # it, and only that network does. A place left with no network at all
        # STAYS, with its name, its server and its switches -- the user gave
        # it a name and chose what happens there.
        held = _networks_of(item)
        networks = [f for f in held if f != fp]
        out.append(item if len(networks) == len(held) else {**item, "networks": networks})
    if joined:
        return out
    return [*out, _new_place(fp, name, kind, out)]


def _new_place(fp: str, name: str, kind: str, kept: list[dict]) -> dict:
    """A new place item. Its id only has to be unique among the places; the
    highest one in use plus one keeps it stable after a Forget."""
    used = [int(item["id"]) for item in kept if str(item.get("id", "")).isdigit()]
    return {"id": str((max(used) + 1) if used else 1), "name": name, "kind": kind,
            "networks": [fp], **defaults(kind)}


def forget(items, place_id) -> list[dict]:
    """A new list without the place *place_id*. The others keep their ids."""
    return [item for item in (items or []) if isinstance(item, dict)
            and str(item.get("id")) != str(place_id)]


def _skipped(settings: dict) -> list[str]:
    value = (settings or {}).get("places_skipped")
    return [s for s in value if isinstance(s, str)] if isinstance(value, list) else []


def decide(prev_fp: str | None, fp: str | None, settings: dict,
           connected: bool) -> str:
    """What to do about the network in *fp*: "none", "ask" or "apply".

    "none" when there is nothing to decide -- no network, nothing changed, or
    the user already answered "not now" for it. "ask" for a network this
    computer has never seen. "apply" for a known one, connected or not: a
    cafe must connect by itself, which is exactly the case where nothing is
    connected yet."""
    if not fp or fp == prev_fp:
        return "none"
    if match((settings or {}).get("places"), fp):
        return "apply"  # added by hand after a "not now" counts too
    return "none" if fp in _skipped(settings) else "ask"


def mark_skipped(items: list[str], fp: str | None) -> list[str]:
    """A new "not now" list with *fp* added, newest first, at most 50."""
    if not fp:
        return list(items or [])
    kept = [s for s in (items or []) if s != fp]
    return [fp, *kept][:_MAX_SKIPPED]
