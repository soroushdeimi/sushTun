"""macOS AI lock firewall backend: a dedicated pf anchor for AI IP blocking.

The AI lock anchor blocks outbound traffic to learned AI IPs except on the
tunnel interface. It is loaded additively and reversibly, following the same
safety rules as the main firewall: reload from /etc/pf.conf, never write to
/etc/pf.conf, validate with pfctl -nf, refuse when the live ruleset has unknown
anchors, and enable pf with a token released on remove.

The anchor line goes BEFORE the main firewall's "sushtun" anchor (and before
Apple's anchor if "sushtun" is absent), so the AI block rules are evaluated
first.
"""
from __future__ import annotations

import ipaddress
import re
import shutil
from pathlib import Path

from .. import paths
from . import proc
from .ai_lock import AiLockError

ANCHOR = "sushtun-ai"
_PFCONF = Path("/etc/pf.conf")
_ANCHOR_LINE = f'anchor "{ANCHOR}"'
# The main firewall's anchor line, which our line is inserted before.
_MAIN_FIREWALL_ANCHOR = re.compile(r'^\s*anchor\s+"sushtun"')
# Apple's filter anchor, fallback insertion point.
_APPLE_ANCHOR = re.compile(r'^\s*anchor\s+"com\.apple')

# Tunnel interface: lowercase letters then digits (utun0, en0, etc.).
_TUN_RE = re.compile(r"^[a-z]+[0-9]+$")

# State file for AI lock (separate from the main firewall state).
_STATE_FILE = "ai_lock_pf.json"


def supported() -> bool:
    """True when pfctl is on PATH."""
    return shutil.which("pfctl") is not None


def _validate_tun(tun: str) -> str:
    """Validate the tunnel interface name; raise AiLockError if invalid."""
    if not _TUN_RE.match(tun):
        raise AiLockError(f"invalid tunnel interface name: {tun}")
    return tun


def _state_path() -> Path:
    """Path to the AI lock pf state file."""
    return paths.state_dir() / _STATE_FILE


def _load_state() -> dict | None:
    """Load saved state from the AI lock pf state file."""
    import json

    path = _state_path()
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_state(data: dict) -> None:
    """Save state to the AI lock pf state file."""
    import json

    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _clear_state() -> None:
    """Remove the AI lock pf state file."""
    _state_path().unlink(missing_ok=True)


def _anchor_names(ruleset_text: str) -> set[str]:
    """Every anchor reference in a ruleset, e.g. 'com.apple/*' or 'sushtun-ai'."""
    names: set[str] = set()
    for line in ruleset_text.splitlines():
        m = re.match(r'^(?:scrub|nat|rdr|binat|dummynet)?-?anchor\s+"([^"]+)"', line.strip())
        if m:
            names.add(m.group(1))
    return names


def _read_main_ruleset() -> str:
    """Read the base pf ruleset from /etc/pf.conf."""
    if not _PFCONF.is_file():
        raise AiLockError(f"{_PFCONF} not found; refusing to modify the pf ruleset")
    return _PFCONF.read_text(encoding="utf-8")


def _pf(args: list[str]):
    """Run pfctl with the given arguments."""
    return proc.run(["pfctl", *args])


def _main_ruleset_has_anchor() -> bool:
    """True when our anchor line is in the live main ruleset."""
    r = _pf(["-sr"])
    return r.returncode == 0 and _ANCHOR_LINE in r.stdout


def _live_anchors_unsafe(original: str) -> bool:
    """True if the live main ruleset has an anchor that /etc/pf.conf lacks.

    `pfctl -f` replaces the live ruleset with the file's content, so an anchor
    another app added at runtime (absent from the file) would be destroyed and
    unrecoverable. Refuse rather than risk it.
    """
    r = _pf(["-sr"])
    if r.returncode != 0:
        return True  # cannot inspect: treat as unsafe
    live = _anchor_names(r.stdout)
    in_file = _anchor_names(original)
    # Our anchors (sushtun and sushtun-ai) are expected; anything else is unsafe.
    return bool(live - in_file - {"sushtun", "sushtun-ai"})


def _extract_token(out: str) -> str:
    """Extract the pf enable token from pfctl output."""
    m = re.search(r"\b(\d{6,})\b", out)
    return m.group(1) if m else ""


