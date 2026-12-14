"""macOS AI lock firewall backend tests: stateful fake pfctl, anchor ordering,
integration with the main firewall, and safety checks.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from xrayui import paths
from xrayui.core import _ai_lock_macos, _firewall_macos
from xrayui.core.ai_lock import AiLockError

NS = SimpleNamespace

# A realistic /etc/pf.conf with Apple's anchors and optionally the main firewall's.
PFCONF_BASE = (
    'scrub-anchor "com.apple/*"\n'
    'nat-anchor "com.apple/*"\n'
    'rdr-anchor "com.apple/*"\n'
    'dummynet-anchor "com.apple/*"\n'
    'anchor "com.apple/*"\n'
    'load anchor "com.apple" from "/etc/pf.anchors/com.apple"\n'
)

PFCONF_WITH_FIREWALL = (
    'scrub-anchor "com.apple/*"\n'
    'anchor "sushtun"\n'
    'anchor "com.apple/*"\n'
    'load anchor "com.apple" from "/etc/pf.anchors/com.apple"\n'
)


class FakePfctl:
    """Simulates pfctl's anchor / main-ruleset / enable-token state machine."""

    def __init__(self, main_ruleset=PFCONF_BASE):
        self.main = main_ruleset
        self.anchors: dict[str, str] = {}  # anchor name -> rules
        self.enabled = False
        self.token = "123456"
        self.calls: list[list[str]] = []
        self.main_loaded = None
        self.fail_nf = False

    def run(self, args, **_k):
        self.calls.append(list(args))
        if args and args[0] == "ifconfig":
            return NS(returncode=0, stdout="inet 169.254.10.2 --> 169.254.10.1\n", stderr="")

        rest = list(args[1:])

        # Anchor operations: -a <name> ...
        if rest and rest[0] == "-a":
            anchor_name = rest[1]
            if "-sr" in rest:
                rules = self.anchors.get(anchor_name, "")
                return NS(returncode=0, stdout=rules, stderr="")
            if "-f" in rest:
                content = Path(rest[rest.index("-f") + 1]).read_text()
                self.anchors[anchor_name] = content
                return NS(returncode=0, stdout="", stderr="")
            if rest[-2:] == ["-F", "all"]:  # real pfctl rejects a bare -F
                self.anchors.pop(anchor_name, None)
                return NS(returncode=0, stdout="", stderr="")

        # Main ruleset operations.
        if "-nf" in rest:
            if self.fail_nf:
                return NS(returncode=1, stdout="", stderr="syntax error")
            return NS(returncode=0, stdout="", stderr="")

        if "-sr" in rest:
            return NS(returncode=0, stdout=self.main, stderr="")

        if "-f" in rest:
            content = Path(rest[rest.index("-f") + 1]).read_text()
            self.main = content
            self.main_loaded = content
            return NS(returncode=0, stdout="", stderr="")

        if "-E" in rest:
            self.enabled = True
            return NS(returncode=0, stdout="", stderr=f"pf enabled\nToken : {self.token}")

        if "-X" in rest:
            self.enabled = False
            return NS(returncode=0, stdout="", stderr="")

        return NS(returncode=0, stdout="", stderr="")


@pytest.fixture
def fake(monkeypatch, tmp_path):
    pf = FakePfctl()
    monkeypatch.setattr(_ai_lock_macos.proc, "run", pf.run)
    monkeypatch.setattr(_firewall_macos.proc, "run", pf.run)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(_ai_lock_macos, "supported", lambda: True)
    monkeypatch.setattr(_firewall_macos, "supported", lambda: True)
    pfconf = tmp_path / "pf.conf"  # CI runs this on Linux, which has none
    pfconf.write_text('scrub-anchor "com.apple/*"\nanchor "com.apple/*"\n', encoding="utf-8")
    monkeypatch.setattr(_ai_lock_macos, "_PFCONF", pfconf)
    monkeypatch.setattr(_firewall_macos, "_PFCONF", pfconf)
    return pf


