"""A connected tunnel never stays locked, and only the lock moves its own switch."""
from __future__ import annotations

import pytest

from xrayui import paths
from xrayui.core import ai_lock, connection, settings, xray
from xrayui.core.state import State


class Rules:
    """The OS firewall: "off", None for blocked everywhere, or the tunnel let through."""

    def __init__(self):
        self.tun, self.fail = "off", False

    def supported(self):
        return True

    def is_active(self):
        return self.tun != "off"

    def apply(self, _ips, tun):
        if self.fail:
            raise ai_lock.AiLockError("pf is busy")
        self.tun = tun

    def remove(self):
        self.tun = "off"
        return []


@pytest.fixture
def rules(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    paths.ensure_dirs()
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 localhost\n")
    backend = Rules()
    monkeypatch.setattr(ai_lock, "HOSTS_PATH", hosts)
    monkeypatch.setattr(ai_lock, "_backend", backend)
    monkeypatch.setattr(ai_lock, "_tun", None)
    monkeypatch.setattr(ai_lock, "_flush_dns", lambda: None)
    monkeypatch.setattr(ai_lock, "_start_refresh", ai_lock._stop.clear)
    monkeypatch.setattr(ai_lock, "learn_ips", lambda _servers: [])
    monkeypatch.setattr(ai_lock._ai_lock_boot, "install", lambda: None)
    monkeypatch.setattr(ai_lock._ai_lock_boot, "uninstall", lambda: None)
    monkeypatch.setattr(xray, "is_xray_running", lambda: False)
    return backend


def names_blocked():
    return ai_lock.HOSTS_BLOCK_START in ai_lock.HOSTS_PATH.read_text()


def test_the_windows_older_copy_does_not_move_the_switch(rules):
    window = settings.load()
    ai_lock.enable()
    window["tour_seen"] = True
    settings.save(window)
    assert settings.load()["firewall"]["ai_lock"] is True
    assert settings.load()["tour_seen"] is True
    window = settings.load()
    ai_lock.disable()
    settings.save(window)
    assert settings.load()["firewall"]["ai_lock"] is False


def test_saving_does_not_change_the_callers_dict(rules):
    window = settings.load()
    ai_lock.enable()
    settings.save(window)
    assert window["firewall"]["ai_lock"] is False


def test_save_then_connect_opens_the_ai_sites(rules):
    window = settings.load()
    ai_lock.enable()
    assert names_blocked() and rules.tun is None
    settings.save(window)
    ai_lock.tunnel_up("utun233", [])
    assert not names_blocked() and rules.tun == "utun233"


def test_a_leftover_lock_goes_when_the_switch_is_off(rules):
    ai_lock.enable()
    settings.save(settings.load(), ai_lock=False)
    ai_lock.tunnel_up("utun233", [])
    assert not names_blocked() and rules.tun == "off"


def test_no_lock_means_nothing_is_touched_on_connect(rules, monkeypatch):
    monkeypatch.setattr(rules, "remove", lambda: pytest.fail("nothing to remove"))
    before = ai_lock.HOSTS_PATH.stat().st_mtime_ns
    ai_lock.tunnel_up("utun233", [])
    assert ai_lock.HOSTS_PATH.stat().st_mtime_ns == before


def test_rules_that_fail_to_load_do_not_leave_the_block(rules):
    ai_lock.enable()
    rules.fail = True
    ai_lock.tunnel_up("utun233", [])
    assert not names_blocked() and rules.tun == "off"
    rules.fail = False
    ai_lock.refresh()
    assert rules.tun == "utun233"


def test_the_boot_job_leaves_a_live_tunnel_alone(rules, monkeypatch):
    settings.save(settings.load(), ai_lock=True)
    monkeypatch.setattr(State, "is_connected", lambda _s: True)
    monkeypatch.setattr(xray, "is_xray_running", lambda: True)
    ai_lock.apply_saved()
    assert not names_blocked() and rules.tun == "off"
    # A flag left by a power cut is no tunnel: the lock goes on.
    monkeypatch.setattr(xray, "is_xray_running", lambda: False)
    ai_lock.apply_saved()
    assert names_blocked() and rules.tun is None


def test_a_lock_from_another_process_is_taken_off_by_the_refresh(rules):
    ai_lock.enable()
    ai_lock.tunnel_up("utun233", [])
    ai_lock.write_hosts(True)
    ai_lock.refresh()
    assert not names_blocked()


def test_a_restarted_app_knows_the_tunnel_that_is_already_up(rules, monkeypatch):
    monkeypatch.setattr(State, "is_connected", lambda _s: True)
    monkeypatch.setattr(xray, "is_xray_running", lambda: True)
    assert connection.recover_stale() is False
    ai_lock.enable()
    assert not names_blocked() and rules.tun not in (None, "off")


def test_going_down_still_locks(rules):
    ai_lock.enable()
    ai_lock.tunnel_up("utun233", [])
    settings.save({**settings.load(), "firewall": {"enabled": False}})
    ai_lock.tunnel_down()
    assert names_blocked() and rules.tun is None
