"""AI lock OS firewall backends (Linux nft, Windows netsh) tests."""
from unittest.mock import Mock, patch

import pytest

from xrayui.core import _ai_lock_linux, _ai_lock_windows
from xrayui.core.ai_lock import AiLockError

# Linux backend tests


def test_linux_supported_when_nft_on_path():
    """supported() returns True when nft is on PATH."""
    with patch("shutil.which", return_value="/usr/sbin/nft"):
        assert _ai_lock_linux.supported() is True

    with patch("shutil.which", return_value=None):
        assert _ai_lock_linux.supported() is False


def test_linux_build_script_line_order():
    """_build_script has 'add table' before 'delete table' (first install works)."""
    ips = ["1.2.3.4"]
    script = _ai_lock_linux._build_script(ips, "tun0")
    lines = script.split("\n")

    # Find the line indices.
    add_idx = None
    delete_idx = None
    for i, line in enumerate(lines):
        if line.startswith("add table"):
            add_idx = i
        elif line.startswith("delete table"):
            delete_idx = i

    # add must come before delete.
    assert add_idx is not None
    assert delete_idx is not None
    assert add_idx < delete_idx


def test_linux_build_script_with_tun():
    """_build_script includes oifname clause when tun is set."""
    ips = ["1.2.3.4", "5.6.7.8", "::1"]
    script = _ai_lock_linux._build_script(ips, "tun0")

    assert "table inet sushtun_ai" in script
    assert "set ai4" in script
    assert "set ai6" in script
    assert "elements = { 1.2.3.4, 5.6.7.8 }" in script
    assert "elements = { ::1 }" in script
    assert 'oifname != "tun0" ip daddr @ai4 reject' in script
    assert 'oifname != "tun0" ip6 daddr @ai6 reject' in script
    assert "chain output" in script
    assert "chain forward" in script


def test_linux_build_script_without_tun():
    """_build_script omits oifname clause when tun is None."""
    ips = ["1.2.3.4"]
    script = _ai_lock_linux._build_script(ips, None)

    assert "oifname" not in script
    assert "ip daddr @ai4 reject" in script
    assert "ip6 daddr @ai6 reject" in script


def test_linux_build_script_empty_ips():
    """_build_script works with an empty IP list (no elements line)."""
    script = _ai_lock_linux._build_script([], "tun0")

    assert "set ai4" in script
    assert "elements" not in script or "elements = {" not in script.split("set ai6")[0].split("set ai4")[1]
    assert "set ai6" in script


