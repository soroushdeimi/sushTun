"""What the app keeps on disk is private: 0600 files, 0700 directories."""
from __future__ import annotations

import os
import stat
import threading
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import ai_lock, render, settings, speedtest, state, xray
from xrayui.core.chains import Chain, ChainStore
from xrayui.core.profiles import Profile, ProfileStore
from xrayui.core.subscription import Subscription, SubscriptionStore

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"
PROFILE = Profile(name="p", address="a.example.com", port=443, id="u")


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    paths.ensure_dirs()
    return tmp_path


def test_a_profile_is_0600(base):
    store = ProfileStore()
    saved = store.save(PROFILE)
    assert _mode(store._path(saved.uid)) == 0o600


def test_active_txt_is_0600(base):
    store = ProfileStore()
    saved = store.save(PROFILE)
    store.set_active(saved.uid)
    assert _mode(store.dir / "active.txt") == 0o600


def test_the_profiles_directory_is_0700(base):
    ProfileStore().save(PROFILE)
    assert _mode(base / "profiles") == 0o700


def test_subscriptions_are_0600(base):
    store = SubscriptionStore()
    store.save(Subscription(name="s", url="https://sub.example/x"))
    assert _mode(store.file) == 0o600


def test_a_chain_is_0600(base):
    ChainStore().save(Chain(name="c", hops=["a", "b"]))
    assert _mode(base / "chains.json") == 0o600


def test_settings_and_its_backup_are_0600(base):
    settings.save({"tour_seen": True})
    assert _mode(base / "settings.json") == 0o600
    settings.save({"tour_seen": False})
    assert _mode(base / "settings.json.bak") == 0o600


def test_a_rendered_runtime_config_is_0600(base):
    from xrayui.core.importer import parse_vless

    out = render.build(parse_vless(
        "vless://11111111-1111-1111-1111-111111111111@203.0.113.10:443"
        "?type=tcp&security=none#x"), "en0", template_path=TEMPLATE)
    assert out == base / "config.runtime.json"
    assert _mode(out) == 0o600


def test_a_saved_state_file_is_0600(base):
    store = state.State()
    store.save_pending("en0", state.DnsState(mode="FILE", servers=["1.1.1.1"]))
    assert _mode(store._p("dns-pending.json")) == 0o600
    store.save(_iface(), "203.0.113.10", 0, state.DnsState(mode="DHCP"))
    assert _mode(store._p("connected.flag")) == 0o600


def test_learned_ips_are_0600(base, monkeypatch):
    monkeypatch.setattr(ai_lock.paths, "state_dir", lambda: base / "state")
    monkeypatch.setattr(ai_lock.socket, "getaddrinfo",
                        lambda *a: [(0, 0, 0, "", ("203.0.113.9", 0))])
    ai_lock.learn_ips([])
    assert _mode(ai_lock._state_path()) == 0o600


def test_a_speedtest_config_is_0600(base, monkeypatch):
    # Only the config write is checked: the batch's xray never opens its ports.
    monkeypatch.setattr(speedtest.paths, "state_dir", lambda: base / "state")
    monkeypatch.setattr(speedtest.paths, "xray_exe", lambda: Path("/nonexistent/xray"))
    monkeypatch.setattr(speedtest.paths, "asset_dir", lambda: base)
    monkeypatch.setattr(speedtest, "_wait_ready", lambda *a: False)
    monkeypatch.setattr(speedtest.subprocess, "Popen",
                        lambda *a, **k: _FakeProc())
    speedtest._run_batch([PROFILE], [11000], url="http://x", timeout=1,
                         iface_alias="en0", on_result=lambda *a: None,
                         cancel=threading.Event())
    assert _mode(base / "state" / "speedtest.json") == 0o600


def test_xray_log_is_created_0600(base, monkeypatch):
    # Under a umask of 0 the mode comes from the open call alone, so a
    # regression there cannot hide behind the umask.
    old = os.umask(0)
    try:
        _xray_log_is_created(base, monkeypatch)
    finally:
        os.umask(old)


def _xray_log_is_created(base, monkeypatch):
    monkeypatch.setattr(xray.paths, "log_file", lambda: base / "xray.log")
    monkeypatch.setattr(xray, "_kill_all", lambda: None)
    monkeypatch.setattr(xray.paths, "asset_dir", lambda: base)
    monkeypatch.setattr(xray.paths, "xray_exe", lambda: Path("/nonexistent/xray"))

    monkeypatch.setattr(xray.subprocess, "Popen", lambda *a, **k: _FakeProc())
    xray.XrayProcess().start(base / "cfg.json")
    assert _mode(base / "xray.log") == 0o600


def test_an_existing_xray_log_is_still_truncated(base, monkeypatch):
    log = base / "xray.log"
    log.write_text("a long previous log\n" * 100, encoding="utf-8")
    # A file that already exists keeps its mode: os.open's mode only applies
    # when the file is created.
    os.chmod(log, 0o644)
    monkeypatch.setattr(xray.paths, "log_file", lambda: log)
    monkeypatch.setattr(xray, "_kill_all", lambda: None)
    monkeypatch.setattr(xray.paths, "asset_dir", lambda: base)
    monkeypatch.setattr(xray.paths, "xray_exe", lambda: Path("/nonexistent/xray"))
    monkeypatch.setattr(xray.subprocess, "Popen", lambda *a, **k: _FakeProc())
    xray.XrayProcess().start(base / "cfg.json")
    assert log.read_text(encoding="utf-8") == ""


def _iface():
    from xrayui.core.network import Interface

    return Interface("en0", "192.168.1.5", "192.168.1.1")


class _FakeProc:
    """A child that is still running: killed on stop, never waited on twice."""

    pid = 1

    def poll(self):
        return None

    def kill(self):
        return None

    def wait(self, **k):
        return 0

    def terminate(self):
        return None
