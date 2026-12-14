"""Boot persistence tests: the systemd unit, the LaunchDaemon, and the wiring.

Everything is redirected to tmp paths and systemctl is faked; nothing touches
the real /etc or /Library.
"""
from __future__ import annotations

import plistlib
import subprocess
import sys

import pytest

from xrayui.core import _ai_lock_boot, ai_lock


@pytest.fixture
def fake_proc(monkeypatch):
    """Records proc.run calls; never spawns a process."""
    calls: list[list[str]] = []
    results: list[subprocess.CompletedProcess] = []

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        result = results.pop(0) if results else subprocess.CompletedProcess(
            argv, 0, stdout="", stderr=""
        )
        return result

    monkeypatch.setattr(_ai_lock_boot.proc, "run", fake_run)
    return calls, results


def _lock_env(tmp_path, monkeypatch):
    """The AI lock API with hosts/state/settings redirected and backend faked."""
    (tmp_path / "appdata").mkdir()
    monkeypatch.setattr(ai_lock.paths, "base_dir", lambda: tmp_path / "appdata")
    monkeypatch.setattr(ai_lock.paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(ai_lock, "HOSTS_PATH", tmp_path / "hosts")
    (tmp_path / "hosts").write_text("127.0.0.1 localhost\n", encoding="utf-8")
    monkeypatch.setattr(ai_lock, "_backend", _FakeBackend())
    monkeypatch.setattr(ai_lock.proc, "run", lambda argv, **kw: subprocess.CompletedProcess(
        argv, 0, stdout="", stderr=""))


def test_argv_replaces_the_restore_flag(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "/opt/sushTun/sushTun")
    argv = _ai_lock_boot._argv()
    assert argv[-1] == "--ai-lock-apply"
    assert argv[0] == "/opt/sushTun/sushTun"


def test_install_windows_is_a_noop(monkeypatch, tmp_path, fake_proc):
    calls, _ = fake_proc
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(_ai_lock_boot, "UNIT_PATH", tmp_path / "unit.service")
    monkeypatch.setattr(_ai_lock_boot, "PLIST_PATH", tmp_path / "daemon.plist")
    _ai_lock_boot.install()
    assert calls == []
    assert not (_ai_lock_boot.UNIT_PATH.exists() or _ai_lock_boot.PLIST_PATH.exists())


def test_install_macos_writes_a_launch_daemon(monkeypatch, tmp_path, fake_proc):
    calls, _ = fake_proc
    monkeypatch.setattr(sys, "platform", "darwin")
    plist = tmp_path / "com.soroushdeimi.sushtun.ailock.plist"
    monkeypatch.setattr(_ai_lock_boot, "PLIST_PATH", plist)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "/opt/sushTun/sushTun")

    _ai_lock_boot.install()

    data = plistlib.loads(plist.read_bytes())
    assert data["Label"] == "com.soroushdeimi.sushtun.ailock"
    assert data["RunAtLoad"] is True
    assert data["ProgramArguments"][-1] == "--ai-lock-apply"
    assert plist.stat().st_mode & 0o777 == 0o644  # launchd skips a writable one
    assert calls == []  # launchd loads daemons in this directory by itself


def test_install_linux_writes_a_unit_and_enables_it(monkeypatch, tmp_path, fake_proc):
    calls, _ = fake_proc
    monkeypatch.setattr(sys, "platform", "linux")
    unit = tmp_path / "sushtun-ai-lock.service"
    monkeypatch.setattr(_ai_lock_boot, "UNIT_PATH", unit)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "/opt/sushTun/sushTun")

    _ai_lock_boot.install()

    text = unit.read_text(encoding="utf-8")
    assert "Description=sushTun AI lock" in text
    assert "Before=network-pre.target" in text
    assert "Wants=network-pre.target" in text
    assert "Type=oneshot" in text
    assert 'ExecStart="/opt/sushTun/sushTun" "--ai-lock-apply"' in text
    assert "WantedBy=multi-user.target" in text
    assert unit.stat().st_mode & 0o777 == 0o644
    assert calls == [["systemctl", "enable", "sushtun-ai-lock.service"]]


def test_install_linux_raises_when_enable_fails(monkeypatch, tmp_path, fake_proc):
    _, results = fake_proc
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(_ai_lock_boot, "UNIT_PATH", tmp_path / "sushtun-ai-lock.service")
    results.append(subprocess.CompletedProcess([], 1, stdout="", stderr="no dbus"))

    with pytest.raises(RuntimeError, match="no dbus"):
        _ai_lock_boot.install()


