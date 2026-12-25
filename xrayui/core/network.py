"""Windows network orchestration: interface detection, DNS, routes, TUN."""
from __future__ import annotations

import logging
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from . import proc
from ._net_common import TUN_ADDRESS, TUN_NAME, TUN_NETMASK, DnsState, Interface

logger = logging.getLogger(__name__)

TUN_METRIC = 1

# Two /1 routes beat the physical /0 by longest-prefix match, so the tunnel
# wins regardless of the interface metrics Windows hands out.
DEFAULT_SPLIT = (("0.0.0.0", "128.0.0.0"), ("128.0.0.0", "128.0.0.0"))

# Kill switch: higher than the tunnel route's metric (1) so the tunnel wins
# while it is up; the blackhole takes over the instant the tunnel routes are
# gone. It is still a /1, so it outranks the physical /0 default by
# longest-prefix match — nothing leaks.
KILLSWITCH_METRIC = 1000
# The blackhole is a route on the loopback interface (index 1, "Loopback
# Pseudo-Interface 1") with next hop 0.0.0.0. Checked live on Windows: a
# route whose gateway is 127.0.0.1 is refused ("The parameter is incorrect"),
# while this form is accepted, wins only once the tunnel's metric-1 route is
# gone, and really drops the traffic (a connection to a covered address timed
# out instead of connecting). The tunnel route shares the 0.0.0.0 next hop but
# sits on the tunnel's interface, so every delete names `if 1` and can never
# take the tunnel route down.
KILLSWITCH_GATEWAY = "0.0.0.0"
KILLSWITCH_IF = "1"
# The tunnel is IPv4-only, so IPv6 is never routed into it and would leave in
# the clear while connected. The kill switch blackholes IPv6 too: one /1 per
# half of the IPv6 space, on the same loopback interface at the same worse
# metric. `route -6` writes the destination as address/prefixlen and, like the
# IPv4 form, refuses ::1 as a gateway; `::` with `if 1` is accepted:
#   route -6 add ::/1 :: if 1 metric 1000
KILLSWITCH_V6_SPLIT = ("::/1", "8000::/1")
KILLSWITCH_V6_GATEWAY = "::"

_DETECT_PS = """
$candidate = $null
foreach ($route in (Get-NetRoute -DestinationPrefix '0.0.0.0/0' -AddressFamily IPv4 -ErrorAction SilentlyContinue)) {
  if ($route.NextHop -eq '0.0.0.0' -or $route.NextHop -eq '::' -or $route.InterfaceAlias -eq 'xray0') { continue }
  if (-not $candidate -or $route.RouteMetric -lt $candidate.RouteMetric) { $candidate = $route }
}
if ($candidate) {
  $cfg = Get-NetIPConfiguration -InterfaceIndex $candidate.InterfaceIndex -ErrorAction SilentlyContinue
  if ($cfg -and $cfg.IPv4Address) {
    '{0}|{1}|{2}|{3}' -f $candidate.InterfaceAlias, $cfg.IPv4Address[0].IPAddress, $candidate.NextHop, $candidate.InterfaceIndex
  }
}
"""

_BACKUP_DNS_PS = """
$alias = $env:ALIAS
$lines = netsh interface ipv4 show dnsservers name="$alias" 2>$null
$mode = 'DHCP'
$servers = New-Object System.Collections.Generic.List[string]
foreach ($line in $lines) {
  if ($line -match 'DNS servers configured through DHCP:\\s*(.*)$') { $mode = 'DHCP'; $v = $matches[1].Trim(); if ($v -and $v -ne 'None') { [void]$servers.Add($v) }; continue }
  if ($line -match 'Statically Configured DNS Servers:\\s*(.*)$') { $mode = 'STATIC'; $v = $matches[1].Trim(); if ($v -and $v -ne 'None') { [void]$servers.Add($v) }; continue }
  if ($line -match '^\\s+(\\d+\\.\\d+\\.\\d+\\.\\d+)\\s*$') { [void]$servers.Add($matches[1]) }
}
Write-Output $mode
foreach ($s in $servers) { Write-Output $s }
"""


_STRANDED_DNS_PS = """
foreach ($e in Get-DnsClientServerAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue) {
  if ($e.ServerAddresses.Count -eq 1 -and $e.ServerAddresses[0] -eq '127.0.0.1') {
    Write-Output $e.InterfaceAlias
  }
}
"""


