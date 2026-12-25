"""Read-only measurements: ping, TCP delay, tunnel throughput, diagnostics."""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import time

from .. import paths
from . import flowstats, proc

STATS_API_PORT = 10085
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

# The metrics listener is this machine, so a failed read costs nothing to
# retry; the process fallback is the expensive one and is spaced out.
FALLBACK_AFTER = 3      # failed reads in a row before the process is asked
FALLBACK_EVERY_S = 10.0  # and at most this often afterwards
# Reads that failed in a row, and when the last process fallback ran.
_STATE = {"fails": 0, "at": float("-inf")}

_THROUGHPUT_PS = """
$idx = [int]$env:IDX; $sec = [int]$env:SECS
$a = Get-NetAdapter -InterfaceIndex $idx -ErrorAction Stop
$s1 = Get-NetAdapterStatistics -Name $a.Name -ErrorAction Stop
Start-Sleep -Seconds $sec
$s2 = Get-NetAdapterStatistics -Name $a.Name -ErrorAction Stop
$rx = [math]::Max(0, $s2.ReceivedBytes - $s1.ReceivedBytes)
$tx = [math]::Max(0, $s2.SentBytes - $s1.SentBytes)
@{ name = $a.Name; rx = $rx; tx = $tx;
   rx_mbps = [math]::Round((($rx * 8) / $sec) / 1MB, 2);
   tx_mbps = [math]::Round((($tx * 8) / $sec) / 1MB, 2) } | ConvertTo-Json -Compress
"""


def ping(target: str, count: int = 4) -> str:
    if IS_WIN:
        args = ["ping", "-4", "-n", str(count), target]
    elif IS_MAC:
        args = ["ping", "-c", str(count), target]
    else:
        args = ["ping", "-4", "-c", str(count), target]
    return proc.run(args, timeout=count * 3 + 5).stdout


def tcp_connect_delay(host: str, port: int, attempts: int = 3, timeout: float = 3.0) -> dict:
    results: list[float | None] = []
    for _ in range(attempts):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        start = time.perf_counter()
        try:
            s.connect((host, int(port)))
            results.append((time.perf_counter() - start) * 1000)
        except OSError:
            results.append(None)
        finally:
            s.close()
        time.sleep(0.25)
    ok = [r for r in results if r is not None]
    return {
        "results": results,
        "avg": sum(ok) / len(ok) if ok else None,
        "min": min(ok) if ok else None,
        "max": max(ok) if ok else None,
    }


def _mac_counters(device: str) -> tuple[int, int] | None:
    """(received, sent) bytes of `device`, from `netstat -ibn`."""
    for line in proc.run(["netstat", "-ibn", "-I", device]).stdout.splitlines():
        cols = line.split()
        # Name Mtu Network [Address] Ipkts Ierrs Ibytes Opkts Oerrs Obytes Coll;
        # a utun has no Address, so count from the end.
        if cols and cols[0] == device and "<Link#" in line and len(cols) >= 8:
            try:
                return int(cols[-5]), int(cols[-2])
            except ValueError:
                return None
    return None


def _mac_throughput(seconds: int) -> dict | None:
    from .tun2socks import DEVICE
    first = _mac_counters(DEVICE)
    if first is None:
        return None
    time.sleep(seconds)
    second = _mac_counters(DEVICE)
    if second is None:
        return None
    rx, tx = max(0, second[0] - first[0]), max(0, second[1] - first[1])
    return {"name": DEVICE, "rx": rx, "tx": tx,
            "rx_mbps": round(rx * 8 / seconds / 1024 ** 2, 2),
            "tx_mbps": round(tx * 8 / seconds / 1024 ** 2, 2)}


def throughput_sample(tun_index: int, seconds: int = 5) -> dict | None:
    if IS_MAC:
        return _mac_throughput(seconds)
    if not IS_WIN:
        return None  # Get-NetAdapterStatistics has no Linux equivalent here
    out = proc.powershell(
        _THROUGHPUT_PS, env={"IDX": tun_index, "SECS": seconds}, timeout=seconds + 10
    ).stdout.strip()
    try:
        return json.loads(out)
    except ValueError:
        return None


