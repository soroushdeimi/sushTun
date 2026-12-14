"""Linux AI lock firewall backend: nft table with sets and reject rules."""
from __future__ import annotations

import ipaddress
import re
import shutil

from .. import paths
from . import proc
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

    # Order: add table first (so first install works), then delete (idempotent for re-install).
    lines = [
        f"add table inet {_TABLE}",
        f"delete table inet {_TABLE}",
    ]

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

    # Write the script to a temp file in state_dir, run nft -f on it, then unlink.
    state_dir = paths.state_dir()
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = state_dir / "ai_lock.nft"

    try:
        tmp_path.write_text(script, encoding="utf-8")
        result = proc.run(["nft", "-f", str(tmp_path)])

        if result.returncode != 0:
            error = result.stderr.strip() or result.stdout.strip() or "unknown error"
            raise AiLockError(f"nft failed: {error}")
    finally:
        tmp_path.unlink(missing_ok=True)


def remove() -> list[str]:
    """Remove the AI lock firewall rules.

    Returns a list of warning messages (empty on success).
    """
    if not supported():
        return []

    result = proc.run(["nft", "delete", "table", "inet", _TABLE])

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

    result = proc.run(["nft", "list", "table", "inet", _TABLE])

    return result.returncode == 0