def test_supported_when_pfctl_on_path():
    """supported() returns True when pfctl is on PATH."""
    with patch("shutil.which", return_value="/sbin/pfctl"):
        assert _ai_lock_macos.supported() is True

    with patch("shutil.which", return_value=None):
        assert _ai_lock_macos.supported() is False


def test_validate_tun_interface():
    """_validate_tun accepts valid interface names and rejects invalid ones."""
    # Valid: lowercase letters then digits.
    assert _ai_lock_macos._validate_tun("utun0") == "utun0"
    assert _ai_lock_macos._validate_tun("en0") == "en0"
    assert _ai_lock_macos._validate_tun("utun233") == "utun233"

    # Invalid: uppercase, no digits, special chars.
    with pytest.raises(AiLockError):
        _ai_lock_macos._validate_tun("UTUN0")

    with pytest.raises(AiLockError):
        _ai_lock_macos._validate_tun("utun")

    with pytest.raises(AiLockError):
        _ai_lock_macos._validate_tun("utun-0")


def test_build_anchor_rules_with_tun():
    """build_anchor_rules creates a block rule that excludes the tunnel."""
    ips = ["1.2.3.4", "5.6.7.8"]
    rules = _ai_lock_macos.build_anchor_rules(ips, "utun0")

    assert "table <sushtun_ai> persist" in rules
    assert "1.2.3.4" in rules
    assert "5.6.7.8" in rules
    assert "block return out quick on ! utun0 to <sushtun_ai>" in rules


def test_build_anchor_rules_without_tun():
    """build_anchor_rules blocks all traffic when tun is None."""
    ips = ["1.2.3.4"]
    rules = _ai_lock_macos.build_anchor_rules(ips, None)

    assert "table <sushtun_ai> persist" in rules
    assert "block return out quick to <sushtun_ai>" in rules
    assert "on !" not in rules


def test_build_anchor_rules_empty_ips():
    """build_anchor_rules works with an empty IP list."""
    rules = _ai_lock_macos.build_anchor_rules([], "utun0")

    # Table with no elements (no braces).
    assert "table <sushtun_ai> persist" in rules
    assert "{ " not in rules  # No elements, so no braces with contents.


def test_apply_first_time(fake):
    """apply() loads the anchor, inserts the anchor line, and enables pf."""
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")

    # Main ruleset should have our anchor line.
    assert 'anchor "sushtun-ai"' in fake.main

    # Anchor should have the rules.
    assert "sushtun-ai" in fake.anchors
    assert "1.2.3.4" in fake.anchors["sushtun-ai"]
    assert "block return out quick" in fake.anchors["sushtun-ai"]

    # pf should be enabled.
    assert fake.enabled

    # State file should exist.
    state = _ai_lock_macos._load_state()
    assert state is not None
    assert state["active"] is True
    assert state["token"] == fake.token


def test_apply_second_time_reloads_anchor_only(fake):
    """Second apply() reloads only the anchor, not the main ruleset (no gap)."""
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")
    main_after_first = fake.main

    _ai_lock_macos.apply(["5.6.7.8"], "utun0")

    # Main ruleset should be unchanged (anchor line already present).
    assert fake.main == main_after_first

    # Anchor should have the new IP.
    assert "5.6.7.8" in fake.anchors["sushtun-ai"]
    assert "1.2.3.4" not in fake.anchors["sushtun-ai"]


def test_remove_restores_main_and_releases_token(fake):
    """remove() restores the main ruleset and releases the pf token."""
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")
    assert fake.enabled
    before = len(fake.calls)

    warnings = _ai_lock_macos.remove()

    assert warnings == []

    # The main ruleset is not reloaded: the empty anchor line stays, and so do
    # the nat/rdr anchors a reload from `pfctl -sr` would drop.
    assert not [c for c in fake.calls[before:] if "-f" in c]

    # Anchor should be flushed.
    assert "sushtun-ai" not in fake.anchors or not fake.anchors["sushtun-ai"]

    # pf should be disabled (token released).
    assert not fake.enabled

    # State should be cleared.
    assert _ai_lock_macos._load_state() is None


