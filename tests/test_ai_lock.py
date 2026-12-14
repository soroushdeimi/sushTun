"""AI lock: layer A (names) and layer B (IP learning) tests."""
import json
import socket
from pathlib import Path
from unittest.mock import patch

import pytest

from xrayui.core import ai_lock


def test_blocked_names_includes_all_lists():
    """blocked_names returns both IP_HOSTS and NAME_ONLY_HOSTS plus strict list."""
    with patch.object(ai_lock, "settings") as mock_settings:
        mock_settings.load.return_value = {"strict": {"ai_protect": True, "domains": []}}
        names = ai_lock.blocked_names()

        # All IP_HOSTS present.
        for name in ai_lock.IP_HOSTS:
            assert name in names

        # All NAME_ONLY_HOSTS present.
        for name in ai_lock.NAME_ONLY_HOSTS:
            assert name in names

        # Strict list is included (with ai_protect=True, the curated list is added).
        assert "openai.com" in names
        assert "anthropic.com" in names


def test_hosts_with_block_adds_block_once():
    """hosts_with_block inserts the block at the end, idempotent."""
    original = "127.0.0.1 localhost\n"
    with patch.object(ai_lock, "blocked_names", return_value=["example.com"]):
        blocked = ai_lock.hosts_with_block(original)

        lines = blocked.splitlines()
        assert lines[0] == "127.0.0.1 localhost"
        assert ai_lock.HOSTS_BLOCK_START in lines
        assert ai_lock.HOSTS_BLOCK_END in lines
        assert "0.0.0.0 example.com" in lines
        assert ":: example.com" in lines

        # Second call returns the same (idempotent).
        assert ai_lock.hosts_with_block(blocked) == blocked


def test_hosts_with_block_preserves_original():
    """hosts_with_block keeps all original lines byte-for-byte."""
    original = "# comment\r\n192.168.1.1 router\r\n"
    with patch.object(ai_lock, "blocked_names", return_value=[]):
        blocked = ai_lock.hosts_with_block(original)

        # Original lines preserved (with \r\n).
        assert "# comment\r\n" in blocked
        assert "192.168.1.1 router\r\n" in blocked


def test_hosts_without_block_removes_block():
    """hosts_without_block removes the entire block, idempotent."""
    text = """127.0.0.1 localhost
# >>> sushtun-ai-lock >>>
0.0.0.0 example.com
:: example.com
# <<< sushtun-ai-lock <<<
192.168.1.1 router
"""
    removed = ai_lock.hosts_without_block(text)

    assert ai_lock.HOSTS_BLOCK_START not in removed
    assert ai_lock.HOSTS_BLOCK_END not in removed
    assert "0.0.0.0 example.com" not in removed
    assert "127.0.0.1 localhost" in removed
    assert "192.168.1.1 router" in removed

    # Second call returns the same (idempotent).
    assert ai_lock.hosts_without_block(removed) == removed


def test_hosts_without_block_preserves_rest():
    """hosts_without_block keeps everything outside the block."""
    text = """# first line
# >>> sushtun-ai-lock >>>
0.0.0.0 test.com
# <<< sushtun-ai-lock <<<
# last line
"""
    removed = ai_lock.hosts_without_block(text)
    lines = removed.splitlines()

    assert "# first line" in lines
    assert "# last line" in lines
    assert len(lines) == 2


def test_write_hosts_atomic_refuses_symlink(tmp_path):
    """write_hosts refuses to write to a symlink."""
    hosts = tmp_path / "hosts"
    link = tmp_path / "hosts_link"
    hosts.write_text("original\n")
    link.symlink_to(hosts)

    with patch.object(ai_lock, "HOSTS_PATH", link):
        with pytest.raises(ai_lock.AiLockError):
            ai_lock.write_hosts(blocked=True)


def test_write_hosts_blocked(tmp_path):
    """write_hosts adds the block when blocked=True."""
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 localhost\n")

    with patch.object(ai_lock, "HOSTS_PATH", hosts):
        with patch.object(ai_lock, "blocked_names", return_value=["test.com"]):
            ai_lock.write_hosts(blocked=True)

        content = hosts.read_text()
        assert ai_lock.HOSTS_BLOCK_START in content
        assert "0.0.0.0 test.com" in content
        assert ":: test.com" in content


def test_write_hosts_unblocked(tmp_path):
    """write_hosts removes the block when blocked=False."""
    hosts = tmp_path / "hosts"
    hosts.write_text("""127.0.0.1 localhost
# >>> sushtun-ai-lock >>>
0.0.0.0 test.com
# <<<
""")

    with patch.object(ai_lock, "HOSTS_PATH", hosts):
        ai_lock.write_hosts(blocked=False)

        content = hosts.read_text()
        assert ai_lock.HOSTS_BLOCK_START not in content
        assert "0.0.0.0 test.com" not in content
        assert "127.0.0.1 localhost" in content