def test_install_macos_refuses_a_symlink(monkeypatch, tmp_path, fake_proc):
    monkeypatch.setattr(sys, "platform", "darwin")
    target = tmp_path / "elsewhere"
    target.write_text("x")
    plist = tmp_path / "daemon.plist"
    plist.symlink_to(target)
    monkeypatch.setattr(_ai_lock_boot, "PLIST_PATH", plist)

    with pytest.raises(RuntimeError):
        _ai_lock_boot.install()
    assert target.read_text() == "x"


def test_install_linux_refuses_a_symlink(monkeypatch, tmp_path, fake_proc):
    monkeypatch.setattr(sys, "platform", "linux")
    target = tmp_path / "elsewhere"
    target.write_text("x")
    unit = tmp_path / "sushtun-ai-lock.service"
    unit.symlink_to(target)
    monkeypatch.setattr(_ai_lock_boot, "UNIT_PATH", unit)

    with pytest.raises(RuntimeError):
        _ai_lock_boot.install()
    assert target.read_text() == "x"


def test_uninstall_windows_is_a_noop(monkeypatch, tmp_path, fake_proc):
    calls, _ = fake_proc
    monkeypatch.setattr(sys, "platform", "win32")
    unit = tmp_path / "sushtun-ai-lock.service"
    unit.write_text("[Unit]")
    monkeypatch.setattr(_ai_lock_boot, "UNIT_PATH", unit)
    _ai_lock_boot.uninstall()
    assert calls == []
    assert unit.exists()


def test_uninstall_macos_removes_the_daemon(monkeypatch, tmp_path, fake_proc):
    calls, _ = fake_proc
    monkeypatch.setattr(sys, "platform", "darwin")
    plist = tmp_path / "daemon.plist"
    plist.write_text("x")
    monkeypatch.setattr(_ai_lock_boot, "PLIST_PATH", plist)
    _ai_lock_boot.uninstall()
    assert not plist.exists()
    assert calls == []


def test_uninstall_linux_disables_and_removes_the_unit(monkeypatch, tmp_path, fake_proc):
    calls, _ = fake_proc
    monkeypatch.setattr(sys, "platform", "linux")
    unit = tmp_path / "sushtun-ai-lock.service"
    unit.write_text("[Unit]")
    monkeypatch.setattr(_ai_lock_boot, "UNIT_PATH", unit)
    _ai_lock_boot.uninstall()
    assert calls == [["systemctl", "disable", "sushtun-ai-lock.service"]]
    assert not unit.exists()


def test_uninstall_linux_without_a_unit_is_a_noop(monkeypatch, tmp_path, fake_proc):
    calls, _ = fake_proc
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(_ai_lock_boot, "UNIT_PATH", tmp_path / "absent.service")
    _ai_lock_boot.uninstall()
    assert calls == []


def test_enable_installs_boot_persistence(monkeypatch, tmp_path):
    calls: list[str] = []
    monkeypatch.setattr(_ai_lock_boot, "install", lambda: calls.append("install"))
    monkeypatch.setattr(ai_lock._ai_lock_boot, "uninstall", lambda: calls.append("uninstall"))
    _lock_env(tmp_path, monkeypatch)

    ai_lock.enable()

    assert calls == ["install"]
    assert ai_lock.is_enabled() is True


def test_disable_removes_boot_persistence(monkeypatch, tmp_path):
    calls: list[str] = []
    monkeypatch.setattr(_ai_lock_boot, "uninstall", lambda: calls.append("uninstall"))
    _lock_env(tmp_path, monkeypatch)

    warnings = ai_lock.disable()

    assert calls == ["uninstall"]
    assert warnings == []
    assert ai_lock.is_enabled() is False


def test_disable_warns_when_boot_persistence_fails(monkeypatch, tmp_path):
    def boom():
        raise RuntimeError("permission denied")

    monkeypatch.setattr(_ai_lock_boot, "uninstall", boom)
    _lock_env(tmp_path, monkeypatch)

    warnings = ai_lock.disable()

    assert any("boot persistence" in w and "permission denied" in w for w in warnings)


class _FakeBackend:
    """apply/remove no-op so the AI lock state paths run without a system."""

    def supported(self):
        return True

    def is_active(self):
        return False

    def apply(self, ips, tun):
        pass

    def remove(self):
        return []