def _write_temp(content: str) -> Path:
    """Write content to a temporary file in state_dir."""
    import os
    import tempfile

    d = paths.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="ai_lock_pf-", suffix=".rules", dir=str(d))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    return Path(name)


def build_anchor_rules(ips: list[str], tun: str | None) -> str:
    """Build the ruleset loaded into the AI lock anchor.

    When tun is not None, traffic on that interface is allowed (not blocked).
    When tun is None, all traffic to AI IPs is blocked.

    Uses a persistent table for the IPs. The table syntax omits the braces
    when the list is empty (empty table blocks nothing).
    """
    # Validate tun if provided.
    if tun is not None:
        _validate_tun(tun)

    lines = []

    # Table definition (persisted, so it survives anchor flushes).
    if ips:
        lines.append(f"table <sushtun_ai> persist {{ {', '.join(ips)} }}")
    else:
        # Empty table: just define it with no elements.
        lines.append("table <sushtun_ai> persist")

    # Block rule.
    if tun is not None:
        lines.append(f"block return out quick on ! {tun} to <sushtun_ai>")
    else:
        lines.append("block return out quick to <sushtun_ai>")

    return "\n".join(lines) + "\n"


def export_with_anchor(ruleset: str) -> str:
    """Insert the AI lock anchor line into a main ruleset when the AI lock is active.

    This is called by _firewall_macos before loading any main ruleset, so the
    AI lock anchor line is preserved across firewall install/remove cycles.
    The line goes BEFORE the main firewall's anchor (if present) or Apple's anchor.

    Idempotent: never inserts a duplicate line.
    """
    state = _load_state()
    if not state or not state.get("active"):
        # AI lock is not active: return the ruleset unchanged.
        return ruleset

    # Already has our line: return unchanged (idempotent).
    if _ANCHOR_LINE in ruleset:
        return ruleset

    lines = ruleset.splitlines()

    # Find the insertion point: before "anchor sushtun" or before Apple's anchor.
    for i, line in enumerate(lines):
        if _MAIN_FIREWALL_ANCHOR.match(line):
            # Insert before the main firewall anchor.
            lines.insert(i, _ANCHOR_LINE)
            return "\n".join(lines) + "\n"
        if _APPLE_ANCHOR.match(line):
            # Insert before Apple's anchor (no "sushtun" anchor present).
            lines.insert(i, _ANCHOR_LINE)
            return "\n".join(lines) + "\n"

    # No safe insertion point found; return unchanged (the caller will handle it).
    return ruleset


def apply(ips: list[str], tun: str | None) -> None:
    """Install or update the AI lock firewall rules.

    Raises AiLockError on failure.
    """
    if not supported():
        raise AiLockError("pfctl not found")

    # Filter unparseable IPs before building rules.
    valid_ips = []
    for ip_str in ips:
        try:
            ipaddress.ip_address(ip_str)
            valid_ips.append(ip_str)
        except ValueError:
            continue

    # Build the anchor rules.
    anchor_rules = build_anchor_rules(valid_ips, tun)

    # Check if this is a re-apply (live ruleset already has our line, state has a token).
    state = _load_state()
    is_reapply = (_main_ruleset_has_anchor() and state and state.get("token"))

    if is_reapply:
        # Re-apply: reload ONLY the anchor, do not reload main ruleset or call -E.
        rules_file = _write_temp(anchor_rules)
        try:
            if _pf(["-a", ANCHOR, "-f", str(rules_file)]).returncode != 0:
                raise AiLockError("could not reload the AI lock anchor rules")
        finally:
            rules_file.unlink(missing_ok=True)

        # Update the state with the new anchor rules (keep the existing token).
        _save_state({"original": state.get("original", ""),
                     "anchor_rules": anchor_rules,
                     "token": state.get("token", ""),
                     "active": True})
        return

    # First apply: build the main ruleset with BOTH anchor lines.
    original = _read_main_ruleset()

    # Capture the current live ruleset (which may have the firewall's anchor line).
    r = _pf(["-sr"])
    live_before = r.stdout if r.returncode == 0 else original

    # Insert our anchor line and preserve the main firewall's line if it's live.
    combined = _insert_both_anchor_lines(original)

    # Save the live ruleset BEFORE our changes for recovery (preserves firewall line if present).
    _save_state({"original": live_before, "anchor_rules": anchor_rules, "token": "", "active": True})

    try:
        # Write to a temp file and validate.
        check = _write_temp(combined)
        try:
            if _pf(["-nf", str(check)]).returncode != 0:
                raise AiLockError("the combined pf ruleset failed validation")

            # Refuse if the live ruleset has anchors this app cannot round-trip.
            if _live_anchors_unsafe(original):
                raise AiLockError(
                    "the live pf ruleset has anchors this app cannot round-trip; "
                    "refusing to modify it")

            # Load the main ruleset.
            if _pf(["-f", str(check)]).returncode != 0:
                raise AiLockError("could not load the main pf ruleset")
        finally:
            check.unlink(missing_ok=True)

        # Load the anchor rules.
        rules_file = _write_temp(anchor_rules)
        try:
            if _pf(["-a", ANCHOR, "-f", str(rules_file)]).returncode != 0:
                raise AiLockError("could not load the AI lock anchor rules")
        finally:
            rules_file.unlink(missing_ok=True)

        # Enable pf with a token.
        en = _pf(["-E"])
        token = _extract_token(en.stdout + en.stderr)  # the token is on stderr
        if en.returncode != 0 or not token:
            raise AiLockError("could not enable pf")

        # Update the state with the token.
        _save_state({"original": live_before, "anchor_rules": anchor_rules,
                     "token": token, "active": True})

        # Verify it is actually live.
        if not _main_ruleset_has_anchor():
            raise AiLockError("AI lock installed but could not be verified live")

    except AiLockError:
        # Roll back on first-apply failure only (re-apply does not call remove()).
        if not is_reapply:
            remove()
        raise