def test_remove_idempotent(fake):
    """remove() succeeds when nothing is installed."""
    warnings = _ai_lock_macos.remove()
    assert warnings == []


def test_is_active(fake):
    """is_active() checks if the anchor is in the main ruleset."""
    assert _ai_lock_macos.is_active() is False

    _ai_lock_macos.apply(["1.2.3.4"], "utun0")
    assert _ai_lock_macos.is_active() is True

    _ai_lock_macos.remove()
    assert _ai_lock_macos.is_active() is False


def test_export_with_anchor_not_active(fake):
    """export_with_anchor returns the ruleset unchanged when not active."""
    ruleset = 'anchor "com.apple/*"\n'
    result = _ai_lock_macos.export_with_anchor(ruleset)

    # No change when AI lock is not active.
    assert result == ruleset


def test_export_with_anchor_active_before_firewall(fake):
    """export_with_anchor inserts the AI lock anchor before the main firewall's anchor."""
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")

    # A main ruleset that has the main firewall's anchor.
    ruleset = 'anchor "sushtun"\nanchor "com.apple/*"\n'
    result = _ai_lock_macos.export_with_anchor(ruleset)

    lines = result.splitlines()

    # Find the positions.
    ai_idx = None
    fw_idx = None
    apple_idx = None
    for i, line in enumerate(lines):
        if 'anchor "sushtun-ai"' in line:
            ai_idx = i
        elif 'anchor "sushtun"' in line:
            fw_idx = i
        elif 'anchor "com.apple' in line:
            apple_idx = i

    # AI lock anchor must be present and before the main firewall anchor.
    assert ai_idx is not None
    assert fw_idx is not None
    assert ai_idx < fw_idx

    # Main firewall anchor must be before Apple's anchor.
    assert fw_idx < apple_idx


def test_firewall_install_then_remove_keeps_ai_line(fake):
    """Firewall install preserves both anchors; firewall remove restores to raw original."""
    # Install the AI lock first.
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")

    # Now install the main firewall.
    _firewall_macos.install("utun233", ["1.1.1.1"], allow_lan=False)

    # The main ruleset should have both anchors.
    assert 'anchor "sushtun-ai"' in fake.main
    assert 'anchor "sushtun"' in fake.main

    # AI lock anchor must come before the main firewall anchor.
    lines = fake.main.splitlines()
    ai_idx = None
    fw_idx = None
    for i, line in enumerate(lines):
        if 'anchor "sushtun-ai"' in line:
            ai_idx = i
        elif 'anchor "sushtun"' in line and "sushtun-ai" not in line:
            fw_idx = i

    assert ai_idx is not None
    assert fw_idx is not None
    assert ai_idx < fw_idx

    # Now remove the main firewall.
    _firewall_macos.remove()

    # Its own line goes; the AI lock must keep blocking after a disconnect.
    assert 'anchor "sushtun"' not in fake.main
    assert 'anchor "sushtun-ai"' in fake.main


def test_unknown_live_anchor_refused(fake):
    """apply() refuses when the live ruleset has an unknown anchor."""
    # Simulate a live ruleset with an anchor not in the base file.
    fake.main = (
        'anchor "com.apple/*"\n'
        'anchor "other-app"\n'  # Unknown anchor, not in PFCONF_BASE.
    )

    with pytest.raises(AiLockError, match="cannot round-trip"):
        _ai_lock_macos.apply(["1.2.3.4"], "utun0")


