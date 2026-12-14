"""Linux AI lock firewall backend: nft table with sets and reject rules."""
from __future__ import annotations

import ipaddress
import re
import shutil
import subprocess

from .ai_lock import AiLockError

# nft table name.
_TABLE = "sushtun_ai"

# Tunnel interface name: alphanumerics, underscore, dot, hyphen, 1-15 chars.
_TUN_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")


def supported() -> bool:
    """True when nft is on PATH."""
    return shutil.which("nft") is not None


def _validate_tun(tun: str) -> str:
    """Validate the tunnel interface name; raise AiLockError if invalid."""
    if not _TUN_RE.match(tun):
        raise AiLockError(f"invalid tunnel interface name: {tun}")
    return tun


def _build_script(ips: list[str], tun: str | None) -> str:
    """Build the nft script to install the table.

    Table inet sushtun_ai with sets ai4 (ipv4_addr) and ai6 (ipv6_addr),
    chains output and forward (filter hook, priority -10, policy accept),
    and reject rules for the IP sets.

    When tun is None, the oifname clause is omitted (block on every interface).
    """
    # Split IPs by version.
    v4: list[str] = []
    v6: list[str] = []
    for ip_str in ips:
        try:
            addr = ipaddress.ip_address(ip_str)
            if addr.version == 4:
                v4.append(str(addr))
            else:
                v6.append(str(addr))
        except ValueError:
            # Skip unparseable.
            continue

    lines = [f"add table inet {_TABLE}"]

    # Delete the old table first if it exists (idempotent install).
    lines.insert(0, f"delete table inet {_TABLE}")

    # Create the sets.
    lines.append(f"table inet {_TABLE} {{")
    lines.append("  set ai4 {")
    lines.append("    type ipv4_addr")
    lines.append("    flags interval")
    if v4:
        lines.append("    elements = { " + ", ".join(v4) + " }")
    lines.append("  }")
    lines.append("  set ai6 {")
    lines.append("    type ipv6_addr")
    lines.append("    flags interval")
    if v6:
        lines.append("    elements = { " + ", ".join(v6) + " }")
    lines.append("  }")

    # Output chain.
    lines.append("  chain output {")
    lines.append("    type filter hook output priority -10; policy accept;")
    if tun is not None:
        tun = _validate_tun(tun)
        lines.append(f"      oifname != \"{tun}\" ip daddr @ai4 reject")
        lines.append(f"      oifname != \"{tun}\" ip6 daddr @ai6 reject")
    else:
        lines.append("      ip daddr @ai4 reject")
        lines.append("      ip6 daddr @ai6 reject")
    lines.append("  }")

    # Forward chain.
    lines.append("  chain forward {")
    lines.append("    type filter hook forward priority -10; policy accept;")
    if tun is not None:
        lines.append(f"      oifname != \"{tun}\" ip daddr @ai4 reject")
        lines.append(f"      oifname != \"{tun}\" ip6 daddr @ai6 reject")
    else:
        lines.append("      ip daddr @ai4 reject")
        lines.append("      ip6 daddr @ai6 reject")
    lines.append("  }")

    lines.append("}")

    return "\n".join(lines)


def apply(ips: list[str], tun: str | None) -> None:
    """Install or update the AI lock firewall rules.

    Raises AiLockError on failure.
    """
    if not supported():
        raise AiLockError("nft not found")

    script = _build_script(ips, tun)

    result = subprocess.run(
        ["nft", "-f", "-"],
        input=script,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        error = result.stderr.strip() or result.stdout.strip() or "unknown error"
        raise AiLockError(f"nft failed: {error}")


def remove() -> list[str]:
    """Remove the AI lock firewall rules.

    Returns a list of warning messages (empty on success).
    """
    if not supported():
        return []

    result = subprocess.run(
        ["nft", "delete", "table", "inet", _TABLE],
        capture_output=True,
        text=True,
    )

    # Returncode 1 usually means the table doesn't exist, which is success for remove.
    if result.returncode == 0:
        return []

    # Check if the table doesn't exist (idempotent).
    if "No such file or directory" in result.stderr or "Could not process rule" in result.stderr:
        return []

    error = result.stderr.strip() or "unknown error"
    return [f"could not remove nft table: {error}"]


def is_active() -> bool:
    """True when the table exists in nft."""
    if not supported():
        return False

    result = subprocess.run(
        ["nft", "list", "table", "inet", _TABLE],
        capture_output=True,
        text=True,
    )

    return result.returncode == 0
