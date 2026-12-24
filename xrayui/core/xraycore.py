"""Which Xray core a config needs: the bundled new one, or the legacy one.

Since v26.7.11 Xray refuses a VLESS without TLS/REALITY/VLESS encryption, a
Trojan without TLS, and a Shadowsocks method of "none" whenever the server
address is not a private IP. Many users have such servers, so the older core
(v26.3.27, bundled as legacy/xray) stays for exactly those configs.
"""
from __future__ import annotations

import ipaddress
import json
from pathlib import Path

from .. import paths

# A plaintext value: empty, "none", or the key missing entirely.
_PLAINTEXT = ("", "none")

# The addresses Xray itself calls private: ipaddress.is_private is wider
# (198.18.0.0/15, 198.51.100.0/24, 192.0.0.0/24, 240.0.0.0/4, 2001:db8::/32)
# and the new core refuses plaintext there, so the choice must be narrow.
# Everything else goes to the legacy core, which accepts every plaintext
# address, so a too-narrow list is always safe.
_PRIVATE_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("::1/128"),
)


def _private(address) -> bool:
    """True when the server address is one of Xray's own private networks.
    A hostname is not an IP literal and counts as public."""
    try:
        ip = ipaddress.ip_address(str(address).strip("[]"))
    except ValueError:
        return False
    return any(ip in net for net in _PRIVATE_NETS)


def _plaintext_vless(out: dict) -> bool:
    settings = out.get("settings")
    if not isinstance(settings, dict):
        return False
    stream = out.get("streamSettings")
    security = stream.get("security") if isinstance(stream, dict) else None
    if security not in (None, "none", ""):
        return False
    vnext = settings.get("vnext")
    if isinstance(vnext, list):
        for server in vnext:
            if not isinstance(server, dict):
                continue
            users = server.get("users")
            if not isinstance(users, list):
                return True  # no user list: nothing carries an encryption
            # True when ANY user is plaintext: the core refuses the whole
            # outbound if one of them is.
            for user in users:
                enc = user.get("encryption") if isinstance(user, dict) else None
                # A missing key counts as plaintext: both cores demand an
                # explicit value, and neither can tell "" from absent.
                if enc is None or enc in _PLAINTEXT:
                    return True
        return False
    # Flat settings ({"address", "port", "users"}): no vnext wrapper.
    users = settings.get("users")
    if isinstance(users, list):
        for user in users:
            enc = user.get("encryption") if isinstance(user, dict) else None
            if enc is None or enc in _PLAINTEXT:
                return True
        return False
    return False


def _needs(out: dict) -> bool:
    protocol = (out.get("protocol") or "").lower()
    if protocol == "vless":
        return _plaintext_vless(out)
    if protocol == "trojan":
        stream = out.get("streamSettings")
        security = stream.get("security") if isinstance(stream, dict) else None
        return security in (None, "none", "") and _has_server(out)
    if protocol == "shadowsocks":
        settings = out.get("settings")
        servers = settings.get("servers") if isinstance(settings, dict) else None
        if not isinstance(servers, list):
            return False
        for server in servers:
            if not isinstance(server, dict):
                continue
            method = (server.get("method") or "").lower()
            if method in ("none", "plain"):
                return True
        return False
    return False


def _has_server(out: dict) -> bool:
    """Whether the outbound carries a settings entry that looks like a
    server (a vnext/servers list with an object, or a flat address)."""
    settings = out.get("settings")
    if not isinstance(settings, dict):
        return False
    for key in ("vnext", "servers"):
        rows = settings.get(key)
        if isinstance(rows, list) and any(isinstance(r, dict) for r in rows):
            return True
    return bool(settings.get("address"))


def _address_of(out: dict):
    """The server address an outbound dials, or None."""
    settings = out.get("settings")
    if not isinstance(settings, dict):
        return None
    for key in ("vnext", "servers"):
        rows = settings.get(key)
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and row.get("address"):
                    return row["address"]
    return settings.get("address")


def needs_legacy(cfg: dict) -> bool:
    """True when any outbound in `cfg` the main core would refuse and the
    server address is not a private IP literal. Never raises: a malformed
    config simply reads as "does not need legacy"."""
    if not isinstance(cfg, dict):
        return False
    return any(needs_legacy_out(out) for out in cfg.get("outbounds") or []
               if isinstance(out, dict))


def needs_legacy_out(out: dict) -> bool:
    """Whether the newer core refuses this one outbound (a plaintext server
    on a public address). Used to split extras from the main server."""
    return isinstance(out, dict) and _needs(out) and not _private(_address_of(out))


def legacy_reason(out: dict) -> str | None:
    """Why the newer core refuses this one outbound, in the words the app
    shows, or None. The caller names the server; this names the setting."""
    if not needs_legacy_out(out):
        return None
    protocol = (out.get("protocol") or "").lower()
    if protocol == "trojan":
        return "has no TLS"
    # VLESS without encryption and Shadowsocks "none" read the same to the user.
    return "has no encryption"


def _has_masque(cfg: dict) -> bool:
    """Whether any outbound is a MASQUE one. The legacy core has no masque
    transport at all, so a config carrying one stays on the main core and
    shows the core's own error for the rest."""
    outbounds = cfg.get("outbounds") if isinstance(cfg, dict) else None
    if not isinstance(outbounds, list):
        return False
    return any(isinstance(o, dict) and (o.get("protocol") or "").lower() == "masque"
               for o in outbounds)


def runs_on_legacy(cfg: dict) -> bool:
    """Which core the finished config really runs on: the older one when it
    needs it, its binary is there and nothing in it the older core cannot.
    Never asks the filesystem -- binary_for() is the caller that does."""
    return (not _has_masque(cfg) and needs_legacy(cfg)
            and paths.legacy_xray_exe().exists())


def binary_for(cfg: dict) -> Path:
    """The core this config runs on: the legacy one when it needs it, the
    legacy binary is actually there, and nothing in the config the legacy
    core cannot run. Otherwise the main core."""
    if not runs_on_legacy(cfg):
        return paths.xray_exe()
    return paths.legacy_xray_exe()


def binary_for_file(path: Path) -> Path:
    """The core for a config file on disk. Any read/parse error falls back to
    the main core."""
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return paths.xray_exe()
    return binary_for(cfg)
