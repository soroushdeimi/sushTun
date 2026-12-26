"""Connect / disconnect orchestrator. Owns cleanup and guarantees restore."""
from __future__ import annotations

import atexit
import hashlib
import json
import secrets
import socket
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from queue import Empty, Queue

from .. import paths
from ..i18n import tr
from . import (
    ai_lock,
    autoroute,
    bootrestore,
    chains,
    coreopts,
    firewall,
    hotspot,
    hotspot_guard,
    network,
    outbounds,
    places,
    render,
    routing,
    serverless,
    warp,
)
from . import exits as exits_mod
from . import forwards as forwards_mod
from . import (
    localproxies as localproxies_mod,
)
from . import settings as app_settings
from . import (
    siteroutes as siteroutes_mod,
)
from . import telemetry as telemetry_mod
from . import tun2socks as t2s
from . import xray as xray_mod
from .lanes import assemble as assemble_mod
from .lanes import machine as machine_mod
from .lanes import ovpnrun
from .lanes import runner as runner_mod
from .lanes import store as store_mod
from .profiles import Profile, ProfileStore
from .speedtest import ResultStore
from .state import MAX_DNS_ATTEMPTS, State

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
SOCKS_HOST = "127.0.0.1"
SOCKS_PORT = coreopts.DEFAULT_SOCKS_PORT
# Behind tun2socks every connection comes from tun2socks itself.
APPS_OFF_WARNING = ("Apps cannot be told apart on this connection, so app rules "
                    "are left out.")
# The kill switch blackholes the whole IPv4 space, and the IPv6 blackholes
# cover the server's own address too, so an IPv6-only server cannot be
# reached with the kill switch on. Refused before anything is torn down.
_IPV6_KILLSWITCH_ERROR = (
    "This server only has an IPv6 address, which does not work together with "
    "the kill switch. Turn the kill switch off or use another server.")


class ConnectError(Exception):
    pass


class _Timing:
    def __init__(self, phase: str = "") -> None:
        self.phase = phase
        self.elapsed: dict[str, float] = {}
        try:
            self.last = time.monotonic() if phase else None
        except Exception:
            self.last = None

    def switch(self, phase: str) -> str:
        previous = self.phase
        if self.last is not None:
            try:
                now = time.monotonic()
                self.elapsed[previous] = self.elapsed.get(previous, 0.0) + (now - self.last)
                self.last = now
                self.phase = phase
            except Exception:
                self.last = None
        return previous

    def log(self, action: str, log: Callable[[str], None]) -> None:
        self.switch("")
        if self.last is not None:
            self.last = None
            try:
                phases = ", ".join(f"{phase} {seconds:.1f}"
                                   for phase, seconds in self.elapsed.items())
                log(f"{action} took {sum(self.elapsed.values()):.1f} s: {phases}")
            except Exception:
                pass


def _protected_settings() -> dict:
    """The saved settings plus what the current place adds. O(places).

    With places off, or no readable place, exactly what load() returns.
    """
    cfgs = app_settings.load()
    if not cfgs.get("places_enabled"):
        return cfgs
    place = places.by_id(cfgs.get("places"), State().place_id())
    return places.effective(cfgs, place) if place else cfgs


def _literal(host: str) -> str | None:
    """An address written out in the host string itself, without brackets."""
    bare = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    try:
        socket.inet_aton(bare)
    except OSError:
        pass
    else:
        return bare
    try:
        socket.inet_pton(socket.AF_INET6, bare)
    except (OSError, ValueError):
        return None
    return bare


def _resolve(host: str) -> str:
    literal = _literal(host)
    if literal is not None:
        return literal
    try:
        return socket.gethostbyname(host)
    except OSError:
        # No IPv4 (a dead DNS answers the same way): an IPv6-only server is
        # still a server. Xray dials it straight, so its own resolver runs.
        for _family, _type, _proto, _canon, addr in socket.getaddrinfo(
                host, None, socket.AF_INET6):
            return addr[0]
        raise


def _wait_port(host: str, port: int, timeout: float = 15.0,
               alive: Callable[[], bool] | None = None) -> bool:
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        if alive is not None and not alive():
            return False
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(min(1.0, remaining))
        try:
            s.connect((host, port))
            return True
        except OSError:
            pass
        finally:
            s.close()
        time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
    return False


def _free_metrics_port() -> int:
    """A free loopback port for Xray's metrics listener, the same way every
    other local port here is chosen: bind 0 and keep what the OS handed out."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((SOCKS_HOST, 0))
        return s.getsockname()[1]


def _lane_server_ips(lane) -> list[str]:
    """Every address a lane dials straight out the physical NIC: the endpoints
    of a WireGuard lane (one per peer, as a mapping), the remotes of an
    OpenVPN lane (a list, with no repeats)."""
    endpoints = getattr(lane, "endpoints", None)
    if endpoints is not None:
        return [str(address) for address in endpoints.values()]
    return list(getattr(lane, "server_ips", None) or [])


def _extra_profiles(proxies, routes) -> list[Profile]:
    """Every server a local proxy or a site route belongs to, once each. They
    dial out the physical NIC exactly like the multi-exit servers, so the
    firewall and the AI lock must be told about them too.

    A route whose server was deleted has no profile at all: its sites go
    nowhere, so there is nothing to allow.
    """
    out: list[Profile] = []
    for group in (proxies, routes):
        for item in group or []:
            for profile in (item.profile, *getattr(item, "candidates", ())):
                if profile is not None and profile not in out:
                    out.append(profile)
    return out


def _hotspot_credentials(gw: dict) -> tuple[str, str]:
    """The Linux hotspot's name and password, from the settings that were
    collected; the password is made once and kept, so phones that joined before
    rejoin without asking."""
    if len(gw.get("password") or "") < 8:  # WPA2 needs 8-63 characters
        gw["password"] = secrets.token_urlsafe(9)  # 12 characters
        settings = app_settings.load()
        settings["gateway"] = {**settings.get("gateway", {}), **gw}
        app_settings.save(settings)
    return gw.get("ssid") or "sushTun", gw["password"]


def _last_log_line() -> str:
    try:
        lines = paths.log_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return "no log output"
    lines = [ln for ln in lines if ln.strip()]
    return lines[-1].strip() if lines else "no log output"


def _system_dns(dns_cfg: dict, alias: str, state) -> list[str] | None:
    """Resolvers to use for bypassed sites; probed only when the user opted in."""
    if not dns_cfg.get("bypass_use_system_dns"):
        return None
    try:
        found = network.system_dns_servers(alias, state)
    except Exception:  # an optional feature must never break connect
        return None
    return found or None


def _bootstrap_dns(alias: str, state) -> list[str] | None:
    """Resolvers for Serverless only's one plain lookup; never breaks connect."""
    try:
        found = network.system_dns_servers(alias, state)
    except Exception:  # an optional lookup must never break connect
        return None
    return found or None


def _entry_of(profile: Profile | chains.ResolvedChain) -> Profile | None:
    """The profile a connection is for: a chain's entry, or the profile."""
    if isinstance(profile, Profile):
        return profile
    return getattr(profile, "entry", None)


def _warp_refusal(entry: Profile, plan, cfgs: dict) -> str | None:
    """Why WARP, when it is on, cannot run with these servers and settings:
    the same question the renderer asks, but before anything is torn down."""
    if not (cfgs.get("warp") or {}).get("enabled"):
        return None
    if serverless.is_only(entry):
        return warp.problem({}, serverless_only=True)
    hops = plan.profiles if plan is not None else [entry]
    cfg = {"outbounds": [outbounds.build(hop, "proxy") for hop in hops]}
    if plan is None:
        coreopts.apply_mux(cfg, cfgs.get("core") or {}, entry)
    return warp.problem(cfg)


def _machine_server_ips(cfgs: dict, server_profile: Profile | None) -> list[str]:
    """The addresses that stay on the physical uplink: the main server and
    every exit server, resolved, so the plan keeps them out of a lane."""
    ips: list[str] = []
    for profile in (server_profile,):
        if profile is not None and getattr(profile, "address", ""):
            ips.append(_resolve(profile.address))
    for item in (cfgs.get("exits") or {}).get("items") or []:
        uid = item.get("profile_uid") if isinstance(item, dict) else None
        profile = ProfileStore().get(uid) if uid else None
        if profile is not None and profile.address:
            try:
                ips.append(_resolve(profile.address))
            except OSError:
                continue  # a name the plan cannot resolve is not a lane's problem
    return ips


_VIRTUAL_PREFIXES = ("utun", "tun", "tap", "ppp", "ipsec", "wg", "tailscale", "xray",
                     "docker", "veth", "br-", "bridge", "vbox", "vmnet", "awdl",
                     "llw", "lo", "gif", "stf", "anpi")
_VIRTUAL_WORDS = ("wintun", "wireguard", "openvpn", "tap-", "vpn", "virtual", "loopback")


def _is_virtual_adapter(alias: str) -> bool:
    """A VPN, bridge or other software device, not a real network card."""
    name = alias.lower()
    return name.startswith(_VIRTUAL_PREFIXES) or any(w in name for w in _VIRTUAL_WORDS)


def _is_ipv6(address: str) -> bool:
    # A hostname is not an IPv6 literal, which is what every caller needs.
    literal = _literal(address)
    return literal is not None and ":" in literal


def _remove_routes(server_ip: str, guarded: bool) -> None:
    """The route sweep. The keyword is only passed when a guard is actually
    held, so an older fake that never heard of keep_killswitch still works."""
    if guarded:
        network.remove_routes(server_ip, keep_killswitch=True)
    else:
        network.remove_routes(server_ip)