def test_learn_ips_resolves_and_filters(tmp_path):
    """learn_ips resolves IP_HOSTS, keeps global IPs, drops server IPs."""
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    with patch("xrayui.paths.state_dir", return_value=state_dir):
        # Fake getaddrinfo: return a global IP and a private IP.
        def fake_getaddrinfo(name, port, family, socktype):
            if name == "api.openai.com":
                return [
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.0.1", 0)),
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.1", 0)),
                ]
            elif name == "claude.ai":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("160.79.104.10", 0))]
            else:
                raise socket.gaierror("Name or service not known")

        with patch.object(ai_lock.socket, "getaddrinfo", side_effect=fake_getaddrinfo):
            server_ips = ["203.0.113.50"]  # Not in the fake results.
            learned = ai_lock.learn_ips(server_ips)

            assert "104.18.0.1" in learned
            assert "160.79.104.10" in learned
            # Private IP filtered out.
            assert "192.168.1.1" not in learned

            # Saved to disk.
            state_file = state_dir / "ai_lock.json"
            assert state_file.exists()
            data = json.loads(state_file.read_text())
            assert set(data["ips"]) == set(learned)


def test_learn_ips_merges_with_saved(tmp_path):
    """learn_ips merges newly resolved IPs with previously saved ones."""
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    state_file = state_dir / "ai_lock.json"
    state_file.write_text(json.dumps({"ips": ["1.2.3.4", "5.6.7.8"]}))

    with patch("xrayui.paths.state_dir", return_value=state_dir):
        def fake_getaddrinfo(name, port, family, socktype):
            if name == "api.openai.com":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("9.9.9.9", 0))]
            raise socket.gaierror("not found")

        with patch.object(ai_lock.socket, "getaddrinfo", side_effect=fake_getaddrinfo):
            learned = ai_lock.learn_ips([])

            # Saved IPs preserved, new IP added.
            assert "1.2.3.4" in learned
            assert "5.6.7.8" in learned
            assert "9.9.9.9" in learned


def test_learn_ips_caps_at_max(tmp_path):
    """learn_ips caps the result at MAX_LEARNED_IPS."""
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    # Pre-load more than the cap.
    existing = [f"10.0.{i // 256}.{i % 256}" for i in range(2500)]
    state_file = state_dir / "ai_lock.json"
    state_file.write_text(json.dumps({"ips": existing}))

    with patch("xrayui.paths.state_dir", return_value=state_dir):
        with patch.object(ai_lock.socket, "getaddrinfo", side_effect=socket.gaierror):
            learned = ai_lock.learn_ips([])

            assert len(learned) <= ai_lock.MAX_LEARNED_IPS


def test_learn_ips_skips_server_ips(tmp_path):
    """learn_ips drops any IP that is in server_ips."""
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    with patch("xrayui.paths.state_dir", return_value=state_dir):
        def fake_getaddrinfo(name, port, family, socktype):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.0.1", 0))]

        with patch.object(ai_lock.socket, "getaddrinfo", side_effect=fake_getaddrinfo):
            # Server IP is the same as the resolved AI IP.
            learned = ai_lock.learn_ips(["104.18.0.1"])
            assert "104.18.0.1" not in learned


def test_learn_ips_skips_unresolvable_names(tmp_path):
    """learn_ips skips a name that fails to resolve."""
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    with patch("xrayui.paths.state_dir", return_value=state_dir):
        def fake_getaddrinfo(name, port, family, socktype):
            if name == "api.openai.com":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.0.1", 0))]
            raise socket.gaierror("not found")

        with patch.object(ai_lock.socket, "getaddrinfo", side_effect=fake_getaddrinfo):
            learned = ai_lock.learn_ips([])

            # One resolved, others failed; result contains only the good one.
            assert "104.18.0.1" in learned


def test_write_hosts_preserves_file_mode(tmp_path):
    """write_hosts preserves the original file mode (fix 1)."""
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 localhost\n")
    hosts.chmod(0o644)

    with patch.object(ai_lock, "HOSTS_PATH", hosts):
        with patch.object(ai_lock, "blocked_names", return_value=[]):
            ai_lock.write_hosts(blocked=True)

        # After write, the mode is still 0o644 (not 0o600 from mkstemp).
        mode = hosts.stat().st_mode & 0o777
        assert mode == 0o644