_BASELINE_PS = """
$tun = [int]$env:TUN_IDX; $sec = [int]$env:SECS; $alias = $env:PHYS_ALIAS
$ta = Get-NetAdapter -InterfaceIndex $tun -ErrorAction Stop
$pa = Get-NetAdapter -Name $alias -ErrorAction SilentlyContinue
function Cpu { (Get-Process xray -ErrorAction SilentlyContinue |
                 Measure-Object -Property CPU -Sum).Sum }
$t1 = Get-NetAdapterStatistics -Name $ta.Name -ErrorAction Stop
$p1 = if ($pa) { Get-NetAdapterStatistics -Name $pa.Name -ErrorAction SilentlyContinue }
$c1 = Cpu
Start-Sleep -Seconds $sec
$t2 = Get-NetAdapterStatistics -Name $ta.Name -ErrorAction Stop
$p2 = if ($pa) { Get-NetAdapterStatistics -Name $pa.Name -ErrorAction SilentlyContinue }
$c2 = Cpu
function Mbps($a, $b) { [math]::Round((([math]::Max(0, $b - $a) * 8) / $sec) / 1MB, 2) }
@{
  tun_name     = $ta.Name
  tun_rx_mbps  = Mbps $t1.ReceivedBytes $t2.ReceivedBytes
  tun_tx_mbps  = Mbps $t1.SentBytes     $t2.SentBytes
  phys_name    = if ($pa) { $pa.Name } else { '' }
  phys_rx_mbps = if ($p1 -and $p2) { Mbps $p1.ReceivedBytes $p2.ReceivedBytes } else { 0 }
  phys_tx_mbps = if ($p1 -and $p2) { Mbps $p1.SentBytes     $p2.SentBytes } else { 0 }
  xray_cpu_pct = [math]::Round(((($c2 - $c1) / $sec) * 100), 1)
  cores        = [Environment]::ProcessorCount
} | ConvertTo-Json -Compress
"""


def baseline_sample(tun_index: int, phys_alias: str | None, seconds: int = 5) -> dict | None:
    """Tunnel and physical throughput plus xray CPU, over one sample window.

    Answers the only question worth asking before tuning anything: CPU near
    100% of a core means the userspace TCP stack is the ceiling; low CPU with
    tunnel throughput tracking the physical adapter means the WAN link is.
    """
    if not IS_WIN:
        return None
    out = proc.powershell(
        _BASELINE_PS,
        env={"TUN_IDX": tun_index, "SECS": seconds, "PHYS_ALIAS": phys_alias or ""},
        timeout=seconds + 20,
    ).stdout.strip()
    try:
        return json.loads(out)
    except ValueError:
        return None


def format_baseline(s: dict) -> str:
    cpu = float(s.get("xray_cpu_pct") or 0.0)
    rx, tx = s.get("tun_rx_mbps") or 0, s.get("tun_tx_mbps") or 0
    lines = [f"Tunnel   {s.get('tun_name', '?'):<22} "
             f"RX ~{rx} Mbit/s   TX ~{tx} Mbit/s"]
    if s.get("phys_name"):
        lines.append(f"Physical {s['phys_name']:<22} "
                     f"RX ~{s.get('phys_rx_mbps') or 0} Mbit/s   "
                     f"TX ~{s.get('phys_tx_mbps') or 0} Mbit/s")
    lines.append(f"\nxray CPU {cpu}% of one core ({s.get('cores') or 1} cores)\n")
    if rx < 1 and tx < 1:
        lines.append("Almost no traffic during the sample — start a download and retry.")
    elif cpu >= 80:
        lines.append("CPU-bound: the userspace TCP stack is the ceiling. MTU tuning and")
        lines.append("the kernel-level track would have a real payoff here.")
    else:
        lines.append("Not CPU-bound: the WAN link to the server is the ceiling, so there")
        lines.append("is nothing on the client side worth optimizing.")
    return "\n".join(lines)