def detect_interface() -> Interface | None:
    for ln in proc.ps_lines(_DETECT_PS):
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0]:
            idx = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else None
            return Interface(parts[0], parts[1], parts[2], idx)
    return None


def backup_dns(alias: str) -> DnsState:
    lines = proc.ps_lines(_BACKUP_DNS_PS, env={"ALIAS": alias})
    if not lines:
        return DnsState()
    mode = lines[0].upper() if lines[0].upper() in ("DHCP", "STATIC") else "DHCP"
    servers = [s for s in lines[1:] if s != "127.0.0.1"]
    if mode == "STATIC" and not servers:
        mode = "DHCP"
    return DnsState(mode=mode, servers=servers)


def system_dns_servers(alias: str, state: DnsState) -> list[str]:
    """netsh already lists DHCP-assigned servers, so the backup is the answer."""
    return list(state.servers)


def dns_target_exists(alias: str, state: DnsState) -> bool | None:
    result = proc.powershell(
        "try { $a = @(Get-NetAdapter -IncludeHidden -ErrorAction Stop); "
        "if ($a.Name -contains $env:ALIAS) { 'present' } else { 'absent' } "
        "} catch { exit 1 }", env={"ALIAS": alias})
    if result.returncode != 0:
        return None
    return {"present": True, "absent": False}.get(result.stdout.strip())


def set_dns_loopback(alias: str) -> bool:
    """Send the system's DNS into the tunnel. False if it would not stick."""
    return proc.run(
        ["netsh", "interface", "ipv4", "set", "dnsservers",
         f"name={alias}", "static", "127.0.0.1", "primary", "validate=no"]
    ).returncode == 0


def restore_dns(alias: str, state: DnsState, retries: int = 1) -> bool:
    """Put the adapter DNS back. Static 127.0.0.1 survives reboot; this undoes it."""
    delay = 2.0
    for attempt in range(max(1, retries)):
        if _restore_dns_once(alias, state):
            _flush_dns()
            return True
        if attempt + 1 < retries:
            time.sleep(delay)
    return False


def _run_best_effort(cmd: list[str]) -> int:
    """A teardown delete's return code, never a stall: a hung or missing
    helper gives up after a generous timeout instead of holding disconnect
    open forever."""
    try:
        return proc.run(cmd, timeout=10).returncode
    except (subprocess.TimeoutExpired, OSError):
        return 1


def _restore_dns_once(alias: str, state: DnsState) -> bool:
    if state.mode == "STATIC" and state.servers:
        servers = ",".join(f"'{s}'" for s in state.servers)
        script = (
            f"try {{ Set-DnsClientServerAddress -InterfaceAlias $env:ALIAS "
            f"-ServerAddresses @({servers}) -ErrorAction Stop; exit 0 }} catch {{ exit 1 }}"
        )
    else:
        script = (
            "try { Set-DnsClientServerAddress -InterfaceAlias $env:ALIAS "
            "-ResetServerAddresses -ErrorAction Stop; exit 0 } catch { exit 1 }"
        )
    try:
        if proc.powershell(script, env={"ALIAS": alias}, timeout=10).returncode == 0:
            return True
    except subprocess.TimeoutExpired:
        pass
    # PowerShell can fail at boot before the adapter is up; netsh is a fallback.
    if state.mode == "STATIC" and state.servers:
        rc = _run_best_effort([
            "netsh", "interface", "ipv4", "set", "dnsservers",
            f"name={alias}", "static", state.servers[0], "primary", "validate=no",
        ])
        if rc != 0:
            return False
        for i, server in enumerate(state.servers[1:], start=2):
            result = _run_best_effort([
                "netsh", "interface", "ipv4", "add", "dnsservers",
                f"name={alias}", f"address={server}", f"index={i}", "validate=no",
            ])
            if result != 0:
                return False
        return True
    return _run_best_effort([
        "netsh", "interface", "ipv4", "set", "dnsservers",
        f"name={alias}", "dhcp",
    ]) == 0