def test_hosts_with_block_crlf_line_endings():
    """hosts_with_block uses CRLF when the text contains CRLF (fix 2)."""
    original = "127.0.0.1 localhost\r\n"
    with patch.object(ai_lock, "blocked_names", return_value=["example.com"]):
        blocked = ai_lock.hosts_with_block(original)

        # Block should use CRLF.
        assert ai_lock.HOSTS_BLOCK_START in blocked
        assert "0.0.0.0 example.com\r\n" in blocked
        assert ":: example.com\r\n" in blocked

        # No LF-only lines in the block.
        lines_in_block = blocked.split(ai_lock.HOSTS_BLOCK_START)[1].split(ai_lock.HOSTS_BLOCK_END)[0]
        assert "\n" in lines_in_block  # CRLF contains LF.
        assert not any(line.endswith("\n") and not line.endswith("\r\n") for line in lines_in_block.splitlines())


def test_write_hosts_preserves_crlf(tmp_path):
    """write_hosts preserves CRLF line endings byte-for-byte (fix 2)."""
    hosts = tmp_path / "hosts"
    hosts.write_bytes(b"127.0.0.1 localhost\r\n192.168.1.1 router\r\n")

    with patch.object(ai_lock, "HOSTS_PATH", hosts):
        with patch.object(ai_lock, "blocked_names", return_value=["test.com"]):
            ai_lock.write_hosts(blocked=True)

        content = hosts.read_bytes()
        # CRLF preserved.
        assert b"127.0.0.1 localhost\r\n" in content
        assert b"192.168.1.1 router\r\n" in content
        assert ai_lock.HOSTS_BLOCK_START.encode() in content

        # Remove block, CRLF still preserved.
        ai_lock.write_hosts(blocked=False)
        content = hosts.read_bytes()
        assert content == b"127.0.0.1 localhost\r\n192.168.1.1 router\r\n"


def test_hosts_path_platform_specific():
    """HOSTS_PATH is set correctly for the current platform (fix 3)."""
    import os
    import sys

    if sys.platform == "win32":
        # Windows: SystemRoot/System32/drivers/etc/hosts.
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        expected = Path(system_root) / "System32/drivers/etc/hosts"
        assert ai_lock.HOSTS_PATH == expected
    else:
        # Unix: /etc/hosts.
        assert ai_lock.HOSTS_PATH == Path("/etc/hosts")


def test_hosts_with_block_rebuilds_existing_block():
    """hosts_with_block rebuilds an existing block so a changed domain list applies (fix 4)."""
    with patch.object(ai_lock, "blocked_names", return_value=["example.com"]):
        text1 = ai_lock.hosts_with_block("127.0.0.1 localhost\n")
        assert "0.0.0.0 example.com" in text1

        # Change the domain list and rebuild.
        with patch.object(ai_lock, "blocked_names", return_value=["different.com"]):
            text2 = ai_lock.hosts_with_block(text1)

            # Old domain removed, new domain added.
            assert "0.0.0.0 example.com" not in text2
            assert "0.0.0.0 different.com" in text2

            # Only one block present.
            assert text2.count(ai_lock.HOSTS_BLOCK_START) == 1


def test_learn_ips_removes_server_from_saved_and_prioritizes_fresh(tmp_path):
    """learn_ips removes server IPs from saved and keeps fresh IPs first when over cap (fix 6)."""
    state_dir = tmp_path / "state"
    state_dir.mkdir()

    # Pre-load saved IPs including one that will become a server IP.
    state_file = state_dir / "ai_lock.json"
    saved_ips = ["1.1.1.1", "2.2.2.2", "3.3.3.3"]
    state_file.write_text(json.dumps({"ips": saved_ips}))

    with patch("xrayui.paths.state_dir", return_value=state_dir):
        def fake_getaddrinfo(name, port, family, socktype):
            if name == "api.openai.com":
                # Returns a fresh IP and one that was already saved.
                return [
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("4.4.4.4", 0)),
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 0)),
                ]
            raise socket.gaierror("not found")

        with patch.object(ai_lock.socket, "getaddrinfo", side_effect=fake_getaddrinfo):
            # 1.1.1.1 is a server IP, so it should be removed from saved.
            # 4.4.4.4 is fresh, 2.2.2.2 and 3.3.3.3 are saved.
            learned = ai_lock.learn_ips(["1.1.1.1"])

            # 1.1.1.1 removed (was a server IP).
            assert "1.1.1.1" not in learned
            # Fresh IP (4.4.4.4) present.
            assert "4.4.4.4" in learned
            # Saved IPs (2.2.2.2, 3.3.3.3) preserved.
            assert "2.2.2.2" in learned
            assert "3.3.3.3" in learned

            # Fresh IP should come first in the list (before saved).
            assert learned[0] == "4.4.4.4"