def _query_stats_process(port: int) -> dict | None:
    """The old way: one `xray api statsquery` process per read."""
    try:
        data = json.loads(proc.run(
            [str(paths.xray_exe()), "api", "statsquery", f"--server=127.0.0.1:{port}"],
            timeout=5,
        ).stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None  # no core, no answer, or not JSON: there is no reading
    up = down = 0
    for s in data.get("stat") or []:
        name = s.get("name", "")
        value = int(s.get("value", 0) or 0)
        if not name.startswith("inbound>>>"):
            continue
        if name.endswith(">>>uplink"):
            up += value
        elif name.endswith(">>>downlink"):
            down += value
    return {"up": up, "down": down, "outbounds": flowstats.parse(data)}


def query_stats(reader=None, port: int = STATS_API_PORT) -> dict | None:
    """Total inbound traffic since connect, in up/down bytes, with the
    outbounds apart and, from the listener only, the observatory.

    Reads the metrics listener through *reader* while it answers; the process
    call is the fallback, and only after FALLBACK_AFTER reads in a row failed
    and at most once every FALLBACK_EVERY_S seconds.
    """
    if reader is not None:
        sample = reader.read()
        if sample is not None:
            _STATE["fails"] = 0
            _STATE["at"] = time.monotonic()
            return {"up": sample.inbound[0], "down": sample.inbound[1],
                    "outbounds": sample.outbound, "observatory": sample.observatory}
        _STATE["fails"] += 1
        now = time.monotonic()
        if (_STATE["fails"] < FALLBACK_AFTER
                or now - _STATE["at"] < FALLBACK_EVERY_S):
            return None
        _STATE["at"] = now  # the process is the expensive one: rate-limit it
    return _query_stats_process(port)


def diagnostics(server_ip: str | None, alias: str | None, tun_index: int | None) -> str:
    parts: list[str] = []
    if server_ip:
        parts.append("--- Relay ping ---")
        parts.append(ping(server_ip, 2))
    if alias:
        parts.append(f"--- DNS on {alias} ---")
        parts.append(_dns_diagnostics(alias))
    if server_ip:
        parts.append("--- Relay route ---")
        parts.append(_route_diagnostics(server_ip))
    if tun_index is not None:
        parts.append("--- Tunnel interface ---")
        parts.append(_tun_diagnostics())
    parts.append("--- Last log lines ---")
    parts.append(_tail_log(8))
    return "\n".join(p.strip() for p in parts if p and p.strip())


def _dns_diagnostics(alias: str) -> str:
    if IS_WIN:
        return proc.run(["netsh", "interface", "ipv4", "show", "dnsservers",
                         f"name={alias}"]).stdout
    if IS_MAC:
        from ._net_posix import mac_service_name
        service = mac_service_name(alias) or alias
        return proc.run(["networksetup", "-getdnsservers", service]).stdout
    return proc.run(["cat", "/etc/resolv.conf"]).stdout


def _route_diagnostics(server_ip: str) -> str:
    if IS_WIN:
        return proc.run(["route", "print", "-4", server_ip]).stdout
    if IS_MAC:
        return proc.run(["route", "-n", "get", server_ip]).stdout
    return proc.run(["ip", "route", "get", server_ip]).stdout


def _tun_diagnostics() -> str:
    if IS_WIN:
        return proc.run(["netsh", "interface", "ipv4", "show", "interfaces"]).stdout
    if IS_MAC:
        from .tun2socks import DEVICE
        return proc.run(["ifconfig", DEVICE]).stdout
    from .network import TUN_NAME
    return proc.run(["ip", "addr", "show", TUN_NAME]).stdout


def _tail_log(n: int) -> str:
    p = paths.log_file()
    if not p.exists():
        return "(no log yet)"
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 16384))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return "(no log yet)"
    return "\n".join(lines[-n:])