def stranded_loopback_adapters(exclude: str | None = None) -> list[str]:
    """Adapters whose only IPv4 resolver is 127.0.0.1.

    A session that never restored leaves its adapter pointing at a resolver
    that dies with the xray process. State records one alias, so an adapter
    stranded by an *older* session is never put back — switch to it and
    Windows reports no internet.
    """
    try:
        lines = proc.ps_lines(_STRANDED_DNS_PS, timeout=10)
    except subprocess.TimeoutExpired:
        return []
    return [a for a in lines if a and a != exclude]


def release_stranded_dns(exclude: str | None = None) -> list[str]:
    """Reset stranded adapters to DHCP. Returns the aliases actually reset.

    Only adapters whose sole resolver is 127.0.0.1 qualify, and only while
    xray is not running to answer there. DHCP is the safe target: we hold no
    backup for an adapter some earlier session hijacked.
    """
    aliases = stranded_loopback_adapters(exclude)
    # Each reset is independent; run them side by side, as on macOS.
    with ThreadPoolExecutor(max_workers=4) as pool:
        done = pool.map(lambda alias: (alias, _run_best_effort(
            ["netsh", "interface", "ipv4", "set", "dnsservers",
             f"name={alias}", "dhcp"]) == 0), aliases)
    reset = sorted(alias for alias, ok in done if ok)
    if reset:
        _flush_dns()
    return reset


def _flush_dns() -> None:
    _run_best_effort(["ipconfig", "/flushdns"])


def tun_ipv4(index: int) -> str:
    """The adapter's routable IPv4, ignoring an APIPA fallback."""
    script = (
        f"(Get-NetIPAddress -InterfaceIndex {int(index)} -AddressFamily IPv4 "
        f"-ErrorAction SilentlyContinue).IPAddress"
    )
    for ln in proc.ps_lines(script):
        if ln and not ln.startswith("169.254."):
            return ln
    return ""


def configure_tun(index: int, address: str = TUN_ADDRESS, mask: str = TUN_NETMASK) -> bool:
    """Give the TUN adapter a routable address and a low interface metric.

    Addressed by index first (immune to a renamed or localized adapter), then
    by name in case this netsh build will not take an index.

    Returns False when Windows did not take the address. The caller must treat
    that as a failed connect: an APIPA-only tunnel silently carries nothing.
    """
    for target in (str(index), TUN_NAME):
        proc.run(["netsh", "interface", "ipv4", "set", "address",
                  f"name={target}", "static", address, mask])
        proc.run(["netsh", "interface", "ipv4", "set", "interface",
                  f"interface={target}", f"metric={TUN_METRIC}"])
        if tun_ipv4(index) == address:
            return True
    return False


def add_host_route(server_ip: str, gateway: str) -> None:
    """Pin the server route before anything else can default into the tunnel."""
    result = proc.run(["route", "add", server_ip, "mask", "255.255.255.255",
                       gateway, "metric", "1"])
    if result.returncode != 0:
        raise RuntimeError(f"could not add host route to {server_ip}")


def add_default_routes(tun_index: int) -> None:
    for dest, mask in DEFAULT_SPLIT:
        result = proc.run(["route", "add", dest, "mask", mask, "0.0.0.0",
                           "if", str(tun_index), "metric", "1"])
        if result.returncode != 0:
            raise RuntimeError(f"could not add tunnel route to {dest}")


def replace_host_route(server_ip: str, gateway: str) -> None:
    """Repoint the host route to the server after the default gateway changes.

    Leaves the tun default route alone — only the pinned host route goes stale
    when Wi-Fi renews its lease or roams, so only it needs refreshing.
    """
    proc.run(["route", "delete", server_ip, "mask", "255.255.255.255"])
    add_host_route(server_ip, gateway)


def remove_host_route(server_ip: str) -> None:
    """One pinned host route out, and nothing else.

    `remove_routes()` takes the tunnel's /1 routes and the kill switch
    blackholes with it, which is right for a teardown and wrong for a lane: a
    guarded reconnect or a roam would open the machine for the length of one
    delete.
    """
    _run_best_effort(["route", "delete", server_ip, "mask", "255.255.255.255"])


