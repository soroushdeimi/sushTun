"""The connect path with the new extras in it.

Every other test of the local proxies and the site routes went through
prepare()/apply() or the render helpers, so a crash on the connect path itself
went unnoticed. These drive `Connection.connect` for real, with the same fakes
tests/test_firewall_connection.py uses, and the firewall on -- the path that
reads every extra server's address.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import connection, exits, firewall, render, settings
from xrayui.core.network import DnsState, Interface
from xrayui.core.profiles import Profile

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"

MAIN = Profile(name="Main", uid="main", protocol="vless", address="m.example",
               port=443, id="11111111-1111-1111-1111-111111111111", network="tcp",
               security="tls", sni="m.example")
DE = Profile(name="Germany", uid="de1", protocol="vless", address="de.example",
             port=443, id="22222222-2222-2222-2222-222222222222", network="tcp",
             security="reality", sni="www.example.com",
             pbk="Z84J2IelR9ch3k8VtlVhhs5ycBUlXA7wHBWcBrjqnAw", sid="ab")
# A plaintext server on a public address: the newer core refuses it.
PLAIN = Profile(name="Plaintext", uid="pl1", protocol="vless", address="pl.example",
                port=443, id="33333333-3333-3333-3333-333333333333", network="tcp",
                security="none")
MASQUE = Profile(name="WARP", uid="mq1", protocol="masque", address="mq.example",
                 port=443, network="masque", security="tls", username="u", id="p",
                 masque_http_version="h2")
PROFILES = {p.uid: p for p in (MAIN, DE, PLAIN, MASQUE)}


@pytest.fixture
def rig(monkeypatch, tmp_path):
    """A real Connection with the network faked and the firewall on."""
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "runtime_config", lambda: tmp_path / "runtime.json")
    monkeypatch.setattr(paths, "config_template", lambda: TEMPLATE)
    monkeypatch.setattr(exits, "port_is_free", lambda port: True)
    cfg = copy.deepcopy(settings.DEFAULTS)
    cfg["firewall"]["enabled"] = True
    monkeypatch.setattr(connection.app_settings, "load", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(connection.ProfileStore, "get",
                        lambda self, uid: PROFILES.get(uid))
    calls: list = []
    net = connection.network
    monkeypatch.setattr(net, "detect_interface",
                        lambda: Interface("eth0", "192.0.2.2", "192.0.2.1"))
    monkeypatch.setattr(net, "foreign_tunnel", lambda _a: None)
    monkeypatch.setattr(net, "backup_dns", lambda _a: DnsState())
    monkeypatch.setattr(connection, "_resolve", lambda host: host)
    for name in ("remove_routes", "add_host_route", "add_default_routes",
                 "set_dns_loopback", "restore_dns"):
        monkeypatch.setattr(net, name, lambda *a, _n=name, **k: calls.append((_n, *a)))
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
    monkeypatch.setattr(firewall, "supported", lambda: True)
    monkeypatch.setattr(firewall, "install",
                        lambda *a, **k: calls.append(("fw_install", a[1])))
    monkeypatch.setattr(firewall, "remove", lambda: calls.append(("fw_remove",)) or [])
    monkeypatch.setattr(connection.ai_lock, "is_enabled", lambda: False)
    monkeypatch.setattr(connection.ai_lock, "tunnel_up",
                        lambda tun, ips: calls.append(("tunnel_up", ips)))
    monkeypatch.setattr(connection.ai_lock, "tunnel_down", lambda: None)
    monkeypatch.setattr(connection.ai_lock, "apply_saved", lambda: None)
    conn = connection.Connection(on_step=lambda _m: None)
    monkeypatch.setattr(conn, "_setup_gateway", lambda: None)
    started: list = []
    monkeypatch.setattr(conn.xray, "start",
                        lambda p: started.append(json.loads(p.read_text(encoding="utf-8"))))
    monkeypatch.setattr(conn.xray, "stop", lambda: None)
    monkeypatch.setattr(conn.xray, "is_running", lambda: True)
    monkeypatch.setattr(conn.tun2socks, "stop", lambda: None)
    monkeypatch.setattr(connection, "IS_MAC", False)
    monkeypatch.setattr(connection, "IS_WIN", False)
    return conn, calls, cfg, started


def _start(rig):
    _conn, _calls, _cfg, started = rig
    return started[-1]


# -- A deleted server's site route must not stop the connect ----------------
def test_a_deleted_server_s_site_route_still_connects(rig):
    conn, calls, cfg, _started = rig
    cfg["site_routes"] = [{"profile_uid": "gone", "domains": ["a.example"],
                           "enabled": True}]
    conn.connect(MAIN)
    assert conn.is_connected()
    # Its sites go nowhere, and no address of a deleted server is asked for.
    assert ("block",) not in calls
    rule = next(r for r in _start(rig)["routing"]["rules"]
                if r.get("outboundTag") == "block" and "domain:a.example"
                in (r.get("domain") or []))
    assert rule["domain"] == ["domain:a.example"]
    # The firewall's allow-list holds the main server and nobody else's.
    assert "fw_install" in [c[0] for c in calls]
    assert next(c[1] for c in calls if c[0] == "fw_install") == ["m.example"]


def test_a_site_route_whose_server_exists_connects_and_is_allowed(rig):
    conn, calls, cfg, _started = rig
    cfg["site_routes"] = [{"profile_uid": "de1", "domains": ["a.example"],
                           "enabled": True}]
    conn.connect(MAIN)
    assert conn.is_connected()
    allowed = next(c[1] for c in calls if c[0] == "fw_install")
    assert "de.example" in allowed  # the extra server's address, like an exit's
    assert allowed[0] == "m.example"
    rule = next(r for r in _start(rig)["routing"]["rules"]
                if r.get("outboundTag") == "sites-de1")
    assert rule["domain"] == ["domain:a.example"]


# -- The connect path for every kind of item dropped or changed -------------
def test_a_busy_port_is_dropped_on_the_connect_path(rig, monkeypatch):
    conn, _calls, cfg, _started = rig
    monkeypatch.setattr(exits, "port_is_free", lambda port: port != 10820)
    cfg["local_proxies"] = [{"port": 10820, "profile_uid": "de1", "enabled": True},
                            {"port": 10821, "profile_uid": "de1", "enabled": True}]
    steps: list[str] = []
    monkeypatch.setattr(conn, "_log", steps.append)
    conn.connect(MAIN)
    assert conn.is_connected()
    assert [i["port"] for i in _start(rig)["inbounds"]
            if i["tag"].startswith("local-proxy")] == [10821]
    assert any("Local proxy skipped" in s for s in steps)


def test_a_taken_port_is_dropped_on_the_connect_path(rig):
    conn, _calls, cfg, _started = rig
    cfg["core"]["socks_port"] = 10820
    cfg["local_proxies"] = [{"port": 10820, "profile_uid": "de1", "enabled": True}]
    conn.connect(MAIN)
    assert conn.is_connected()
    assert not [i for i in _start(rig)["inbounds"]
                if i["tag"].startswith("local-proxy")]


def test_a_legacy_only_server_is_dropped_on_the_connect_path(rig, monkeypatch):
    conn, _calls, cfg, _started = rig
    from xrayui.core import xraycore
    monkeypatch.setattr(xraycore.paths, "legacy_xray_exe",
                        lambda: paths.base_dir() / "no-legacy-here")
    cfg["local_proxies"] = [{"port": 10820, "profile_uid": "pl1", "enabled": True}]
    logged: list[str] = []
    monkeypatch.setattr(render.logger, "warning",
                        lambda fmt, *a: logged.append(fmt % a if a else fmt))
    conn.connect(MAIN)
    assert conn.is_connected()
    assert not [o for o in _start(rig)["outbounds"] if o["tag"] == "local-pl1"]
    assert any("has no encryption" in s for s in logged)


def test_a_masque_extra_goes_when_the_older_core_runs_the_connection(rig, monkeypatch):
    """A plaintext main server puts the whole config on the legacy core, which
    has no MASQUE transport -- so the extra goes, with its reason said once."""
    conn, _calls, cfg, _started = rig
    old_core = paths.base_dir() / "old-xray"
    old_core.write_text("")
    monkeypatch.setattr(paths, "legacy_xray_exe", lambda: old_core)
    cfg["local_proxies"] = [{"port": 10820, "profile_uid": "mq1", "enabled": True}]
    logged: list[str] = []
    monkeypatch.setattr(render.logger, "warning",
                        lambda fmt, *a: logged.append(fmt % a if a else fmt))
    conn.connect(PLAIN)
    assert conn.is_connected()
    assert not [o for o in _start(rig)["outbounds"] if o["tag"] == "local-mq1"]
    assert any("MASQUE" in s for s in logged)


def test_a_deleted_server_is_dropped_on_the_connect_path(rig, monkeypatch):
    conn, _calls, cfg, _started = rig
    cfg["local_proxies"] = [{"port": 10820, "profile_uid": "gone", "enabled": True}]
    steps: list[str] = []
    monkeypatch.setattr(conn, "_log", steps.append)
    conn.connect(MAIN)
    assert conn.is_connected()
    assert not [i for i in _start(rig)["inbounds"]
                if i["tag"].startswith("local-proxy")]
    assert any("no longer exists" in s for s in steps)


# -- The deleted-server warning is said once ----------------------------------
def test_the_deleted_server_warning_is_said_once(rig, monkeypatch):
    conn, _calls, cfg, _started = rig
    cfg["site_routes"] = [{"profile_uid": "gone", "domains": ["a.example"],
                           "enabled": True}]
    steps: list[str] = []
    monkeypatch.setattr(conn, "_log", steps.append)
    conn.connect(MAIN)
    said = [s for s in steps if "no longer exists" in s]
    assert len(said) == 1
