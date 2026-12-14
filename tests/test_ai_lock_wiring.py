"""AI lock wiring in the connect/disconnect flow and in render.

Proves the lock is released once the tunnel routes are up (and never touches
the hosts file when it is off), locked again as the first teardown step, and
that with the lock on, render routes the AI domains through "proxy" even when
strict mode is off. The network layer is stubbed so nothing touches the host.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import ai_lock, connection, render, settings
from xrayui.core.network import DnsState, Interface
from xrayui.core.profiles import Profile

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"


@pytest.fixture
def rig(monkeypatch, tmp_path):
    """Connection rig from tests/test_firewall_connection.py, plus a recorder
    for the ai_lock hooks the connect/disconnect flow calls."""
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "runtime_config", lambda: tmp_path / "runtime.json")
    monkeypatch.setattr(paths, "config_template", lambda: TEMPLATE)
    cfg = copy.deepcopy(settings.DEFAULTS)
    monkeypatch.setattr(connection.app_settings, "load", lambda: copy.deepcopy(cfg))
    calls = []
    net = connection.network
    monkeypatch.setattr(net, "detect_interface",
                        lambda: Interface("eth0", "192.0.2.2", "192.0.2.1"))
    monkeypatch.setattr(net, "foreign_tunnel", lambda _a: None)
    monkeypatch.setattr(net, "backup_dns", lambda _a: DnsState())
    monkeypatch.setattr(connection, "_resolve", lambda host: "192.0.2.9")
    for name in ("remove_routes", "add_host_route", "add_default_routes",
                 "set_dns_loopback", "restore_dns"):
        monkeypatch.setattr(net, name, lambda *a, _name=name, **k: calls.append((_name, *a)))
    monkeypatch.setattr(net, "release_stranded_dns", lambda **k: [])
    monkeypatch.setattr(net, "wait_for_tun", lambda **k: 7)
    monkeypatch.setattr(net, "configure_tun", lambda _t: True)
    for name, fn in {
        "mac_other_vpn": lambda _a: None,
        "mac_ensure_scoped_default": lambda *a: False,
        "mac_wait_for_device": lambda **k: True,
        "mac_add_split_routes": lambda native: calls.append(("split", native)),
        "mac_route_device": lambda _a: connection.t2s.DEVICE,
    }.items():
        monkeypatch.setattr(net, name, fn, raising=False)
    monkeypatch.setattr(connection.t2s, "kill_stale", lambda: None)
    monkeypatch.setattr(connection.t2s, "bring_up_device", lambda **k: True)
    monkeypatch.setattr(connection, "_wait_port", lambda *a, **k: True)
    monkeypatch.setattr(connection.bootrestore, "install", lambda: None)
    monkeypatch.setattr(connection.bootrestore, "uninstall", lambda: None)
    conn = connection.Connection()
    monkeypatch.setattr(conn, "_setup_gateway", lambda: None)
    monkeypatch.setattr(conn, "_retry_without_extras", lambda *a: None)
    monkeypatch.setattr(conn.xray, "start", lambda p: calls.append(("start",)))
    monkeypatch.setattr(conn.xray, "stop", lambda: calls.append(("stop",)))
    monkeypatch.setattr(conn.xray, "is_running", lambda: True)
    monkeypatch.setattr(conn.tun2socks, "stop", lambda: None)

    # Record every ai_lock hook the flow calls; the lock itself stays off so
    # nothing else in ai_lock runs.
    monkeypatch.setattr(ai_lock, "is_enabled", lambda: False)
    for name in ("tunnel_up", "tunnel_down", "apply_saved"):
        def _rec(*a, _name=name, **k):
            calls.append((_name, *a))

        monkeypatch.setattr(ai_lock, name, _rec)

    profile = Profile(uid="p1", address="192.0.2.9", id="password")
    return conn, calls, cfg, profile


def test_tunnel_up_called_on_connect_with_tun_name(rig, monkeypatch):
    conn, calls, _cfg, profile = rig
    monkeypatch.setattr(connection, "IS_MAC", False)
    monkeypatch.setattr(connection, "IS_WIN", False)
    conn.connect(profile)
    assert ("tunnel_up", connection.network.TUN_NAME, ["192.0.2.9"]) in calls
    # The tunnel routes are up before the lock is released.
    assert calls.index(("add_default_routes", 7)) < calls.index(
        ("tunnel_up", connection.network.TUN_NAME, ["192.0.2.9"]))


def test_tunnel_up_on_connect_carries_the_server_ips(rig, monkeypatch):
    conn, calls, _cfg, profile = rig
    monkeypatch.setattr(connection, "IS_MAC", False)
    monkeypatch.setattr(connection, "IS_WIN", False)
    conn.connect(profile)
    up = next(c for c in calls if c[0] == "tunnel_up")
    assert up[2] == ["192.0.2.9"]


def test_tunnel_up_called_on_macos_connect_with_t2s_device(rig, monkeypatch):
    conn, calls, _cfg, profile = rig
    monkeypatch.setattr(connection, "IS_MAC", True)
    monkeypatch.setattr(connection, "IS_WIN", False)
    conn.connect(profile)
    assert ("tunnel_up", connection.t2s.DEVICE, ["192.0.2.9"]) in calls


def test_tunnel_down_called_before_route_removal_on_disconnect(rig, monkeypatch):
    conn, calls, _cfg, profile = rig
    monkeypatch.setattr(connection, "IS_MAC", False)
    monkeypatch.setattr(connection, "IS_WIN", False)
    conn.connect(profile)
    calls.clear()
    conn.disconnect()
    assert ("tunnel_down",) in calls
    assert calls.index(("tunnel_down",)) < calls.index(("remove_routes", "192.0.2.9"))


def test_tunnel_down_called_first_on_failed_connect(rig, monkeypatch):
    conn, calls, _cfg, profile = rig
    monkeypatch.setattr(connection, "IS_MAC", False)
    monkeypatch.setattr(connection, "IS_WIN", False)
    # Fail after the tunnel routes are in.
    monkeypatch.setattr(connection.network, "set_dns_loopback",
                        lambda _a: (_ for _ in ()).throw(OSError("no dns")))
    with pytest.raises(connection.ConnectError):
        conn.connect(profile)
    assert ("tunnel_down",) in calls
    # The lock goes back on before the teardown steps run; the one remove_routes
    # call in the list is the connect's own pre-Xray cleanup.
    down = calls.index(("tunnel_down",))
    assert calls[down + 1] == ("stop",)


def test_recover_applies_saved_lock_when_stale(rig, monkeypatch):
    conn, calls, _cfg, _profile = rig
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    conn.state.save(
        Interface("eth0", "192.0.2.2", "192.0.2.1"), "192.0.2.9", 7, DnsState())
    assert conn.recover_if_stale() is True
    assert ("apply_saved",) in calls


def test_recover_skips_apply_when_xray_running(rig, monkeypatch):
    conn, calls, _cfg, _profile = rig
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: True)
    assert conn.recover_if_stale() is False
    assert ("apply_saved",) not in calls


def test_recover_survives_apply_failure(rig, monkeypatch):
    conn, calls, _cfg, _profile = rig
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    monkeypatch.setattr(ai_lock, "apply_saved",
                        lambda: (_ for _ in ()).throw(RuntimeError("nope")))
    messages = []
    monkeypatch.setattr(conn, "_log", messages.append)
    # Must not raise; recovery continues.
    conn.recover_if_stale()
    assert any("AI lock" in m and "WARNING" in m for m in messages)


def test_render_proxies_ai_domains_when_lock_on_and_strict_off(monkeypatch):
    from xrayui.core.importer import parse_vless

    monkeypatch.setattr(ai_lock, "is_enabled", lambda: True)
    profile = parse_vless("vless://u@127.0.0.1:443?type=tcp&security=none#x")
    cfg = json.loads(render.build_text(profile, "lo", include_tun=False,
                                       strict_cfg=None))
    rules = cfg["routing"]["rules"]
    rule = next((r for r in rules if r.get("outboundTag") == "proxy"
                 and any(str(d).startswith("domain:") for d in r.get("domain", []))),
                None)
    assert rule is not None, "the protected-domains rule is missing"
    assert any("openai.com" in d for d in rule["domain"])
    assert any("claude.ai" in d for d in rule["domain"])


def test_render_strict_off_without_lock_has_no_proxy_rule(monkeypatch):
    from xrayui.core.importer import parse_vless

    monkeypatch.setattr(ai_lock, "is_enabled", lambda: False)
    profile = parse_vless("vless://u@127.0.0.1:443?type=tcp&security=none#x")
    cfg = json.loads(render.build_text(profile, "lo", include_tun=False,
                                       strict_cfg=None))
    rules = cfg["routing"]["rules"]
    assert not any(r.get("outboundTag") == "proxy"
                   and any(str(d).startswith("domain:") for d in r.get("domain", []))
                   for r in rules)