def _add_killswitch_v6() -> bool:
    """Blackhole IPv6 too: the tunnel is IPv4-only, so v6 would otherwise
    leave in the clear while connected. Returns True if both halves are in.

    A machine with IPv6 disabled/unsupported refuses the adds; that is not an
    error — it is logged at debug level (no error spam) and the v4 protection
    still stands. Idempotent: a stale v6 blackhole is cleared first.

    NOT VERIFIED live: `route -6 add <addr>/<len> <gw> metric <m>` was reasoned
    from the v4 form, not run against a real Windows route table.
    """
    for dest in KILLSWITCH_V6_SPLIT:
        _run_best_effort(["route", "-6", "delete", dest, KILLSWITCH_V6_GATEWAY,
                          "if", KILLSWITCH_IF])
        result = proc.run(["route", "-6", "add", dest, KILLSWITCH_V6_GATEWAY,
                           "if", KILLSWITCH_IF, "metric", str(KILLSWITCH_METRIC)])
        if result.returncode != 0:
            logger.debug("kill switch IPv6 route %s not installed: %s",
                         dest, result.stderr.strip())
            return False
    return True


def add_killswitch_routes() -> None:
    """Install the blackhole routes that catch traffic once the tunnel is gone.

    A /1 with a higher metric than the tunnel route (metric 1) and a loopback
    next hop: while the tunnel route is present it wins, and the blackhole
    takes over the instant the tunnel routes are removed. The loopback next
    hop (KILLSWITCH_GATEWAY) drops the packet and, unlike the canonical
    0.0.0.0, is distinguishable from the tunnel route so removal is
    unambiguous. Idempotent: a stale blackhole a crashed session left behind
    is cleared first, so a fresh connect never fails on "already exists".
    Raises on the first refused IPv4 add, like add_default_routes. IPv6 is
    blackholed too (see _add_killswitch_v6); a machine without IPv6 simply
    skips it.

    NOT VERIFIED live: the exact `route` argv was reasoned from the existing
    tunnel-route form, not run against a real Windows route table.
    """
    for dest, mask in DEFAULT_SPLIT:
        _run_best_effort(["route", "delete", dest, "mask", mask, KILLSWITCH_GATEWAY,
                          "if", KILLSWITCH_IF])
        result = proc.run(["route", "add", dest, "mask", mask, KILLSWITCH_GATEWAY,
                           "if", KILLSWITCH_IF, "metric", str(KILLSWITCH_METRIC)])
        if result.returncode != 0:
            raise RuntimeError(f"kill switch route {dest} failed: "
                               f"{result.stderr.strip()}")
    _add_killswitch_v6()


def block_ipv6() -> bool:
    """Blackhole IPv6 alone, with no kill switch and no uplink table: the
    tunnel carries IPv4 only, so v6 would otherwise leave in the clear while
    connected. Returns True when both halves are in; a machine with IPv6
    refused simply skips them (the same leniency as add_killswitch_routes).
    """
    return _add_killswitch_v6()


def remove_killswitch_routes() -> None:
    """Delete the kill switch blackholes (v4 and v6). Best-effort, like every
    teardown delete: a route whose owner is already gone fails, and that is
    fine. Matched on the loopback gateway, so the tunnel route (next hop
    0.0.0.0) is never touched.
    """
    cmds = [["route", "delete", dest, "mask", mask, KILLSWITCH_GATEWAY,
             "if", KILLSWITCH_IF] for dest, mask in DEFAULT_SPLIT]
    cmds += [["route", "-6", "delete", dest, KILLSWITCH_V6_GATEWAY,
              "if", KILLSWITCH_IF] for dest in KILLSWITCH_V6_SPLIT]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(_run_best_effort, cmds))