def _insert_both_anchor_lines(main_ruleset: str) -> str:
    """Return the main ruleset with BOTH anchor lines: our "sushtun-ai" first,
    then "sushtun" if the live ruleset currently has it.

    This preserves the connect-time firewall when the AI lock is installed.
    """
    # Check if the main firewall's anchor is live.
    r = _pf(["-sr"])
    firewall_live = r.returncode == 0 and 'anchor "sushtun"' in r.stdout

    lines = main_ruleset.splitlines()

    # Build the output with both lines.
    result = []
    ai_inserted = False
    firewall_inserted = False

    for line in lines:
        # Before Apple's anchor or end, insert our lines.
        if _APPLE_ANCHOR.match(line) and not ai_inserted:
            # Insert our AI lock line first.
            result.append(_ANCHOR_LINE)
            ai_inserted = True

            # If the firewall is live, insert its line too (if not already present).
            if firewall_live and not firewall_inserted:
                result.append('anchor "sushtun"')
                firewall_inserted = True

        result.append(line)

    # If we never found Apple's anchor, raise an error.
    if not ai_inserted:
        raise AiLockError(
            "could not find a safe insertion point for the AI lock anchor; "
            "refusing to modify the main ruleset")

    return "\n".join(result) + "\n"


def remove() -> list[str]:
    """Remove the AI lock firewall rules.

    Returns a list of warning messages (empty on success).
    """
    warnings: list[str] = []

    state = _load_state()
    if state is None:
        # Nothing installed.
        return warnings

    original = state.get("original") or ""
    token = state.get("token") or ""

    # Restore the main ruleset only if our anchor reference is still present.
    if _main_ruleset_has_anchor():
        if not original:
            warnings.append("AI lock anchor present but no saved original; "
                           "could not restore the main ruleset")
        else:
            restore = _write_temp(original)
            try:
                if _pf(["-f", str(restore)]).returncode != 0:
                    warnings.append("could not restore the main pf ruleset")
            finally:
                restore.unlink(missing_ok=True)

    # Flush the anchor (no-op if empty).
    _pf(["-a", ANCHOR, "-F", "all"])

    # Release the token.
    if token:
        if _pf(["-X", token]).returncode != 0:
            warnings.append("could not release the pf enable token")

    # Clear the state.
    _clear_state()

    return warnings


def is_active() -> bool:
    """True when the AI lock anchor is in the live main ruleset."""
    if not supported():
        return False

    state = _load_state()
    if not state or not state.get("active"):
        return False

    return _main_ruleset_has_anchor()