def test_anchor_line_order_with_main_firewall():
    """The AI lock anchor line goes before the main firewall's anchor line."""
    # Simulate a ruleset with the main firewall anchor.
    ruleset = (
        'scrub-anchor "com.apple/*"\n'
        'anchor "sushtun"\n'
        'anchor "com.apple/*"\n'
    )

    # With AI lock active, export_with_anchor should insert before "sushtun".
    with patch.object(_ai_lock_macos, "_load_state", return_value={"active": True}):
        result = _ai_lock_macos.export_with_anchor(ruleset)

    lines = result.splitlines()
    ai_idx = None
    fw_idx = None
    for i, line in enumerate(lines):
        if 'anchor "sushtun-ai"' in line:
            ai_idx = i
        elif 'anchor "sushtun"' in line:
            fw_idx = i

    assert ai_idx is not None
    assert fw_idx is not None
    assert ai_idx < fw_idx


def test_anchor_line_order_without_main_firewall():
    """The AI lock anchor line goes before Apple's anchor when no main firewall anchor."""
    # Simulate a ruleset with only Apple's anchor.
    ruleset = (
        'scrub-anchor "com.apple/*"\n'
        'anchor "com.apple/*"\n'
    )

    # With AI lock active, export_with_anchor should insert before Apple's anchor.
    with patch.object(_ai_lock_macos, "_load_state", return_value={"active": True}):
        result = _ai_lock_macos.export_with_anchor(ruleset)

    lines = result.splitlines()
    ai_idx = None
    apple_idx = None
    for i, line in enumerate(lines):
        if 'anchor "sushtun-ai"' in line:
            ai_idx = i
        elif 'anchor "com.apple' in line:
            apple_idx = i

    assert ai_idx is not None
    assert apple_idx is not None
    assert ai_idx < apple_idx


def test_firewall_then_ai_both_lines_live(fake):
    """Firewall install, then AI apply: both lines live, AI first."""
    # Install the main firewall first.
    _firewall_macos.install("utun233", ["1.1.1.1"], allow_lan=False)
    assert 'anchor "sushtun"' in fake.main

    # Now apply the AI lock.
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")

    # Both anchors should be live.
    assert 'anchor "sushtun-ai"' in fake.main
    assert 'anchor "sushtun"' in fake.main

    # AI lock anchor must come BEFORE the main firewall anchor.
    lines = fake.main.splitlines()
    ai_idx = None
    fw_idx = None
    for i, line in enumerate(lines):
        if 'anchor "sushtun-ai"' in line:
            ai_idx = i
        elif 'anchor "sushtun"' in line and "sushtun-ai" not in line:
            fw_idx = i

    assert ai_idx is not None
    assert fw_idx is not None
    assert ai_idx < fw_idx




def test_reapply_no_token_leak(fake):
    """Second apply() when already active does not call -E again (no token leak)."""
    # First apply.
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")
    initial_token = _ai_lock_macos._load_state()["token"]

    # Count -E calls after first apply.
    e_calls_after_first = len([call for call in fake.calls if "-E" in call])

    # Second apply (re-apply).
    _ai_lock_macos.apply(["5.6.7.8"], "utun0")

    # Count -E calls after second apply.
    e_calls_after_second = len([call for call in fake.calls if "-E" in call])

    # No new -E call should have been made.
    assert e_calls_after_second == e_calls_after_first

    # Token should be unchanged.
    state = _ai_lock_macos._load_state()
    assert state["token"] == initial_token




def test_export_with_anchor_idempotent(fake):
    """export_with_anchor never inserts two "sushtun-ai" lines."""
    # Activate the AI lock.
    _ai_lock_macos.apply(["1.2.3.4"], "utun0")

    # A ruleset that already has the AI lock line.
    ruleset = (
        'anchor "sushtun-ai"\n'
        'anchor "com.apple/*"\n'
    )

    # Export should return it unchanged (already has the line).
    result = _ai_lock_macos.export_with_anchor(ruleset)

    # Should be identical.
    assert result == ruleset

    # Should have exactly one AI lock line.
    assert result.count('anchor "sushtun-ai"') == 1