def remove_routes(server_ip: str | None = None, keep_killswitch: bool = False) -> None:
    # The bare /0 is what releases before the split default installed.
    # Independent, best-effort deletes: side by side, never one hung call
    # stalling the disconnect. The kill switch blackholes are deleted too, so
    # a disconnect (or a failed connect, or boot restore) never leaves one
    # behind to keep the user's internet blocked -- unless a reconnect is
    # holding them up on purpose (keep_killswitch).
    cmds = [["route", "delete", "0.0.0.0", "mask", "0.0.0.0", "0.0.0.0"]]
    for dest, mask in DEFAULT_SPLIT:
        cmds.append(["route", "delete", dest, "mask", mask, "0.0.0.0"])
        # The blackhole, matched on its loopback gateway so the tunnel route
        # (next hop 0.0.0.0) is never taken down by mistake.
        if not keep_killswitch:
            cmds.append(["route", "delete", dest, "mask", mask, KILLSWITCH_GATEWAY,
                         "if", KILLSWITCH_IF])
    if not keep_killswitch:
        cmds += [["route", "-6", "delete", dest, KILLSWITCH_V6_GATEWAY,
                  "if", KILLSWITCH_IF] for dest in KILLSWITCH_V6_SPLIT]
    if server_ip:
        cmds.append(["route", "delete", server_ip, "mask", "255.255.255.255"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(_run_best_effort, cmds))


def ipv6_blocked() -> bool:
    """Whether the kill switch's IPv6 blackholes are currently in the route
    table, so the UI / a leak check can tell whether v6 is covered.

    Pure inspection: it reads the route table and changes nothing. True only
    when both halves of the IPv6 space are blackholed (loopback interface).
    """
    for prefix in KILLSWITCH_V6_SPLIT:
        script = (
            f"(Get-NetRoute -AddressFamily IPv6 -DestinationPrefix '{prefix}' "
            f"-ErrorAction SilentlyContinue | "
            f"Where-Object {{ $_.InterfaceIndex -eq {KILLSWITCH_IF} }}).Count"
        )
        lines = proc.ps_lines(script)
        if not lines or not lines[0].isdigit() or int(lines[0]) < 1:
            return False
    return True


def wait_for_tun(name: str = TUN_NAME, timeout: float = 30.0,
                 alive: Callable[[], bool] | None = None) -> int | None:
    """The TUN adapter's index, or None. Gives up early once `alive` says
    xray has exited, rather than waiting out the timeout for nothing."""
    script = f"(Get-NetAdapter -Name '{name}' -ErrorAction SilentlyContinue).ifIndex"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for ln in proc.ps_lines(script):
            if ln.isdigit():
                return int(ln)
        if alive is not None and not alive():
            return None
        time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
    return None


def foreign_tunnel(iface: str) -> str | None:
    """Another VPN's device carrying the default traffic. Linux-only check."""
    return None


def repair_tun_dns() -> bool | None:
    """Re-claim DNS cleared by another program. Only resolved (Linux) needs it."""
    return None


def repair_tun_routes() -> bool | None:
    """Split-route recovery is currently implemented by the Linux backend."""
    return None


def repair_server_route(server_ip: str, gateway: str) -> bool | None:
    """Only the Linux backend restores a lost server route in place."""
    return None


def repair_killswitch_uplink() -> bool | None:
    """The uplink table of the kill switch only exists on Linux."""
    return None


# On Linux/macOS, swap the Windows implementations for the POSIX backend.
# The Windows code above is left untouched and never runs off-Windows.
if sys.platform != "win32":
    from . import _net_posix as _posix

    detect_interface = _posix.detect_interface
    backup_dns = _posix.backup_dns
    system_dns_servers = _posix.system_dns_servers
    set_dns_loopback = _posix.set_dns_loopback
    restore_dns = _posix.restore_dns
    stranded_loopback_adapters = _posix.stranded_loopback_adapters
    release_stranded_dns = _posix.release_stranded_dns
    configure_tun = _posix.configure_tun
    add_host_route = _posix.add_host_route
    replace_host_route = _posix.replace_host_route
    remove_host_route = _posix.remove_host_route
    add_default_routes = _posix.add_default_routes
    add_killswitch_routes = _posix.add_killswitch_routes
    remove_killswitch_routes = _posix.remove_killswitch_routes
    block_ipv6 = _posix.block_ipv6
    ipv6_blocked = _posix.ipv6_blocked
    repair_tun_routes = _posix.repair_tun_routes
    repair_server_route = _posix.repair_server_route
    repair_killswitch_uplink = _posix.repair_killswitch_uplink
    remove_routes = _posix.remove_routes
    wait_for_tun = _posix.wait_for_tun
    foreign_tunnel = _posix.foreign_tunnel
    repair_tun_dns = _posix.repair_tun_dns
    if sys.platform == "darwin":
        mac_route_device = _posix.mac_route_device
        mac_ensure_scoped_default = _posix.mac_ensure_scoped_default
        mac_other_vpn = _posix.mac_other_vpn
        mac_add_split_routes = _posix.mac_add_split_routes
        mac_wait_for_device = _posix.mac_wait_for_device
