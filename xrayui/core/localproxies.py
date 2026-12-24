"""Local proxy on a port: one loopback port per server, SOCKS5 and HTTP together.

Off by default (an empty list). Each item is a port plus the server it belongs
to, and while connected it gets one inbound on 127.0.0.1 that speaks both: a
SOCKS inbound reads the first byte and hands anything that is not SOCKS4/5 to
its own built-in HTTP proxy (proxy/socks/server.go, Process ->
httpServer.ProcessWithFirstbyte, in both bundled cores). No password: the port
never leaves this machine.

Each item stands on its own: a bad, duplicate or busy port, or a deleted server,
drops only that item, with a warning. Nothing here may stop the main connection.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import exits, xraycore
from .profiles import Profile

# Where the dialog starts looking for a free port.
FIRST_PORT = 10820
INBOUND_TAG = "local-proxy"


@dataclass
class LocalProxy:
    port: int
    profile: Profile


def outbound_tag(profile: Profile) -> str:
    return f"local-{profile.uid}"


def socks_url(port: int) -> str:
    return f"socks5://127.0.0.1:{port}"


def http_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def first_free_port(taken) -> int:
    """The first port from FIRST_PORT that nothing else in the config holds."""
    port = FIRST_PORT
    while port in taken:
        port += 1
    return port


def taken_ports(core_cfg: dict | None, exits_cfg: dict | None,
                forward_ports: list[int] | None = None) -> set[int]:
    """Every port already spoken for: sushTun's own, the multi-exit port and
    every port forward's."""
    taken = exits.reserved_ports(core_cfg or {})
    if (exits_cfg or {}).get("enabled") is True and isinstance((exits_cfg or {}).get("port"), int):
        taken.add(exits_cfg["port"])
    taken.update(forward_ports or [])
    return taken


def item_problem(item, taken: set[int]) -> str | None:
    """Why one local proxy can't be used, or None. `taken` holds the ports
    already in use by sushTun and by the items before this one."""
    if not isinstance(item, dict):
        return "not a local proxy"
    port = item.get("port")
    if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
        return "the port must be between 1024 and 65535"
    if port in taken:
        return f"port {port} is already used by sushTun"
    if not item.get("profile_uid"):
        return "choose the server this port belongs to"
    return None


def prepare(items, get_profile, taken: set[int] | None = None,
            ) -> tuple[list[LocalProxy], list[str]]:
    """The local proxies to render, and one warning per item that was dropped.

    Returns ([], []) for an empty list, so an untouched install renders exactly
    what it always has. *taken* is every port the config already speaks for
    (see taken_ports); a switched-off item is skipped and holds no port.
    """
    if not isinstance(items, list) or not items:
        return [], []
    taken = set(taken or ())
    kept: list[LocalProxy] = []
    warnings: list[str] = []
    for item in items:
        if isinstance(item, dict) and item.get("enabled", True) is False:
            continue  # switched off in Settings: not an error, just skipped
        why = item_problem(item, taken)
        port = item.get("port") if isinstance(item, dict) else None
        uid = item.get("profile_uid") if isinstance(item, dict) else None
        profile = get_profile(uid) if uid else None
        if why is None and profile is None:
            why = "the server for this proxy no longer exists"
        if why is None and not exits.port_is_free(port):
            why = f"port {port} is in use by another program"
        if why is not None:
            warnings.append(f"Local proxy skipped: {why}.")
            continue
        kept.append(LocalProxy(port, profile))
        taken.add(port)
    return kept, warnings


def apply(cfg: dict, proxies: list[LocalProxy], core_cfg: dict | None,
          active: Profile | None, main_tag: str = "proxy",
          on_legacy: bool = False) -> tuple[list[dict], list[str]]:
    """One inbound per proxy, and their routing rules plus one warning per
    proxy dropped because the core that will run this config cannot.

    The rules must go before every user rule (render inserts them where the
    exits' rules go), so a local proxy's server beats Iran-direct. *main_tag*
    is the outbound of the live server, which is reused instead of built again;
    *on_legacy* is whether that server put the whole config on the older core.
    """
    rules: list[dict] = []
    warnings: list[str] = []
    built: set[str] = set()
    for proxy in proxies:
        if active is not None and proxy.profile.uid == active.uid:
            tag = main_tag  # the live server already has its outbound
        else:
            tag = outbound_tag(proxy.profile)
            why = core_problem(proxy.profile, core_cfg, on_legacy)
            if why is not None:
                warnings.append(f"Local proxy skipped: {why}.")
                continue
            if tag not in built:
                cfg.setdefault("outbounds", []).append(
                    exits.exit_outbound(proxy.profile, tag, core_cfg))
                built.add(tag)
        tag_in = f"{INBOUND_TAG}-{proxy.port}"
        cfg.setdefault("inbounds", []).append({
            "tag": tag_in, "listen": "127.0.0.1", "port": proxy.port,
            "protocol": "socks",
            # Loopback needs no login, and UDP is fine here: the rule matches
            # this inbound's tag, not a username (unlike the multi-exit port,
            # whose SOCKS UDP has nowhere to answer from).
            "settings": {"auth": "noauth", "udp": True},
        })
        rules.append({"type": "field", "inboundTag": [tag_in], "outboundTag": tag})
    return rules, warnings


def core_problem(profile: Profile, core_cfg: dict | None, main_on_legacy: bool) -> str | None:
    """Why the core this config will run cannot carry this extra server, or
    None. The main server decides the core: an extra that needs the older one
    never drags the whole connection back to it. A MASQUE extra has nowhere to
    go when the older core runs the config (it has no masque transport at all),
    so it goes too -- the one exception xraycore.binary_for makes in reverse."""
    name = profile.name or profile.address
    outbound = exits.exit_outbound(profile, "probe", core_cfg)
    why = xraycore.legacy_reason(outbound)
    if why is not None and not main_on_legacy:
        return f"{name} {why}, and the main connection runs a newer Xray that refuses that"
    if main_on_legacy and (profile.protocol or "").lower() == "masque":
        return f"{name} uses MASQUE, and the older core running this connection has no MASQUE"
    return None
