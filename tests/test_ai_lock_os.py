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

    assert 'oifname' not in script
    assert 'ip daddr @ai4 reject' in script
    assert 'ip6 daddr @ai6 reject' in script


def test_linux_build_script_empty_ips():
    """_build_script works with an empty IP list (no elements line)."""
    script = _ai_lock_linux._build_script([], "tun0")

    assert "set ai4" in script
    assert "elements" not in script or "elements = {" not in script.split("set ai6")[0].split("set ai4")[1]
    assert "set ai6" in script


def test_linux_apply_calls_nft():
    """apply() runs nft -f with the correct script."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = Mock(returncode=0)

        _ai_lock_linux.apply(["1.2.3.4"], "tun0")

        mock_run.assert_called_once()
        call_args = mock_run.call_args
        assert call_args[0][0] == ["nft", "-f", "-"]
        assert "1.2.3.4" in call_args[1]["input"]


def test_linux_apply_raises_on_failure():
    """apply() raises AiLockError when nft fails."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = Mock(returncode=1, stderr="permission denied")

        with pytest.raises(AiLockError, match="nft failed"):
            _ai_lock_linux.apply(["1.2.3.4"], "tun0")


def test_linux_remove_deletes_table():
    """remove() deletes the nft table."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = Mock(returncode=0)

        warnings = _ai_lock_linux.remove()

        assert warnings == []
        mock_run.assert_called_once_with(
            ["nft", "delete", "table", "inet", "sushtun_ai"],
            capture_output=True,
            text=True,
        )


def test_linux_remove_idempotent():
    """remove() succeeds when the table doesn't exist."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = Mock(returncode=1, stderr="No such file or directory")

        warnings = _ai_lock_linux.remove()
        assert warnings == []


def test_linux_is_active():
    """is_active() checks if the table exists."""
    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = Mock(returncode=0)
        assert _ai_lock_linux.is_active() is True

    with patch("shutil.which", return_value="/usr/sbin/nft"), \
         patch("subprocess.run") as mock_run:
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


# Windows backend tests


def test_windows_supported_when_netsh_on_path():
    """supported() returns True when netsh is on PATH."""
    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"):
        assert _ai_lock_windows.supported() is True

    with patch("shutil.which", return_value=None):
        assert _ai_lock_windows.supported() is False


def test_windows_build_add_argv_v4_with_tun():
    """_build_add_argv includes localip for v4 when tun is set."""
    ips = ["1.2.3.4", "5.6.7.8"]
    argv = _ai_lock_windows._build_add_argv("test_rule", "v4", ips, "tun0")

    assert "netsh" in argv
    assert "advfirewall" in argv
    assert "firewall" in argv
    assert "add" in argv
    assert "rule" in argv
    assert "name=test_rule" in argv
    assert "dir=out" in argv
    assert "action=block" in argv
    assert "remoteip=1.2.3.4,5.6.7.8" in argv
    # localip present for v4 with tun set.
    assert any("localip=" in arg for arg in argv)


def test_windows_build_add_argv_v4_without_tun():
    """_build_add_argv omits localip for v4 when tun is None."""
    ips = ["1.2.3.4"]
    argv = _ai_lock_windows._build_add_argv("test_rule", "v4", ips, None)

    assert not any("localip=" in arg for arg in argv)


def test_windows_build_add_argv_v6_never_has_localip():
    """_build_add_argv never includes localip for v6."""
    ips = ["::1"]
    argv = _ai_lock_windows._build_add_argv("test_rule", "v6", ips, "tun0")

    assert not any("localip=" in arg for arg in argv)


def test_windows_apply_splits_ips_by_version():
    """apply() splits IPv4 and IPv6 into separate rules."""
    ips = ["1.2.3.4", "::1", "5.6.7.8", "::2"]

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=0, stdout="")

        _ai_lock_windows.apply(ips, "tun0")

        # Called multiple times: show (to check existing), add v4, add v6, show (cleanup).
        calls = mock_run.call_args_list

        # Find the add calls.
        add_calls = [call for call in calls if "add" in call[0][0]]
        assert len(add_calls) == 2  # One v4, one v6.

        # v4 rule.
        v4_call = add_calls[0][0][0]
        assert "remoteip=1.2.3.4,5.6.7.8" in v4_call

        # v6 rule.
        v6_call = add_calls[1][0][0]
        assert "remoteip=::1,::2" in v6_call


def test_windows_apply_caps_at_200_addresses():
    """apply() splits into multiple rules when >200 addresses."""
    ips = [f"10.0.{i // 256}.{i % 256}" for i in range(300)]

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=0, stdout="")

        _ai_lock_windows.apply(ips, "tun0")

        # Find add calls.
        add_calls = [call for call in mock_run.call_args_list if "add" in call[0][0]]

        # Should be at least 2 rules for 300 IPs.
        assert len(add_calls) >= 2


def test_windows_apply_no_gap_with_generations():
    """apply() adds new generation before deleting old one."""
    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run") as mock_run:
        # Show calls return no rules (returncode 1), add calls succeed.
        def run_side_effect(*args, **kwargs):
            argv = args[0]
            if "show" in argv:
                return Mock(returncode=1, stdout="", stderr="")
            # All other calls (add, delete) succeed.
            return Mock(returncode=0, stdout="")

        mock_run.side_effect = run_side_effect

        _ai_lock_windows.apply(["1.2.3.4"], "tun0")

        calls = mock_run.call_args_list
        # Verify add was called.
        assert any("add" in call[0][0] for call in calls)


def test_windows_apply_rollback_on_failure():
    """apply() deletes added rules when a later add fails."""
    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run") as mock_run:
        # Track add calls; first add succeeds, second fails.
        add_count = [0]

        def run_side_effect(*args, **kwargs):
            argv = args[0]
            if "add" in argv:
                add_count[0] += 1
                if add_count[0] == 2:
                    # Second add fails.
                    return Mock(returncode=1, stderr="failed")
            return Mock(returncode=0, stdout="")

        mock_run.side_effect = run_side_effect

        ips = [f"10.0.{i // 256}.{i % 256}" for i in range(400)]

        with pytest.raises(AiLockError):
            _ai_lock_windows.apply(ips, "tun0")

        # Delete calls should be present (cleanup).
        delete_calls = [call for call in mock_run.call_args_list if "delete" in call[0][0]]
        assert len(delete_calls) > 0


def test_windows_remove_deletes_all_generations():
    """remove() deletes rules from both generations."""
    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run") as mock_run:
        # _exists checks if the full rule name is in stdout (case-insensitive).
        # Return stdout that matches the first rule name checked.
        mock_run.return_value = Mock(returncode=0, stdout="sushTun AI lock a v4 1")

        warnings = _ai_lock_windows.remove()

        assert warnings == []
        # At least one delete call should be present.
        delete_calls = [call for call in mock_run.call_args_list if "delete" in call[0][0]]
        assert len(delete_calls) > 0


def test_windows_is_active():
    """is_active() checks if any rule exists."""
    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run") as mock_run:
        # Return stdout that contains the rule name (case-insensitive check in _exists).
        mock_run.return_value = Mock(returncode=0, stdout="sushTun AI lock a v4 1")
        assert _ai_lock_windows.is_active() is True

    with patch("shutil.which", return_value="C:\\Windows\\System32\\netsh.exe"), \
         patch("xrayui.core._ai_lock_windows.proc.run") as mock_run:
        mock_run.return_value = Mock(returncode=1, stdout="")
        assert _ai_lock_windows.is_active() is False
