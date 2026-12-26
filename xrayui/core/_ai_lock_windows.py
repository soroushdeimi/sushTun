"""Windows AI lock firewall backend: netsh advfirewall block rules."""
from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor

from . import proc
from ._firewall_common import complement_ranges, split_ips
from ._net_common import TUN_ADDRESS
from .ai_lock import AiLockError

# Rule names carry a generation ("a"/"b") so a new generation can be added
# before deleting the old one, leaving no gap.
_GENERATIONS = ("a", "b")
_MAX_ADDRESSES_PER_RULE = 200
# 2000 addresses / 200 per rule = 10 batches per family.
_MAX_BATCHES = 10
_DESCRIPTION = "sushTun AI lock (removed on uninstall)"


def supported() -> bool:
    """True when netsh is on PATH."""
    return shutil.which("netsh") is not None


def _rule_name(gen: str, family: str, batch: int) -> str:
    """Build a rule name: "sushTun AI lock a v4 1" etc."""
    return f"sushTun AI lock {gen} {family} {batch}"


def _rule_names(gen: str) -> list[str]:
    """All rule names for a generation (both families, all batches)."""
    names = []
    for batch in range(1, _MAX_BATCHES + 1):
        names.append(_rule_name(gen, "v4", batch))
        names.append(_rule_name(gen, "v6", batch))
    return names


def _all_rule_names() -> list[str]:
    """All rule names across all generations."""
    names = []
    for gen in _GENERATIONS:
        names.extend(_rule_names(gen))
    return names


def _build_add_argv(name: str, family: str, ips: list[str], tun: str | None) -> list[str]:
    """Build the netsh add rule command."""
    argv = [
        "netsh", "advfirewall", "firewall", "add", "rule",
        f"name={name}",
        "dir=out",
        "action=block",
        "enable=yes",
        f"description={_DESCRIPTION}",
        "remoteip=" + ",".join(ips),
    ]

    # When tun is set, add localip=<complement of TUN_ADDRESS> to v4 rules.
    if tun is not None and family == "v4":
        # complement_ranges([f"{TUN_ADDRESS}/32"], 4) gives everything except the TUN address.
        localip_complement = complement_ranges([f"{TUN_ADDRESS}/32"], 4)
        argv.append("localip=" + ",".join(localip_complement))

    return argv


def _delete_argv(name: str) -> list[str]:
    """Build the netsh delete rule command."""
    return ["netsh", "advfirewall", "firewall", "delete", "rule", f"name={name}"]


def _exists(name: str) -> bool:
    """True when the rule exists."""
    r = proc.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={name}"])
    return r.returncode == 0 and name.lower() in r.stdout.lower()


def _existing(names: list[str]) -> list[str]:
    """The rules of `names` that exist. Side by side: one netsh takes ~0.1 s,
    and a connect with the lock off asks about every possible name."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        return [name for name, there in zip(names, pool.map(_exists, names), strict=True)
                if there]


def apply(ips: list[str], tun: str | None) -> None:
    """Install or update the AI lock firewall rules.

    Adds the new generation first, then deletes the old one. If any add fails,
    deletes what was just added and keeps the old rules.

    Raises AiLockError on failure.
    """
    if not supported():
        raise AiLockError("netsh not found")

    # Split IPs by version.
    v4, v6 = split_ips(ips)

    # Detect which generation is active (has rules). Check both v4 and v6.
    # If neither has rules, default to "a" as active.
    active_gen = "a"
    if _exists(_rule_name("a", "v4", 1)) or _exists(_rule_name("a", "v6", 1)):
        active_gen = "a"
    elif _exists(_rule_name("b", "v4", 1)) or _exists(_rule_name("b", "v6", 1)):
        active_gen = "b"

    # The new generation is the one that is NOT active.
    new_gen = "b" if active_gen == "a" else "a"

    # First, delete any leftover rules in the new generation (so names don't duplicate).
    for name in _existing(_rule_names(new_gen)):
        proc.run(_delete_argv(name))

    new_rules = []

    # IPv4 rules: at most 200 addresses per rule.
    for i in range(0, len(v4), _MAX_ADDRESSES_PER_RULE):
        batch = i // _MAX_ADDRESSES_PER_RULE + 1
        chunk = v4[i : i + _MAX_ADDRESSES_PER_RULE]
        name = _rule_name(new_gen, "v4", batch)
        argv = _build_add_argv(name, "v4", chunk, tun)
        new_rules.append((name, argv))

    # IPv6 rules: at most 200 addresses per rule.
    for i in range(0, len(v6), _MAX_ADDRESSES_PER_RULE):
        batch = i // _MAX_ADDRESSES_PER_RULE + 1
        chunk = v6[i : i + _MAX_ADDRESSES_PER_RULE]
        name = _rule_name(new_gen, "v6", batch)
        argv = _build_add_argv(name, "v6", chunk, tun)
        new_rules.append((name, argv))

    # Add the new rules. If any fails, delete what was added and raise.
    added_names = []
    try:
        for name, argv in new_rules:
            result = proc.run(argv)
            if result.returncode != 0:
                error = result.stderr.strip() or result.stdout.strip() or "unknown error"
                raise AiLockError(f"could not add firewall rule {name}: {error}")
            added_names.append(name)

        # Success: delete the OLD generation's rules (the one that was active before).
        for name in _existing(_rule_names(active_gen)):
            proc.run(_delete_argv(name))

    except AiLockError:
        # Rollback: delete the rules we just added.
        for name in added_names:
            proc.run(_delete_argv(name))
        raise


def remove() -> list[str]:
    """Remove all AI lock firewall rules.

    Returns a list of warning messages (empty on success).
    """
    if not supported():
        return []

    warnings = []
    for name in _existing(_all_rule_names()):
        result = proc.run(_delete_argv(name))
        if result.returncode != 0:
            warnings.append(f"could not remove firewall rule {name}")

    return warnings


def is_active() -> bool:
    """True when any AI lock rule exists."""
    if not supported():
        return False

    return bool(_existing(_all_rule_names()))