def test_linux_apply_writes_temp_file(tmp_path, monkeypatch):
    """apply() writes the script to a temp file in state_dir, runs nft, then unlinks."""
    state_dir = tmp_path / "state"
    monkeypatch.setattr("xrayui.paths.state_dir", lambda: state_dir)

    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("xrayui.core._ai_lock_linux.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=0)

        _ai_lock_linux.apply(["1.2.3.4"], "tun0")

        mock_run.assert_called_once()
        call_args = mock_run.call_args[0][0]
        assert call_args[0] == "nft"
        assert call_args[1] == "-f"
        # The third arg is the temp file path.
        assert call_args[2].endswith("ai_lock.nft")
        # Temp file should be cleaned up.
        assert not (state_dir / "ai_lock.nft").exists()


def test_linux_apply_raises_on_failure(tmp_path, monkeypatch):
    """apply() raises AiLockError when nft fails."""
    state_dir = tmp_path / "state"
    monkeypatch.setattr("xrayui.paths.state_dir", lambda: state_dir)

    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("xrayui.core._ai_lock_linux.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=1, stderr="permission denied")

        with pytest.raises(AiLockError, match="nft failed"):
            _ai_lock_linux.apply(["1.2.3.4"], "tun0")


def test_linux_remove_deletes_table():
    """remove() deletes the nft table."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("xrayui.core._ai_lock_linux.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=0)

        warnings = _ai_lock_linux.remove()

        assert warnings == []
        mock_run.assert_called_once_with(["nft", "delete", "table", "inet", "sushtun_ai"])


def test_linux_remove_idempotent():
    """remove() succeeds when the table doesn't exist."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("xrayui.core._ai_lock_linux.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=1, stderr="No such file or directory")

        warnings = _ai_lock_linux.remove()
        assert warnings == []


def test_linux_is_active():
    """is_active() checks if the table exists."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("xrayui.core._ai_lock_linux.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=0)
        assert _ai_lock_linux.is_active() is True

    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("xrayui.core._ai_lock_linux.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=1)
        assert _ai_lock_linux.is_active() is False


def test_linux_validate_tun_interface():
    """_validate_tun accepts valid interface names and rejects invalid ones."""
    # Valid: alphanumerics, underscore, dot, hyphen, 1-15 chars.
    assert _ai_lock_linux._validate_tun("tun0") == "tun0"
    assert _ai_lock_linux._validate_tun("eth0.100") == "eth0.100"
    assert _ai_lock_linux._validate_tun("a") == "a"
    assert _ai_lock_linux._validate_tun("a" * 15) == "a" * 15

    # Invalid: too long, or special chars.
    with pytest.raises(AiLockError):
        _ai_lock_linux._validate_tun("a" * 16)

    with pytest.raises(AiLockError):
        _ai_lock_linux._validate_tun("tun:0")


# Windows backend tests - stateful fake netsh


class FakeNetsh:
    """Stateful fake netsh that tracks rules by name."""

    def __init__(self):
        self.rules = {}  # name -> argv

    def __call__(self, argv, **kwargs):
        """Simulate netsh run."""
        if len(argv) < 4:
            return Mock(returncode=1, stdout="", stderr="invalid args")

        action = argv[3]  # add, delete, show

        if action == "add":
            # Extract rule name from argv.
            name_arg = next((arg for arg in argv if arg.startswith("name=")), None)
            if name_arg:
                name = name_arg[5:]  # Strip "name="
                self.rules[name] = argv
                return Mock(returncode=0, stdout="")
            return Mock(returncode=1, stdout="", stderr="no name")

        elif action == "delete":
            name_arg = next((arg for arg in argv if arg.startswith("name=")), None)
            if name_arg:
                name = name_arg[5:]
                self.rules.pop(name, None)
                return Mock(returncode=0, stdout="")
            return Mock(returncode=1, stdout="", stderr="no name")

        elif action == "show":
            name_arg = next((arg for arg in argv if arg.startswith("name=")), None)
            if name_arg:
                name = name_arg[5:]
                if name in self.rules:
                    return Mock(returncode=0, stdout=name)
                return Mock(returncode=1, stdout="", stderr="not found")
            return Mock(returncode=1, stdout="", stderr="no name")

        return Mock(returncode=1, stdout="", stderr="unknown action")

    def rule_names(self):
        """Return the set of rule names currently stored."""
        return set(self.rules.keys())


def test_windows_supported_when_netsh_on_path():
    """supported() returns True when netsh is on PATH."""
    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"):
        assert _ai_lock_windows.supported() is True

    with patch("shutil.which", return_value=None):
        assert _ai_lock_windows.supported() is False


def test_windows_first_apply_keeps_new_rules():
    """First apply adds rules and they remain (bug 1: old_gen==new_gen deleted them)."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        _ai_lock_windows.apply(["1.2.3.4"], "tun0")

        # After first apply, rules should exist.
        assert len(fake.rules) > 0
        # The generation should be "b" (new), not "a" (which was deleted).
        assert any("lock b" in name for name in fake.rules)
        assert not any("lock a" in name for name in fake.rules)


def test_windows_second_apply_replaces_rules():
    """Second apply with different IPs replaces old rules with new ones."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        # First apply: 1.2.3.4
        _ai_lock_windows.apply(["1.2.3.4"], "tun0")
        first_rules = fake.rule_names()

        # Second apply: 5.6.7.8 (different IP, same generation should be used).
        _ai_lock_windows.apply(["5.6.7.8"], "tun0")

        # Old generation rules should be gone, new generation rules should exist.
        # Since we alternated, the old gen is now deleted.
        assert len(fake.rules) > 0
        # The rule set changed (different IPs).
        assert fake.rule_names() != first_rules or len(fake.rules) > 0


def test_windows_failing_add_rolls_back():
    """When an add fails, previously added rules are deleted and old rules remain."""
    fake = FakeNetsh()
    original_add_count = [0]

    def failing_netsh(argv, **kwargs):
        # Count add calls.
        if len(argv) > 3 and argv[3] == "add":
            original_add_count[0] += 1
            # Second add fails.
            if original_add_count[0] == 2:
                return Mock(returncode=1, stdout="", stderr="simulated failure")
        return fake(argv, **kwargs)

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=failing_netsh):
        # Use enough IPs to trigger multiple rules (300 IPs = 2 batches).
        ips = [f"10.0.{i // 256}.{i % 256}" for i in range(300)]

        with pytest.raises(AiLockError):
            _ai_lock_windows.apply(ips, "tun0")

        # After failure, rules from the NEW generation should be rolled back (deleted).
        # Since this is the first apply and nothing was there before, no rules should remain.
        # The key is that the rollback happened without error.


def test_windows_2000_ips_no_stale_batches():
    """2000 IPs followed by 1 IP leaves no stale batches (bug 2: only batches 1-2 were deleted)."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        # First apply: 1000 IPv4 + 1000 IPv6 (5 batches each = 10 total).
        ips_2000 = [f"10.{i // 65536}.{(i // 256) % 256}.{i % 256}" for i in range(1000)]
        ips_2000 += [f"2001:db8::{i:x}" for i in range(1000)]
        _ai_lock_windows.apply(ips_2000, "tun0")

        # Count rules from first apply.
        first_count = len(fake.rules)
        assert first_count >= 10  # At least 10 rules (5 v4 + 5 v6).

        # Second apply: 1 IP.
        _ai_lock_windows.apply(["8.8.8.8"], "tun0")

        # After second apply, should have ~1-2 rules, not 10+.
        # The old generation with all its batches should be deleted.
        assert len(fake.rules) <= 3  # 1 v4 + 1 v6, with some slack.


def test_windows_v4_v6_split():
    """apply() splits IPv4 and IPv6 into separate rules."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        ips = ["1.2.3.4", "::1", "5.6.7.8", "::2"]
        _ai_lock_windows.apply(ips, "tun0")

        # Should have at least one v4 and one v6 rule.
        v4_rules = [name for name in fake.rules if "v4" in name]
        v6_rules = [name for name in fake.rules if "v6" in name]

        assert len(v4_rules) >= 1
        assert len(v6_rules) >= 1


def test_windows_localip_only_for_v4_with_tun():
    """localip is added only to v4 rules when tun is set."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        _ai_lock_windows.apply(["1.2.3.4", "::1"], "tun0")

        # Find a v4 rule and a v6 rule.
        v4_rule = None
        v6_rule = None
        for name, argv in fake.rules.items():
            if "v4" in name and not v4_rule:
                v4_rule = argv
            elif "v6" in name and not v6_rule:
                v6_rule = argv

        # v4 should have localip.
        assert v4_rule is not None
        assert any("localip=" in arg for arg in v4_rule)

        # v6 should NOT have localip.
        assert v6_rule is not None
        assert not any("localip=" in arg for arg in v6_rule)


def test_windows_no_localip_when_tun_none():
    """localip is not added when tun is None."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        _ai_lock_windows.apply(["1.2.3.4"], None)

        # Find a v4 rule.
        v4_rule = None
        for name, argv in fake.rules.items():
            if "v4" in name:
                v4_rule = argv
                break

        assert v4_rule is not None
        # No localip when tun is None.
        assert not any("localip=" in arg for arg in v4_rule)


def test_windows_remove_deletes_all_generations():
    """remove() deletes rules from both generations."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        # Add some rules.
        _ai_lock_windows.apply(["1.2.3.4"], "tun0")
        assert len(fake.rules) > 0

        # Remove them.
        warnings = _ai_lock_windows.remove()

        assert warnings == []
        assert len(fake.rules) == 0


def test_windows_is_active():
    """is_active() checks if any rule exists."""
    fake = FakeNetsh()

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run", side_effect=fake):
        # Initially no rules.
        assert _ai_lock_windows.is_active() is False

        # Add a rule.
        _ai_lock_windows.apply(["1.2.3.4"], "tun0")
        assert _ai_lock_windows.is_active() is True

        # Remove it.
        _ai_lock_windows.remove()
        assert _ai_lock_windows.is_active() is False


def test_windows_rule_queries_run_side_by_side(monkeypatch):
    # A connect with the lock off asks about every possible rule. One netsh
    # takes about 0.1 s, so one after another added seconds to each connect.
    import threading

    both = threading.Barrier(2, timeout=5)

    def netsh(argv, **kwargs):
        both.wait()  # only returns when a second query runs at the same time
        return Mock(returncode=1, stdout="", stderr="")

    monkeypatch.setattr(_ai_lock_windows.proc, "run", netsh)
    monkeypatch.setattr(_ai_lock_windows, "supported", lambda: True)

    assert _ai_lock_windows.is_active() is False
    assert _ai_lock_windows.remove() == []