# -- the hotspot's own network (Linux) ---------------------------------------
# NetworkManager's "shared" mode picks the hotspot's subnet itself and hands it
# out through dnsmasq, so neither is known here: both are read from the running
# machine when the protection is installed, and the reads are best effort.
_ROUTES_ON = ["ip", "-j", "-4", "route", "show", "dev"]


def _subnets_on(dev: str) -> list[str]:
    """The subnets the kernel routes over `dev`, best effort (no answer: [])."""
    try:
        routes = json.loads(hotspot.proc.run([*_ROUTES_ON, dev]).stdout or "[]")
    except (ValueError, OSError, TypeError):
        return []
    if not isinstance(routes, list):
        return []
    return [str(r["dst"]) for r in routes if isinstance(r, dict) and r.get("dst")]


def _ap_subnet(ap_iface: str) -> str:
    """The hotspot's own subnet, so its own devices are not blocked by it."""
    found = _subnets_on(ap_iface)
    return found[0] if found else ""


def _home_subnets() -> list[str]:
    """The networks this computer is on: what a guest must be kept out of. The
    uplink's own is first, so the host's services are covered too."""
    try:
        uplink = network.detect_interface()
    except OSError:
        return []
    return _subnets_on(uplink.alias) if uplink else []


class Connection:
    def __init__(self, on_step: Callable[[str], None] | None = None) -> None:
        self._log = on_step or (lambda _m: None)
        self.apps_off = False  # this connection runs without the app rules
        self.state = State()
        self.xray = xray_mod.XrayProcess()
        self.tun2socks = t2s.Tun2socks()
        # The loopback port of Xray's counters: a new one for every connect,
        # because a port free at launch may be taken hours later. A tunnel that
        # outlived the last window is read on the port saved with it.
        self.metrics_port = self.state.metrics_port
        self.telemetry = (telemetry_mod.Reader(self.metrics_port)
                          if self.metrics_port else None)
        self._owned = False  # did this process establish the active connection?
        self._gateway_on = False
        # The interface the hotspot runs on, while it runs: a change made in
        # Settings is applied to it without restarting the hotspot.
        self._ap_iface = ""
        self._dns_warned = False
        # Set once the network really moved to another physical adapter; the
        # window answers by reconnecting (see repair_route_if_needed).
        self.roamed_to: str | None = None
        self._roam_candidate: str | None = None
        # True only once the kill switch blackholes are actually in the route
        # table. The UI uses it to say "internet is blocked" — it must never
        # claim that when the install failed.
        self._killswitch_active = False
        # A reconnect keeps the protection up with no tunnel, so the real IP is
        # never exposed between the two halves. True while it is deliberately
        # held; the UI must not read it as "connected".
        self._guard_held = False
        # Is the OS firewall in force right now? The setting can be switched
        # off during a reconnect, and then the held rules have to go too.
        self._firewall_was_on = False
        # Last address each host resolved to. While the guard is held nothing
        # can be looked up any more, so the answer is remembered.
        self._resolved: dict[str, str] = {}
        self._connect_names: dict[str, str] = {}
        self._name_warnings: set[str] = set()
        self._connect_timing = _Timing()
        # The runner of the OpenVPN lanes of the live connection, and the
        # gateway its routes were pinned to: a replug() has to know where to
        # put them back. None when there are no lanes.
        self._lanes_runner: runner_mod.LaneRunner | None = None
        self._lanes_gateway = ""
        atexit.register(self._atexit)

    def is_connected(self) -> bool:
        return self.state.is_connected()

    @property
    def killswitch_active(self) -> bool:
        """True only while the kill switch blackholes are actually installed.

        The UI shows "internet is blocked" from this; it must never claim that
        when the install failed or the connection is down.
        """
        return self._killswitch_active

    @property
    def firewall_on(self) -> bool:
        """True while this process has the OS firewall in force."""
        return self._firewall_was_on

    @property
    def guard_held(self) -> bool:
        """True while protection is deliberately kept up with no tunnel."""
        return self._guard_held

    def reconnect(self, profile: Profile | chains.Chain | chains.ResolvedChain) -> None:
        """Connect again without ever showing the real IP in between.

        disconnect() lifts the kill switch blackholes and the OS firewall, so
        the two halves of a plain reconnect left the machine exposed for the
        whole rebuild -- and still exposed when the connect failed. While the
        kill switch or the firewall is in force, the protection is therefore
        held across the whole rebuild instead.
        """
        # Checked before anything is torn down: an invalid profile must leave
        # the live connection untouched.
        entry, plan = self._check(profile)
        if not self._killswitch_active and not firewall.is_active():
            self.disconnect()
            self.connect(profile)
            return
        # An IPv6 server is refused before anything is torn down, so the live
        # connection survives the refusal; a guard already held stays held.
        if not serverless.is_only(entry) and _is_ipv6(entry.address):
            self._refuse_ipv6_server()
        # The lanes end before anything is torn down: their routes are pinned to
        # the gateway this reconnect replaces, and an openvpn must not outlive
        # the tunnel it was started for.
        self._stop_lanes()
        self._guard_held = True
        if self.state.is_connected():
            self._restore(guarded=True)
        # The plan, not its entry: a chain must stay a chain.
        self.connect(plan if plan is not None else profile)

    def _refuse_ipv6_server(self) -> None:
        """An IPv6-only server cannot be reached once the blackholes go in:
        they cover the route to the server itself. Checked against the SETTING
        (or a guard already held), not `_killswitch_active`, which is False on
        a first connect. Raises before any teardown, so a live connection and
        the guard both survive the refusal."""
        held = ((_protected_settings().get("killswitch") or {}).get("enabled")
                or self._guard_held)
        if held:
            raise ConnectError(_IPV6_KILLSWITCH_ERROR)

    def _check(self, profile):
        """Everything that can fail without touching the network, and the
        chain it belongs to: (the entry profile, the resolved chain, or None
        for a plain profile). An invalid profile must leave a live connection
        untouched, so this runs before any teardown.

        The entry is what the per-server checks (an id, MASQUE, WireGuard)
        read; the plan is what gets connected, so a chain stays a chain.
        """
        plan = None
        if isinstance(profile, (chains.Chain, chains.ResolvedChain)):
            try:
                plan = (chains.resolve(profile, ProfileStore().list())
                        if isinstance(profile, chains.Chain) else profile)
                chains.check(plan, app_settings.load().get("core"))
            except ValueError as exc:
                raise ConnectError(str(exc)) from exc
        entry = plan.entry if plan is not None else profile
        only = serverless.is_only(entry)
        if not only and serverless.enabled(app_settings.load().get("serverless")):
            message = serverless.problem(entry)
            if message:
                raise ConnectError(message)
        if not only and (not entry.address or (
                not entry.id and entry.protocol not in ("http", "socks", "masque"))):
            raise ConnectError("profile is missing address or id")
        if entry.protocol == "masque" and not entry.is_valid():
            raise ConnectError("MASQUE profile has invalid TLS or credential settings")
        if entry.protocol == "wireguard" and not entry.pbk:
            raise ConnectError("WireGuard profile is missing the peer public key")
        message = _warp_refusal(entry, plan, app_settings.load())
        if message:
            raise ConnectError(message)
        return entry, plan

    def remember_addresses(self, profiles) -> None:
        """Resolve failover candidates now, while the tunnel is up and DNS
        works. Called from a worker thread; never raises."""
        for profile in profiles or []:
            address = getattr(profile, "address", "")
            if not address:
                continue
            try:
                ip = _resolve(address)
            except OSError:
                continue
            self._resolved[address] = ip

    def connect(self, profile: Profile | chains.Chain | chains.ResolvedChain) -> None:
        self._connect_names = {}
        self._name_warnings = set()
        self._connect_timing = _Timing("prepare")
        entry, plan = self._check(profile)
        only = serverless.is_only(entry)
        if not only and serverless.enabled(app_settings.load().get("serverless")):
            self._log("Serverless: the first server is dialed through the local fragmenting outbound.")
        if self.state.is_connected():
            raise ConnectError("already connected")
        if not only and _is_ipv6(entry.address):
            # The blackholes cover the route to the server itself too, so an
            # IPv6-only server would be unreachable the moment they go in.
            self._refuse_ipv6_server()
        profile = entry

        self._drain_pending_dns(retries=1)

        if sys.platform == "linux":
            self._log("Experimental platform (Linux) — network backend is unverified.")
        self._log("Detecting active interface...")
        iface = network.detect_interface()
        if iface is None:
            raise ConnectError("no active internet interface found")
        self._log(f"Interface {iface.alias} ({iface.ipv4}) via {iface.gateway}")
        other = network.foreign_tunnel(iface.alias)
        if other:
            raise ConnectError(
                f"another VPN is already routing traffic through {other} — "
                "disconnect it first; two full tunnels cannot share the default route"
            )

        if only:
            server_ip = ""
            self._log("Serverless only: no server; sites see this network's own IP.")
        else:
            timing = self._connect_timing
            previous = timing.switch("names")
            try:
                server_ip = _resolve(profile.address)
            except OSError as exc:
                remembered = self._resolved.get(profile.address) if self._guard_held else None
                if remembered is None:
                    # A dead DNS or an IPv6-only name is a bad address, not a crash.
                    raise ConnectError(
                        f"could not resolve {profile.address}: {exc}") from exc
                # Everything is blocked, so DNS may well be down: dial the
                # address this host answered with while the tunnel was up.
                self._log(f"WARNING: {profile.address} did not resolve; "
                          f"reusing its last address ({remembered}).")
                server_ip = remembered
            else:
                self._resolved[profile.address] = server_ip
                self._connect_names[profile.address] = server_ip
            finally:
                timing.switch(previous)
            if not only and _is_ipv6(server_ip):
                # Only a hostname can reach here with an IPv6 answer: the
                # literal was refused above, before anything was touched.
                self._refuse_ipv6_server()
        self._log("Backing up DNS...")
        parked = self.state.pending().get(iface.alias)
        dns = parked.dns if parked else network.backup_dns(iface.alias)

        if IS_MAC:
            self._connect_macos(plan or profile, iface, server_ip, dns)
        else:
            self._connect_generic(plan or profile, iface, server_ip, dns)
        self._guard_held = False  # the connect installed fresh protection

    def _fail_connect(self, server_ip: str, reason: str) -> None:
        """Tear down a half-built connection, then report why it failed."""
        # Lock the AI domains again before anything else is torn down; it
        # never raises.
        ai_lock.tunnel_down()
        # The lanes go first of the teardown: an openvpn still running would
        # outlive the tunnel it was started for.
        self._stop_lanes()
        self._close_telemetry()
        # Each step runs even when the one before raised: a hung bridge must
        # not leave xray running with the server route still pinned.
        for step in (self.tun2socks.stop, self.xray.stop,
                     lambda: _remove_routes(server_ip, self._guard_held)):
            try:
                step()
            except Exception as exc:
                self._log(f"WARNING: teardown operation failed: {exc}")
        # Lift the OS lockdown too (a no-op when it was never installed),
        # unless a reconnect is holding the protection up on purpose.
        if not self._guard_held:
            self._remove_firewall()
        try:
            paths.runtime_config().unlink(missing_ok=True)
        except OSError as exc:
            self._log(f"WARNING: teardown operation failed: {exc}")
        # A failure after state.save() must not leave a stale "connected".
        self.state.clear()
        if not self._guard_held:
            self._killswitch_active = False
        raise ConnectError(reason)

    def _dns_rollback(self, alias: str, dns) -> None:
        """Put the pre-connect DNS back after a failed hijack, best effort."""
        # The hijack may have half-applied before raising; the backup in
        # state/ is wiped below, so a failed rollback stays parked instead.
        try:
            restored = network.restore_dns(alias, dns)
        except Exception as exc:
            restored = False
            self._log(f"WARNING: DNS rollback failed: {exc}")
        if not restored:
            self.state.save_pending(alias, dns)
            self._log("WARNING: DNS rollback failed; backup saved for later recovery.")

    def _start_xray(self, cfg_path: Path, server_ip: str) -> None:
        """Turn a failed binary launch into a connect error after cleanup."""
        try:
            self.xray.start(cfg_path)
        except OSError as exc:
            self._fail_connect(server_ip, f"Could not start Xray: {exc}")

    def _open_telemetry(self) -> telemetry_mod.Reader:
        """The reader for this connection's metrics listener, opened once.

        A fresh Reader per connection: the old one's socket points at a
        listener that is gone with the previous Xray process.
        """
        reader = self.telemetry
        if reader is None:
            reader = telemetry_mod.Reader(self.metrics_port)
            self.telemetry = reader
            self.state.save_metrics_port(self.metrics_port)
        return reader

    def _close_telemetry(self) -> None:
        reader, self.telemetry = self.telemetry, None
        if reader is not None:
            reader.close()

    def _exits(self, cfgs: dict) -> list[exits_mod.Exit]:
        # A bad or busy multi-exit setting is dropped here with a warning;
        # it must never keep the main connection from starting.
        exits, warning = exits_mod.prepare(cfgs.get("exits"), cfgs.get("core"),
                                           ProfileStore().get)
        if warning:
            self._log(f"WARNING: {warning}")
        return exits

    def _local_proxies(self, cfgs: dict, forwards: list | None = None,
                       ) -> list[localproxies_mod.LocalProxy]:
        """Each bad or busy local proxy is dropped on its own, with a warning.

        Every port the config already speaks for is passed -- sushTun's own, the
        multi-exit port and the forwards that were really kept: Xray opening two
        inbounds on one 127.0.0.1 port lets the system share connections
        between them, so the same port would answer through two servers.
        """
        taken = localproxies_mod.taken_ports(
            cfgs.get("core"), cfgs.get("exits"), [f.port for f in forwards or []])
        proxies, warnings = localproxies_mod.prepare(
            cfgs.get("local_proxies"), ProfileStore().get, taken)
        for warning in warnings:
            self._log(f"WARNING: {warning}")
        return proxies

    def _warp(self, cfgs: dict, server_ip: str) -> warp.Identity | None:
        """The WARP account when WARP is on. On without one is a failure: going
        on would show the server's address to a user who asked not to."""
        if not (cfgs.get("warp") or {}).get("enabled"):
            return None
        identity = warp.load()
        if identity is None:
            self._fail_connect(server_ip, tr("WARP is on but its account is missing. "
                                             "Turn WARP off and on again."))
        self._log("WARP: sites see a Cloudflare address, not your server's.")
        return identity

    def _built(self, build, server_ip: str, *extras) -> Path:
        try:
            return build(*extras)
        except ValueError as exc:  # WARP cannot run on this server or these settings
            self._fail_connect(server_ip, str(exc))

    def _site_routes(self, cfgs: dict) -> list[siteroutes_mod.SiteRoute]:
        routes, warnings = siteroutes_mod.prepare(cfgs.get("site_routes"),
                                                  ProfileStore().get)
        for warning in warnings:
            self._log(f"WARNING: {warning}")
        auto = [r for r in routes if r.target == "auto"]
        if auto:
            picked = autoroute.pick_candidates(ProfileStore().list(), ResultStore().load(),
                                               core_cfg=cfgs.get("core"))
            for route in auto:
                route.candidates = picked
        return routes

    def _retry_without_extras(self, build, exits, forwards, server_ip: str,
                              proxies=(), routes=()) -> None:
        """Start again without the multi-exit port, the port forwards and the
        local proxies when one of their ports turned out to be taken.

        Their ports are checked before connecting, but another program can take
        one in between, and Xray then refuses to start -- which would take the
        whole tunnel down for an optional feature. The site routes need no port
        of their own, so they survive the retry.
        """
        if not exits and not forwards and not proxies:
            return
        deadline = time.time() + 1.5
        while time.time() < deadline:
            if not self.xray.is_running():
                if "address already in use" not in _last_log_line().lower():
                    return  # a different startup failure: leave it to the caller
                self._log("WARNING: a port of the multi-exit port, of a port forward "
                          "or of a local proxy is in use; starting without them.")
                self._start_xray(build([], [], (), routes), server_ip)
                return
            time.sleep(0.1)

    def _forwards(self, cfgs: dict) -> list[forwards_mod.Forward]:
        # Each bad or busy forward is dropped on its own, with a warning.
        forwards, warnings = forwards_mod.prepare(cfgs.get("forwards"), cfgs.get("core"),
                                                  cfgs.get("exits"))
        for warning in warnings:
            self._log(f"WARNING: {warning}")
        return forwards

    def _lanes(self, cfgs: dict, server_profile: Profile | None = None
               ) -> assemble_mod.Assembled:
        """The assembled lanes of both kinds to render, and one warning per
        dropped one, from one planner call for every lane.

        Same rule as the exits and the forwards: an optional feature must
        never keep the main connection from starting, so nothing here raises.
        """
        try:
            records = store_mod.LaneStore().list()
            if not records:
                return assemble_mod.Assembled()
            machine = machine_mod.lanes_input()
            assembled = assemble_mod.assemble(
                records, machine,
                _machine_server_ips(cfgs, server_profile))
        except Exception as exc:  # an optional feature must never break connect
            self._log(f"WARNING: the lanes could not be prepared: {exc}")
            return assemble_mod.Assembled()
        for warning in assembled.warnings:
            self._log(f"WARNING: {warning}")
        return assembled

    def _tun_alias(self) -> str:
        # The device the tunnel routes through: Xray's own TUN on Linux/Windows,
        # the fixed utun on macOS (native or tun2socks bridge both use it).
        return t2s.DEVICE if IS_MAC else network.TUN_NAME

    def _lookup_firewall_names(self, names: list[str]) -> dict[str, str]:
        memo = self._connect_names
        pending = deque(name for name in names if name not in memo)
        if not pending:
            return memo.copy()

        deadline = time.monotonic() + 5.0
        results: Queue[tuple[str, str | OSError]] = Queue()

        def lookup() -> None:
            while time.monotonic() < deadline:
                try:
                    name = pending.popleft()
                except IndexError:
                    return
                try:
                    answer = _resolve(name)
                except OSError as exc:
                    answer = exc
                if time.monotonic() < deadline:
                    results.put((name, answer))

        count = len(pending)
        for _ in range(min(8, count)):
            threading.Thread(target=lookup, daemon=True).start()

        # Only the caller can update the memo, even if a lookup outlives it.
        failures = {}
        for _ in range(count):
            try:
                name, answer = results.get(timeout=max(0.0, deadline - time.monotonic()))
            except Empty:
                break
            if isinstance(answer, OSError):
                failures[name] = answer
            else:
                memo[name] = answer
                self._resolved[name] = answer

        resolved = memo.copy()
        for name in names:
            if name in resolved:
                continue
            if name in self._resolved:
                resolved[name] = self._resolved[name]
            elif name not in self._name_warnings:
                self._name_warnings.add(name)
                error = failures.get(name, "lookup timed out")
                self._log(f"WARNING: could not resolve {name}: {error}")
        return resolved

    def _firewall_server_ips(self, server_ip: str, exits, dns_cfg,
                             others=(), lanes: list | None = None) -> list[str]:
        # Every IP Xray dials directly out the physical NIC (not through the
        # tunnel): the proxy server, each multi-exit server, each server a
        # local proxy or a site route belongs to, every server address of
        # every lane of both kinds, and the DNS resolvers (the dns-out
        # outbound is bound to the uplink). The firewall must allow all of them
        # or it would break the connection itself.
        ips = [server_ip] if server_ip else []
        profiles = [e.profile for e in exits or []] + list(others)
        addresses = dict.fromkeys(p.address for p in profiles if p.address)
        literals = {host: _literal(host) for host in addresses}
        names = [host for host, ip in literals.items() if ip is None]
        resolved = {}
        if names:
            timing = self._connect_timing
            previous = timing.switch("names")
            try:
                resolved = self._lookup_firewall_names(names)
            finally:
                timing.switch(previous)
        for profile in profiles:
            ip = literals.get(profile.address) or resolved.get(profile.address)
            if ip:
                ips.append(ip)
        for lane in lanes or []:
            for address in _lane_server_ips(lane):
                if address and address not in ips:
                    ips.append(address)
        ips += firewall.resolver_ips(dns_cfg)
        return ips

    def _ai_lock_up(self, tun: str, server_ip: str, exits, dns_cfg,
                    others=(), lanes: list | None = None) -> None:
        """Release the AI lock now that the tunnel routes are live. A no-op
        when the lock is off, and it never raises: an optional feature must
        not break the main connection."""
        ai_lock.tunnel_up(tun, self._firewall_server_ips(
            server_ip, exits, dns_cfg, others, lanes))

    def _install_firewall(self, server_ip: str, exits, dns_cfg,
                          iface_alias: str | None = None, others=(),
                          lanes: list | None = None) -> None:
        """Turn the OS firewall on once the tunnel is up. Never fails the
        connect: a failure logs a WARNING and continues unprotected."""
        cfg = _protected_settings().get("firewall") or {}
        lockdown = bool(cfg.get("enabled"))
        capture = bool(IS_MAC and cfg.get("capture_system") and iface_alias)
        if not lockdown and not capture:
            return
        if not firewall.supported():
            self._log("WARNING: OS firewall is not supported on this system; "
                      "continuing without it.")
            return
        try:
            firewall.install(
                self._tun_alias(),
                self._firewall_server_ips(server_ip, exits, dns_cfg, others, lanes),
                cfg.get("allow_lan", True),
                lockdown=lockdown,
                capture_iface=iface_alias if capture else None,
            )
            self._firewall_was_on = True
            if lockdown:
                self._log("OS firewall is on: traffic outside the tunnel is blocked.")
            if capture:
                self._log("System traffic capture is on: services that bypass routes "
                          "still go through the tunnel.")
        except Exception as exc:
            self._log(f"WARNING: OS firewall could not be enabled: {exc}")

    def _remove_firewall(self) -> None:
        """Idempotent firewall teardown; a failure only logs a WARNING."""
        self._firewall_was_on = False
        try:
            for warning in firewall.remove():
                self._log(f"WARNING: {warning}")
        except Exception as exc:
            self._log(f"WARNING: OS firewall teardown failed: {exc}")

    def _log_lan_share(self, core_cfg: dict, iface) -> None:
        if not core_cfg.get("allow_lan"):
            return
        port = coreopts.valid_socks_port(core_cfg.get("socks_port"))
        has_auth = bool(core_cfg.get("lan_user")) and bool(core_cfg.get("lan_pass"))
        suffix = "" if has_auth else " (no password!)"
        self._log(f"Local proxy shared on the LAN at {iface.ipv4}:{port}{suffix}")

    def _connect_generic(self, profile: Profile | chains.ResolvedChain, iface, server_ip: str, dns) -> None:
        timing = self._connect_timing
        self._log("Building runtime config...")
        cfgs = _protected_settings()
        rules = routing.build_rules(cfgs["routing"])
        exits = self._exits(cfgs)
        forwards = self._forwards(cfgs)
        proxies = self._local_proxies(cfgs, forwards)
        routes = self._site_routes(cfgs)
        # Every address an extra server dials out the NIC with, so the firewall
        # and the AI lock allow them exactly like the exits' are.
        others = _extra_profiles(proxies, routes)
        assembled = self._lanes(cfgs, _entry_of(profile))
        # Both kinds go to the render: the firewall and the AI lock take
        # the addresses of the lanes too.
        lanes = [*assembled.wg, *assembled.ovpn]
        dns_cfg = cfgs.get("dns") or {}
        system_dns = _system_dns(dns_cfg, iface.alias, dns)
        bootstrap = _bootstrap_dns(iface.alias, dns) if serverless.is_only(profile) else None

        self.metrics_port = _free_metrics_port()
        warp_identity = self._warp(cfgs, server_ip)

        def build(exits, forwards, proxies=(), routes=()):
            return render.build(profile, iface.alias, routing_rules=rules,
                                domain_strategy=routing.domain_strategy_for(cfgs["routing"]),
                                stats=True, log_level=cfgs.get("log_level"),
                                dns_cfg=dns_cfg, tun_mtu=cfgs.get("tun_mtu"),
                                server_ip=server_ip, core_cfg=cfgs.get("core"),
                                exits=exits, exits_cfg=cfgs.get("exits"),
                                forwards=forwards, system_dns=system_dns,
                                serverless_cfg=cfgs.get("serverless"),
                                serverless_bootstrap=bootstrap,
                                strict_cfg=cfgs.get("strict"),
                                local_proxies=proxies, site_routes=routes,
                                lanes=lanes, metrics_port=self.metrics_port,
                                warp_identity=warp_identity)

        cfg = self._built(build, server_ip, exits, forwards, proxies, routes)
        self._log_lan_share(cfgs.get("core") or {}, iface)

        self._log("Starting Xray...")
        _remove_routes(server_ip, self._guard_held)
        if self._guard_held:
            timing.switch("firewall")
            # The allow-list still names the old server; the firewall must
            # name the new one before Xray dials it. The lanes are on it too:
            # a guarded reconnect keeps the lockdown, so a lane whose endpoint
            # is missing from the list would be dead from here on.
            self._install_firewall(server_ip, exits, dns_cfg, others=others, lanes=lanes)
        timing.switch("xray")
        # Pin the server route first: Xray dials the moment it starts, and
        # until this exists that dial races the default route out of the box.
        # An IPv6 server needs none: the tunnel only takes IPv4 routes.
        try:
            if server_ip and not _is_ipv6(server_ip):
                network.add_host_route(server_ip, iface.gateway)
        except (OSError, RuntimeError) as exc:
            self._fail_connect(server_ip, f"Could not pin the server route: {exc}")
        self._start_xray(cfg, server_ip)
        self._retry_without_extras(build, exits, forwards, server_ip,
                                   proxies, routes)

        timing.switch("adapter")
        self._log("Waiting for TUN adapter...")
        tun = network.wait_for_tun(alive=self.xray.is_running)
        if tun is None:
            if not self.xray.is_running():
                # Say why instead of "did not appear": a bad config, port 53
                # already taken, a missing binary... it is all in the log.
                self._fail_connect(server_ip, f"Xray exited during startup: {_last_log_line()}")
            self._fail_connect(server_ip, "TUN interface xray0 did not appear")

        self._log("Configuring tunnel adapter...")
        if not network.configure_tun(tun):
            self._fail_connect(
                server_ip,
                f"could not assign {network.TUN_ADDRESS} to {network.TUN_NAME} — "
                "the tunnel would carry no traffic",
            )

        # Validate capture before saving connected state or changing DNS.
        try:
            network.add_default_routes(tun)
        except (OSError, RuntimeError) as exc:
            self._fail_connect(server_ip, f"Could not install tunnel routes: {exc}")

        # The AI lock releases the AI domains now that the tunnel carries
        # traffic; it must happen before the kill switch (which blocks
        # everything off the tunnel). The backend pins rules to the adapter
        # by name, not by the index wait_for_tun returned.
        timing.switch("firewall")
        self._ai_lock_up(network.TUN_NAME, server_ip, exits, dns_cfg, others, lanes)
        # After the tunnel routes are in: the blackholes only win once those
        # are gone, so they must exist by the time the connection is live.
        self._install_killswitch()
        self._block_ipv6(server_ip)
        # Lock the OS down now that the tunnel routes are up: from here on,
        # anything that is not on the tunnel, to a server, to DNS, or loopback
        # is dropped by the OS itself.
        self._install_firewall(server_ip, exits, dns_cfg, others=others, lanes=lanes)

        # Persist backup + a boot restore task BEFORE hijacking DNS. Static
        # 127.0.0.1 survives a power-off; the task puts the adapter back.
        timing.switch("dns")
        self.state.save(iface, server_ip, tun, dns,
                        profile_uid=profile.exit.uid if isinstance(profile, chains.ResolvedChain)
                        else profile.uid,
                        chain_uid=profile.uid if isinstance(profile, chains.ResolvedChain) else "")
        self.state.clear_pending(iface.alias)
        try:
            bootrestore.install()
        except Exception as exc:
            self._log(f"Boot restore task not registered: {exc}")
        self._log("Routing DNS and traffic through the tunnel...")
        try:
            dns_ok = network.set_dns_loopback(iface.alias)
        except OSError as exc:
            self._dns_rollback(iface.alias, dns)
            self._fail_connect(server_ip, f"Could not route DNS through the tunnel: {exc}")
            return  # _fail_connect always raises; kept for readers
        if dns_ok is False:
            self._log("WARNING: DNS could not be routed through the tunnel — "
                      "lookups will leave unencrypted via the local network.")
        timing.switch("finish")
        self._owned = True
        self._setup_gateway()
        self._open_telemetry()
        timing.log("Connect", self._log)
        self._log("Connected.")
        self._start_lanes(assembled, server_ip, iface.gateway)

    # -- the OpenVPN lanes ---------------------------------------------------
    def _start_lanes(self, assembled: assemble_mod.Assembled, server_ip: str,
                     gateway: str) -> None:
        """Hand the OpenVPN lanes to a runner, right after "Connected.".

        Nothing here can fail the connect: a runner that raises leaves the
        connection up and says one line. No lanes means no runner at all.
        """
        if not assembled.ovpn:
            return
        try:
            self._lanes_gateway = gateway
            self._lanes_runner = runner_mod.LaneRunner(
                assembled.ovpn,
                # The runner pins a server address by its address alone, so the
                # gateway is read here at the moment of the call: a roam leaves
                # a lane's route on the new one. `replace_host_route`, because
                # after a crash the old route is still in the table and a plain
                # add would fail on it.
                self._pin_lane_route,
                self._drop_lane_route,
                self._log,
                self._save_learned,
                # Only the main server has a host route: an exit is bound by
                # socket, not by a route, and its address may be a name.
                already_pinned=[server_ip] if server_ip else [],
                # A stopped lane is out of the registry, so `status(uid)` says
                # it is gone instead of answering for a process that is not
                # there.
                forget=ovpnrun.forget)
            self._lanes_runner.start()
        except Exception as exc:  # an optional feature never breaks the connect
            self._log(f"WARNING: the lanes could not be started: {exc}")
            self._lanes_runner = None

    def _pin_lane_route(self, address: str) -> None:
        """One lane's server address, pinned to the gateway of this connect.
        An IPv6 address gets none, the way the main server's does not: the
        tunnel is IPv4-only. The address goes on the record as well, because a
        crash leaves the route in the table and nothing else names it."""
        if _is_ipv6(address):
            return
        network.replace_host_route(address, self._lanes_gateway)
        self._remember_lane_route(address)

    def _drop_lane_route(self, address: str) -> None:
        """One lane's host route out, and nothing else of the route table."""
        network.remove_host_route(address)
        self._forget_lane_route(address)

    def _remember_lane_route(self, address: str) -> None:
        addresses = [item for item in self.state.lane_routes()
                     if item != address]
        addresses.append(address)
        self.state.set_lane_routes(addresses)

    def _forget_lane_route(self, address: str) -> None:
        self.state.set_lane_routes([item for item in self.state.lane_routes()
                                    if item != address])

    def _sweep_leftover_lanes(self) -> None:
        """End the openvpn processes of a run that never disconnected, and take
        out their host routes: only the state file names those, so this comes
        before it is cleared."""
        try:
            ovpnrun.stop_leftovers()
        except Exception as exc:
            self._log(f"WARNING: the leftover lanes could not be stopped: {exc}")
        self._sweep_lane_routes()

    def _sweep_lane_routes(self) -> None:
        """The lanes' host routes a crash left in the table."""
        for address in self.state.lane_routes():
            try:
                network.remove_host_route(address)
            except Exception as exc:
                self._log(f"WARNING: the leftover route to {address} stayed: "
                          f"{exc}")
        self.state.set_lane_routes([])

    def _stop_lanes(self) -> None:
        """End the lanes and take their routes out. First in every teardown, so
        no openvpn outlives the tunnel it was started for. Never raises."""
        running, self._lanes_runner = self._lanes_runner, None
        self._lanes_gateway = ""
        if running is None:
            return
        try:
            running.stop()
        except Exception as exc:
            self._log(f"WARNING: the lanes could not be stopped: {exc}")

    def _save_learned(self, uid: str, ranges: list[str]) -> None:
        """What a lane learned, written through the store: the next connect
        plans with it. A record deleted meanwhile is not a problem."""
        store = store_mod.LaneStore()
        record = store.get(uid)
        if record is None:
            return
        record.learned = list(ranges)
        store.save(record)

    def _replug_lanes(self) -> None:
        """The uplink changed: re-pin the lanes' routes and restart them."""
        if self._lanes_runner is None:
            return
        try:
            self._lanes_runner.replug()
        except Exception as exc:
            self._log(f"WARNING: the lanes could not be restarted: {exc}")

    def _install_killswitch(self) -> None:
        """Install the kill switch blackholes when the setting is on.

        Read at connect time: the flag applies to this connection only, so a
        change made while connected takes effect on the next connect. An
        optional feature must never break the main connection — a failed
        install is logged and the connection continues, with the kill switch
        reported as not active rather than claimed.
        """
        was_active = self._killswitch_active
        self._killswitch_active = False
        if not (_protected_settings().get("killswitch") or {}).get("enabled"):
            if was_active:
                # Turned off while a reconnect was holding the blackholes:
                # they have to go, or the internet stays blocked for nothing.
                try:
                    network.remove_killswitch_routes()
                except Exception as exc:
                    self._log(f"WARNING: kill switch could not be removed: {exc}")
            return
        try:
            network.add_killswitch_routes()
        except (OSError, RuntimeError) as exc:
            self._log(f"WARNING: kill switch could not be installed: {exc}")
            if was_active:
                # A re-add that failed under the guard: the blackholes from
                # before the reconnect may still be in the route table.
                self._killswitch_active = True
            return
        self._killswitch_active = True
        self._log("Kill switch on: the internet is blocked if the tunnel drops.")

    def _block_ipv6(self, server_ip: str) -> None:
        """Blackhole IPv6 while connected: the tunnel is IPv4-only, so v6
        would leave with the real address. An optional feature: a refusal is
        logged and the connection continues. A server that is itself IPv6
        keeps it open — that is where the traffic goes.
        """
        if _is_ipv6(server_ip or ""):
            self._log("The server uses IPv6, so IPv6 stays open.")
            return
        if self._killswitch_active:
            return  # the blackholes already cover it
        if not (app_settings.load().get("ipv6") or {}).get("block", True):
            return
        try:
            network.block_ipv6()
        except (OSError, RuntimeError) as exc:
            self._log(f"WARNING: IPv6 could not be blocked: {exc}")

    def _setup_gateway(self) -> None:
        """Optionally share the tunnel with hotspot clients. Never fails the connect."""
        cfg = app_settings.load().get("gateway", {})
        if not cfg.get("enabled") or not hotspot.supported():
            return
        try:
            self._start_gateway(cfg)
        except Exception as exc:
            self._log(f"Gateway mode unavailable: {exc}")

    def start_gateway(self) -> None:
        """Start sharing on the connection that is already up. Raises on failure,
        so the switch that asked for it can say why."""
        if not self.state.is_connected():
            raise RuntimeError("connect first")
        if not hotspot.supported():
            raise RuntimeError("not available on this platform")
        self._start_gateway(app_settings.load().get("gateway", {}))

    def _start_gateway(self, cfg: dict) -> None:
        if IS_WIN:
            self._start_windows_hotspot(cfg)
        else:
            ssid, password = _hotspot_credentials(cfg)
            self._start_linux_hotspot(cfg)
            self._log(f'Hotspot "{ssid}" is on ({self._ap_iface}); '
                      f"password: {password}")
        self._gateway_on = True
        self.state.set_gateway(True)
        self._log("Gateway mode on — hotspot clients now use the tunnel.")

    def _start_linux_hotspot(self, gw: dict) -> str:
        """Rules first, then the access point, then the rules again for the
        interface and subnet it really got. Any failure leaves no hotspot."""
        guard_cfg = gw.get("guard") or {}
        # The rules and dnsmasq's site file go in BEFORE the access point
        # starts: there is then no unprotected moment, and the interface name
        # may match a device that is not up yet.
        self._install_guard(guard_cfg, hotspot.planned_iface() or hotspot.AP_IFACE)
        ssid, password = _hotspot_credentials(gw)
        self._log("Starting Wi-Fi hotspot...")
        try:
            ap = hotspot.start_linux(ssid, password, security=str(gw.get("security")),
                                     band_choice=str(gw.get("band")),
                                     hidden=gw.get("hidden") is True,
                                     isolation=gw.get("isolation") is True)
        except Exception:
            self._drop_guard()  # no hotspot, so nothing to protect
            raise
        self._install_guard(guard_cfg, ap)
        self._ap_iface = ap
        return ap

    def _install_guard(self, guard_cfg: dict, ap_iface: str) -> None:
        """Block what the hotspot's devices must not reach.

        Fail closed: with the protection turned on, a refusal stops the hotspot
        from starting, so a guest is never let in unblocked. An optional
        feature must never break the main connection, so the error goes back to
        the caller that asked for sharing.

        A site file that cannot be written is the same failure as a table that
        cannot be loaded: the rules are then up with nothing answering the
        names, so both take the hotspot back down before the one error.
        """
        try:
            hotspot_guard.install(guard_cfg, ap_iface,
                                  ap_subnet=_ap_subnet(ap_iface),
                                  lan_subnets=_home_subnets())
            hotspot_guard.write_sites(guard_cfg)
        except (hotspot_guard.GuardError, OSError) as exc:
            hotspot.stop_linux()
            raise RuntimeError(f"hotspot protection could not be installed: {exc}") from exc

    def hotspot_running(self) -> bool:
        """Is a hotspot of ours up right now? A change saved in Settings only
        reaches one that is; with none running the next start reads the
        settings itself."""
        return bool(self._ap_iface) or hotspot.running()

    def apply_protection(self, guard_cfg: dict) -> None:
        """Put what Settings just saved onto a running hotspot, without
        restarting it. Raises so the caller can show why.

        The rules are handed over rather than read here: the window saves the
        file only after it closes, so load() would still hold the old ones.
        The old table stays when this fails, because install replaces it in one
        load and a refused one leaves the table it was.
        """
        ap = self._ap_iface or hotspot.running_iface()
        if not ap:
            return  # nothing of ours is up: the next start reads the settings
        hotspot_guard.install(guard_cfg, ap, ap_subnet=_ap_subnet(ap),
                              lan_subnets=_home_subnets())
        hotspot_guard.write_sites(guard_cfg)

    def restart_hotspot(self, gw: dict) -> None:
        """Take the running hotspot down and bring it back up on the settings
        the window just collected, protection included. dnsmasq reads the site
        file when the access point starts, so new sites need this and nothing
        else. Does nothing when no hotspot of ours is running."""
        ap = self._ap_iface or hotspot.running_iface()
        if not ap:
            return
        guard_cfg = gw.get("guard") or {}
        # The rules and the site file go in first, while the access point is
        # still up: the file is read when it starts, so writing it afterwards
        # would answer the old names once and need a second restart.
        hotspot_guard.install(guard_cfg, ap, ap_subnet=_ap_subnet(ap),
                              lan_subnets=_home_subnets())
        hotspot_guard.write_sites(guard_cfg)
        hotspot.stop_linux()
        try:
            self._start_linux_hotspot(gw)
        except Exception as exc:
            # The stop worked: _ap_iface names a dead interface and sharing
            # still says it is on, so both go and the reason is said.
            self._ap_iface = ""
            self._gateway_on = False
            self.state.set_gateway(False)
            self._drop_guard()
            raise RuntimeError(f"The hotspot could not start again: {exc}") from exc

    def _drop_guard(self) -> None:
        """Undo the protection when sharing ends. Idempotent, never raises."""
        try:
            hotspot_guard.remove()
            hotspot_guard.remove_sites()
        except Exception as exc:
            self._log(f"WARNING: hotspot protection could not be removed: {exc}")

    def _start_windows_hotspot(self, cfg: dict) -> None:
        """Run the Mobile Hotspot on the tunnel's connection.

        Windows shares whichever connection the hotspot was started from, so
        a hotspot already running (started by the user, on Wi-Fi) is
        restarted on the tunnel and handed back to Wi-Fi when sharing ends."""
        if self.state.tethering() and hotspot.tethering_state(network.TUN_NAME) == "On":
            return  # already ours and on the tunnel
        self._configure_windows_hotspot(cfg)
        was_on = hotspot.tethering_state() == "On"
        if not was_on and not cfg.get("start_hotspot", True):
            raise RuntimeError("the Windows hotspot is off — turn it on first")
        if was_on:
            self._log("Moving the Windows hotspot onto the tunnel...")
            hotspot.stop_tethering()
        else:
            self._log("Starting Windows hotspot...")
        if not hotspot.start_tethering(network.TUN_NAME):
            if was_on:
                hotspot.start_tethering(self.state.alias or "")  # give it back
            raise RuntimeError("Windows would not run the hotspot on the tunnel")
        self.state.set_tethering("moved" if was_on else "started")

    def _configure_windows_hotspot(self, cfg: dict) -> None:
        """Push Settings → Hotspot into Windows' own access point settings.

        Windows only reads them when the hotspot starts, so this has to happen
        first; an empty field keeps what Windows already has. Getting this
        wrong must not cost the user gateway mode, so a refusal is logged and
        the hotspot starts on its old name and password."""
        # The saved defaults are never empty, so pushing them unasked renamed a
        # hotspot the user had set up in Windows. Only an edit on the page does.
        if cfg.get("apply_on_windows") is not True:
            return
        ssid, password = str(cfg.get("ssid") or ""), str(cfg.get("password") or "")
        security, band = str(cfg.get("security") or ""), str(cfg.get("band") or "")
        if not (ssid or password or security or band):
            return
        # The window keeps its own copy of the settings and saves it whole, so
        # the cleared flag below came back on the next save and every connect
        # pushed the same values again. What was pushed last is remembered
        # here, where the window cannot overwrite it.
        pushed = hashlib.sha256(
            json.dumps([ssid, password, security, band]).encode("utf-8")).hexdigest()
        if self.state.hotspot_pushed() == pushed:
            return
        if hotspot.configure_tethering(ssid, password, security=security, band=band):
            self._log(f'Hotspot name and password set ("{ssid}").' if ssid
                      else "Hotspot settings applied.")
            self.state.set_hotspot_pushed(pushed)
            settings = app_settings.load()
            settings["gateway"]["apply_on_windows"] = False
            app_settings.save(settings)
        else:
            self._log("WARNING: Windows kept its own hotspot name and password.")

    def stop_gateway(self) -> None:
        """Turn sharing off without dropping the tunnel."""
        # The flag on disk too: after an app restart the switch must still
        # be able to turn off a hotspot the previous run left sharing.
        if self._gateway_on or self.state.gateway_on():
            self._stop_sharing()
            self._gateway_on = False
            self.state.set_gateway(False)

    def _stop_sharing(self) -> None:
        # The protection goes with the hotspot: its rules only mean anything
        # while its devices are on it.
        self._ap_iface = ""
        self._drop_guard()
        if not IS_WIN:
            hotspot.disable()
            return
        how = self.state.tethering()
        self.state.set_tethering("")
        if not how:
            return  # not ours: a hotspot the user runs stays as it is
        if not hotspot.stop_tethering(network.TUN_NAME):
            self._log("WARNING: Windows would not switch the hotspot off.")
        elif how == "moved":
            # It was the user's, running on their own connection before.
            if not hotspot.start_tethering(self.state.alias or ""):
                self._log("WARNING: the Windows hotspot could not be put back on "
                          "this computer's own connection.")

    def _connect_macos(self, profile: Profile | chains.ResolvedChain, iface, server_ip: str, dns) -> None:
        # Xray's own TUN inbound first (a utun device, the same model as
        # Linux/Windows): measured on an M-series Mac it moved the same traffic
        # with ~24% less CPU than tun2socks, and it is one process instead of
        # two. The tun2socks bridge stays as the fallback for a core that
        # cannot open the device.
        other = network.mac_other_vpn(iface.alias)
        if other:
            self._log(f"Another VPN is active on {other}; sushTun's routes take priority, "
                      "and that VPN keeps only its own narrower routes.")
        timing = self._connect_timing
        self._log("Building runtime config...")
        cfgs = _protected_settings()
        rules = routing.build_rules(cfgs["routing"])
        core_cfg = cfgs.get("core") or {}
        exits = self._exits(cfgs)
        forwards = self._forwards(cfgs)
        proxies = self._local_proxies(cfgs, forwards)
        routes = self._site_routes(cfgs)
        others = _extra_profiles(proxies, routes)
        assembled = self._lanes(cfgs, _entry_of(profile))
        # Both kinds go to the render: the firewall and the AI lock take
        # the addresses of the lanes too.
        lanes = [*assembled.wg, *assembled.ovpn]
        dns_cfg = cfgs.get("dns") or {}
        system_dns = _system_dns(dns_cfg, iface.alias, dns)
        bootstrap = _bootstrap_dns(iface.alias, dns) if serverless.is_only(profile) else None
        native = True
        self.apps_off = False

        self.metrics_port = _free_metrics_port()
        warp_identity = self._warp(cfgs, server_ip)

        def build(exits, forwards, proxies=(), routes=()):
            return render.build(profile, iface.alias, routing_rules=rules,
                                domain_strategy=routing.domain_strategy_for(cfgs["routing"]),
                                stats=True, include_tun=native, tun_name=t2s.DEVICE,
                                tun_mtu=cfgs.get("tun_mtu"), log_level=cfgs.get("log_level"),
                                dns_cfg=dns_cfg, server_ip=server_ip,
                                core_cfg=core_cfg, exits=exits,
                                exits_cfg=cfgs.get("exits"), forwards=forwards,
                                system_dns=system_dns,
                                serverless_cfg=cfgs.get("serverless"),
                                serverless_bootstrap=bootstrap,
                                strict_cfg=cfgs.get("strict"),
                                local_proxies=proxies, site_routes=routes,
                                lanes=lanes, metrics_port=self.metrics_port,
                                warp_identity=warp_identity)

        cfg = self._built(build, server_ip, exits, forwards, proxies, routes)
        self._log_lan_share(core_cfg, iface)
        self._log("Starting Xray...")
        _remove_routes(server_ip, self._guard_held)
        if self._guard_held:
            timing.switch("firewall")
            # The allow-list still names the old server; the firewall must
            # name the new one before Xray dials it. The lanes are on it too:
            # a guarded reconnect keeps the lockdown, so a lane whose endpoint
            # is missing from the list would be dead from here on.
            self._install_firewall(server_ip, exits, dns_cfg,
                                   iface_alias=iface.alias, others=others,
                                   lanes=lanes)
        timing.switch("xray")
        t2s.kill_stale()  # a crashed bridge session would still hold the device
        # An IPv6 server needs no pinned host route: the tunnel takes IPv4 only.
        if server_ip and not _is_ipv6(server_ip):
            network.add_host_route(server_ip, iface.gateway)
        if network.mac_ensure_scoped_default(iface.alias, iface.gateway):
            self._log(f"Restored the missing default route scoped to {iface.alias}.")
        self._start_xray(cfg, server_ip)
        self._retry_without_extras(build, exits, forwards, server_ip,
                                   proxies, routes)
        timing.switch("adapter")
        if not network.mac_wait_for_device(alive=self.xray.is_running):
            why = (_last_log_line() if not self.xray.is_running()
                   else f"{t2s.DEVICE} did not appear")
            self._log(f"Native TUN unavailable ({why}); using the tun2socks bridge.")
            native = False
            timing.switch("xray")
            self.xray.stop()
            self._start_macos_bridge(build, exits, forwards, core_cfg, server_ip,
                                     proxies, routes)

        timing.switch("dns")
        self.state.save(iface, server_ip, 0, dns,
                        profile_uid=profile.exit.uid if isinstance(profile, chains.ResolvedChain)
                        else profile.uid,
                        chain_uid=profile.uid if isinstance(profile, chains.ResolvedChain) else "")
        self.state.clear_pending(iface.alias)
        try:
            bootrestore.install()
        except Exception as exc:
            self._log(f"Boot restore task not registered: {exc}")
        self._log("Routing DNS and traffic through the tunnel...")
        try:
            dns_ok = network.set_dns_loopback(iface.alias)
        except OSError as exc:
            self._dns_rollback(iface.alias, dns)
            self._restore()
            raise ConnectError(
                f"Could not route DNS through the tunnel: {exc}") from exc
        if dns_ok is False:
            self._log("WARNING: DNS could not be routed through the tunnel — "
                      "lookups will leave unencrypted via the local network.")
        timing.switch("adapter")
        try:
            network.mac_add_split_routes(native)
        except (OSError, RuntimeError) as exc:
            self._restore()
            raise ConnectError(f"Could not install tunnel routes: {exc}") from exc
        # A route that failed to go in (another VPN's routes, a stale device)
        # used to go unnoticed: "Connected", with nothing in the tunnel.
        routed = network.mac_route_device("1.1.1.1")
        if routed != t2s.DEVICE:
            self._restore()
            raise ConnectError(f"traffic is still routed through {routed or 'nothing'}, "
                               f"not the tunnel ({t2s.DEVICE}) — another VPN is holding "
                               "more specific routes; disconnect it first")
        # The tunnel is confirmed carrying traffic: release the AI lock and
        # then install the blackholes that take over if it dies.
        timing.switch("firewall")
        self._ai_lock_up(t2s.DEVICE, server_ip, exits, dns_cfg, others, lanes)
        self._install_killswitch()
        self._block_ipv6(server_ip)
        # Lock the OS down now that the tunnel is verified to carry traffic.
        self._install_firewall(server_ip, exits, dns_cfg,
                               iface_alias=iface.alias, others=others,
                                   lanes=lanes)
        timing.switch("finish")
        self._owned = True
        self._open_telemetry()
        timing.log("Connect", self._log)
        self._log("Connected.")
        self._start_lanes(assembled, server_ip, iface.gateway)

    def _start_macos_bridge(self, build, exits, forwards, core_cfg: dict,
                            server_ip: str, proxies=(), routes=()) -> None:
        """Xray with a SOCKS inbound only, bridged to the utun by tun2socks."""
        if any(route.apps for route in routes):
            routes = [replace(route, apps=[]) for route in routes]
            self.apps_off = True
            self._log(f"WARNING: {APPS_OFF_WARNING}")
        # Same validation render already applied to socks-in, so the port this
        # waits on and bridges from is the one Xray actually opened.
        socks_port = coreopts.valid_socks_port(core_cfg.get("socks_port"))
        self._start_xray(build(exits, forwards, proxies, routes), server_ip)
        self._retry_without_extras(build, exits, forwards, server_ip,
                                   proxies, routes)
        if not _wait_port(SOCKS_HOST, socks_port, alive=self.xray.is_running):
            if not self.xray.is_running():
                self._fail_connect(server_ip, f"Xray exited during startup: {_last_log_line()}")
            self._fail_connect(server_ip, "Xray SOCKS inbound did not come up")
        self._connect_timing.switch("adapter")
        self._log("Starting tun2socks bridge...")
        self.tun2socks.start(SOCKS_HOST, socks_port)
        if not t2s.bring_up_device(alive=self.tun2socks.is_running):
            self._fail_connect(server_ip, "tun2socks TUN device did not appear: "
                                          f"{t2s.last_log_line()}")

    def _lift_guard(self) -> None:
        """Undo the protection a reconnect was holding: the blackholes and the
        OS firewall. Best effort — a failed step is logged, the next runs."""
        try:
            network.remove_killswitch_routes()
        except Exception as exc:
            self._log(f"WARNING: kill switch could not be lifted: {exc}")
        try:
            self._remove_firewall()
        except Exception as exc:
            self._log(f"WARNING: OS firewall could not be lifted: {exc}")
        self._killswitch_active = False

    def disconnect(self) -> None:
        if self._guard_held:
            # Pressing Disconnect while a reconnect holds protection must still
            # give normal internet back: the guard is dropped first, so a step
            # that raises cannot leave it held, and every step runs anyway.
            self._guard_held = False
            for step in (self._restore_if_busy, self._lift_guard):
                try:
                    step()
                except Exception as exc:
                    self._log(f"WARNING: teardown operation failed: {exc}")
            return
        if not self.state.is_connected() and not xray_mod.is_xray_running():
            return
        self._restore()

    def _restore_if_busy(self) -> bool:
        """Tear the tunnel down when one is up (or xray is still running)."""
        if not self.state.is_connected() and not xray_mod.is_xray_running():
            return True
        return self._restore(guarded=False)

    def cleanup(self) -> None:
        # Explicit "restore network": also clear sharing a previous crash left behind.
        if hotspot.supported() and (app_settings.load().get("gateway", {}).get("enabled")
                                    or self.state.gateway_on()):
            self._gateway_on = True
        if self._guard_held:
            # A guarded _restore keeps the protection, which would leave the
            # user blocked with no tunnel up: lift it, as Disconnect does.
            self._guard_held = False
            for step in (self._restore_if_busy, self._lift_guard):
                try:
                    step()
                except Exception as exc:
                    self._log(f"WARNING: teardown operation failed: {exc}")
            return
        self._restore()

    def repair_route_if_needed(self) -> str | None:
        """Refresh the pinned host route if the default gateway moved.

        DHCP renewal, Wi-Fi roaming, or a brief drop to link-local (169.254.x.x)
        can hand out a new gateway while connected. The host route to the
        server is pinned to the gateway seen at connect time, so it silently
        blackholes traffic (repeated 'proxy/tun: operation timed out') until
        something refreshes it — previously only a manual disconnect did.
        """
        if not self.state.is_connected():
            return None
        iface = network.detect_interface()
        if iface is None:
            return None  # offline: nothing to repair yet
        if iface.alias != self.state.alias:
            return self._note_roam(iface.alias)
        self._roam_candidate = None
        restored = None
        if network.repair_tun_routes():
            restored = "Missing tunnel routes restored."
            self._log(restored)
        # A network flap can drop it without moving the gateway, and pinned
        # direct/bypass sockets then fail with "network is unreachable".
        if IS_MAC and network.mac_ensure_scoped_default(iface.alias, iface.gateway):
            restored = f"Restored the missing default route scoped to {iface.alias}."
            self._log(restored)
        if iface.gateway == self.state.gateway:
            return self._repair_after_flap(iface.gateway) or restored
        server_ip = self.state.server_ip
        if not server_ip:
            return None
        old_gateway = self.state.gateway
        network.replace_host_route(server_ip, iface.gateway)
        self.state.update_gateway(iface.gateway)
        # The lanes' own routes were pinned to the old gateway too, and the
        # lanes dial their servers out the uplink: replug them on the new one.
        if self._lanes_runner is not None:
            self._lanes_gateway = iface.gateway
            self._replug_lanes()
        if not IS_MAC and self._killswitch_active:
            # The uplink table still points at the old gateway; refresh it.
            # A failure must not break the repair (the route is already in).
            try:
                network.add_killswitch_routes()
            except (OSError, RuntimeError) as exc:
                self._log(f"WARNING: kill switch could not be refreshed: {exc}")
        msg = f"Gateway changed ({old_gateway} -> {iface.gateway}) — route to server refreshed."
        self._log(msg)
        return msg

    def _repair_after_flap(self, gateway: str) -> str | None:
        """The link went down and came back with the same gateway: our own
        routes on it are gone, and nothing else puts them back."""
        lost = network.repair_server_route(self.state.server_ip or "", gateway)
        if lost and self._lanes_runner is not None:
            self._lanes_gateway = gateway
            self._replug_lanes()
        if self._killswitch_active and network.repair_killswitch_uplink():
            lost = True
        if not lost:
            return None
        msg = "The network came back: route to server restored."
        self._log(msg)
        return msg

    def _note_roam(self, alias: str) -> str | None:
        """The default route now leaves through another adapter than the one
        Xray is pinned to. Migrating DNS and routes in place is too risky, but
        doing nothing left the tunnel dead until the user reconnected by hand.
        So: ignore other VPNs' devices, wait for a second look so a flap does
        not trigger it, then flag a roam for the window to reconnect on.
        """
        if _is_virtual_adapter(alias):
            self._roam_candidate = None
            return None
        if self._roam_candidate != alias:
            self._roam_candidate = alias
            return None
        if self.roamed_to == alias:
            return None
        self.roamed_to = alias
        msg = (f"Network moved from {self.state.alias} to {alias} — "
               "reconnecting on the new network.")
        self._log(msg)
        return msg

    def repair_dns_if_needed(self) -> str | None:
        """Put the tunnel's DNS back if another program cleared it.

        Seen live on Linux: minutes after connecting, xray0's resolved settings
        were wiped without a trace and lookups fell back to other VPNs' servers
        until reconnect. Checked on the same timer as the route.
        """
        if IS_MAC or not self.state.is_connected():
            return None
        restored = network.repair_tun_dns()
        if restored is None:
            return None
        if restored:
            self._dns_warned = False
            msg = "Tunnel DNS was cleared by another program — restored."
        elif self._dns_warned:
            return None  # already said so; do not repeat every 15 seconds
        else:
            self._dns_warned = True
            msg = ("WARNING: tunnel DNS was cleared by another program and could not "
                   "be restored — lookups are leaving outside the tunnel.")
        self._log(msg)
        return msg

    def recover_if_stale(self, dns_retries: int = 8) -> bool:
        """Undo leftover DNS/routes when a previous run never disconnected.

        Static DNS 127.0.0.1 on the Wi-Fi adapter survives reboot. If xray is
        not running, nothing answers it and Windows shows No Internet.
        """
        if xray_mod.is_xray_running():
            if self.state.is_connected():
                # A tunnel an earlier run of the app made. The lock must know
                # it, or turning the lock on now would block the AI sites.
                ai_lock.tunnel_up(self._tun_alias(),
                                  [self.state.server_ip] if self.state.server_ip else [])
            return False
        self._sweep_leftover_lanes()
        # The AI lock rules from the last run may be stale (an app crash skips
        # tunnel_down): re-install the saved blocked state at startup.
        try:
            ai_lock.apply_saved()
        except Exception as exc:
            self._log(f"WARNING: AI lock recovery failed: {exc}")
        # A crashed run can leave the OS firewall up with no connection state;
        # remove it unconditionally so the user is never bricked. Idempotent.
        for warning in firewall.recover_stale():
            self._log(f"WARNING: {warning}")
        # So can the hotspot's rules: without the hotspot there is nothing to
        # protect, and a stale table would keep blocking a guest of a later run.
        # A hotspot of ours that really is still sharing is taken down first, so
        # the table goes with it rather than opening the hotspot unblocked.
        try:
            if hotspot.running():
                hotspot.stop_linux()
            self._drop_guard()
        except Exception as exc:
            self._log(f"WARNING: hotspot recovery failed: {exc}")
        if not self.state.is_connected():
            # A crash while a reconnect held the guard leaves blackholes with
            # no saved state to remove them, so sweep them here once.
            try:
                network.remove_killswitch_routes()
            except Exception as exc:
                self._log(f"WARNING: stale kill switch sweep failed: {exc}")
            return self._drain_pending_dns(retries=dns_retries)
        self._log("Previous session left DNS pointing at 127.0.0.1. Restoring...")
        return self._restore(dns_retries=dns_retries)

    def _uninstall_boot_if_done(self) -> None:
        if not self.state.pending():
            try:
                bootrestore.uninstall()
            except Exception:
                pass

    def _drain_pending_dns(self, retries: int) -> bool:
        entries = self.state.pending()
        if not entries:
            return False
        restored = True
        for alias, parked in entries.items():
            try:
                success = network.restore_dns(alias, parked.dns, retries=retries)
            except Exception as exc:
                success = False
                self._log(f"WARNING: DNS recovery for {alias} failed: {exc}")
            if success:
                self.state.clear_pending(alias)
                continue
            restored = False
            attempts = parked.attempts + 1
            # Check existence after the retries: boot may precede adapter startup.
            try:
                exists = network.dns_target_exists(alias, parked.dns)
            except Exception:
                exists = None  # A failed inventory is not evidence of removal.
            if exists is False or attempts >= MAX_DNS_ATTEMPTS:
                self.state.clear_pending(alias)
                self._log(f"WARNING: dropping DNS backup for {alias}: adapter/service gone "
                          f"or {MAX_DNS_ATTEMPTS} failed recovery calls.")
            else:
                self.state.save_pending(alias, parked.dns, attempts=attempts)
                self._log(f"WARNING: saved DNS for {alias} still could not be restored.")
        if not restored:
            try:
                network.release_stranded_dns(exclude=None)
            except Exception as exc:
                self._log(f"WARNING: stranded DNS release failed: {exc}")
        self._uninstall_boot_if_done()
        return restored

    def _restore(self, dns_retries: int = 1, guarded: bool | None = None) -> bool:
        # `guarded`: tear the tunnel down but keep the protection up, for a
        # reconnect that must not show the real IP.
        guarded = self._guard_held if guarded is None else guarded
        timing = _Timing("prepare")
        self._log("Disconnecting...")
        # Lock the AI domains again before anything is torn down; it never
        # raises.
        ai_lock.tunnel_down()
        # The lanes first: an openvpn that outlives the tunnel keeps a route to
        # a gateway that is gone. The connection may be one a crashed app left
        # behind, and then its lanes have no runner here.
        self._stop_lanes()
        self._sweep_leftover_lanes()
        self.roamed_to = self._roam_candidate = None
        alias = self.state.alias
        server_ip = self.state.server_ip
        dns = self.state.dns_state()
        if self._gateway_on or self.state.gateway_on():
            # Undo first, while the tunnel still exists: a hotspot left
            # sharing it would have nothing behind it once it is gone.
            try:
                self._stop_sharing()
            except Exception:
                pass
            self._gateway_on = False
        cleanup_ok = True
        self._close_telemetry()
        # The bridge exists only on macOS; its stale-process sweep uses pkill.
        routes = [lambda: _remove_routes(server_ip, guarded)]
        stops = [self.xray.stop]
        # On macOS the routes go first: they are named by a device that is gone
        # the moment Xray is, and `route` then waits 5 s for a dead DNS.
        batches = [routes, [self.tun2socks.stop, *stops]] if IS_MAC else [stops + routes]
        # What is left touches nothing in common, so it runs side by side:
        # sequentially it was seconds on macOS. Every action is still
        # attempted even if another fails, exactly as the loop before did.
        # DNS restore stays after this barrier: on macOS the DHCP servers
        # live on the LAN, so restoring DNS before the tunnel routes are gone
        # would send lookups into the dying tunnel.
        def run_action(action):
            try:
                action()
            except Exception as exc:
                return f"WARNING: teardown operation failed: {exc}"
            return None

        timing.switch("teardown")
        for actions in batches:
            with ThreadPoolExecutor(max_workers=len(actions)) as pool:
                for warning in pool.map(run_action, actions):
                    if warning is not None:
                        cleanup_ok = False
                        self._log(warning)
        # The tunnel is gone now, so lift the OS lockdown before DNS is put
        # back: while it is on, the DHCP servers on the LAN would be blocked.
        # A guarded restore keeps it: the blackholes are up and nothing is
        # allowed to leak out while the new tunnel is still being built.
        if not guarded:
            timing.switch("firewall")
            self._remove_firewall()
        timing.switch("dns")
        restored = True
        try:
            if alias:
                try:
                    restored = network.restore_dns(alias, dns, retries=dns_retries) is not False
                except Exception as exc:
                    restored = False
                    self._log(f"WARNING: DNS restore failed: {exc}")
                if not restored:
                    self.state.save_pending(alias, dns)
                    self._log("WARNING: DNS restore failed; backup saved for later recovery.")
                else:
                    self.state.clear_pending(alias)
            # Include the active adapter when its own restore failed.
            try:
                for stranded in network.release_stranded_dns(exclude=alias if restored else None):
                    self._log(f"Released stale DNS on {stranded}.")
            except Exception as exc:
                cleanup_ok = False
                self._log(f"WARNING: stranded DNS release failed: {exc}")
            timing.switch("cleanup")
            self._uninstall_boot_if_done()
        finally:
            try:
                self.state.clear()
            finally:
                self._owned = False
                if not guarded:
                    self._killswitch_active = False
                paths.runtime_config().unlink(missing_ok=True)
        if restored and cleanup_ok and not self.state.pending():
            timing.log("Disconnect", self._log)
            self._log("Network restored.")
        return restored and cleanup_ok

    def _atexit(self) -> None:
        # A guard this process was holding dies with it: nothing is up to
        # protect, so the blackholes must go too.
        if self._guard_held:
            try:
                self._lift_guard()
            except Exception:
                pass
            return
        # Only auto-restore a connection this process created.
        if self._owned and self.state.is_connected():
            try:
                self._restore()
            except Exception:
                pass
        # Last of all, and always: an openvpn left running would keep its
        # device and its route with nobody watching it.
        self._stop_lanes()


def recover_stale(on_step=None) -> bool:
    """Used by `--restore-stale` (boot task) and by the UI on launch."""
    return Connection(on_step=on_step).recover_if_stale()
