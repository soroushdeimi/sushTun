"""Hotspot protection wiring in the connect / disconnect flow.

The hotspot starts before its rules can be installed and the rules name the
hotspot's own interface, so this is about the order and about what happens when
the install is refused: a guest must never be let in unblocked. Every command
is faked; nothing touches the host.
"""
from __future__ import annotations

import copy
import types

import pytest

from xrayui import paths
from xrayui.core import connection, hotspot, settings
from xrayui.core.network import DnsState, Interface
from xrayui.core.profiles import Profile

AP = "sushap0"
CARD = "wlp2s0"
AP_SUBNET = "10.42.0.0/24"
UPLINK = Interface("eth0", "192.0.2.2", "192.0.2.1")


@pytest.fixture
def rig(monkeypatch, tmp_path):
    """A connect that gets as far as the gateway, with every side effect seen."""
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "runtime_config", lambda: tmp_path / "runtime.json")
    cfg = copy.deepcopy(settings.DEFAULTS)
    cfg["gateway"].update(enabled=True, password="joinme123")
    monkeypatch.setattr(connection.app_settings, "load", lambda: copy.deepcopy(cfg))
    calls: list[str] = []
    net = connection.network
    monkeypatch.setattr(net, "detect_interface", lambda: UPLINK)
    monkeypatch.setattr(net, "foreign_tunnel", lambda _a: None)
    monkeypatch.setattr(net, "backup_dns", lambda _a: DnsState())
    monkeypatch.setattr(connection, "_resolve", lambda host: "192.0.2.9")
    for name in ("remove_routes", "add_host_route", "add_default_routes",
                 "set_dns_loopback", "restore_dns"):
        monkeypatch.setattr(net, name, lambda *a, _n=name, **k: calls.append(_n))
    monkeypatch.setattr(net, "release_stranded_dns", lambda **k: [])
    monkeypatch.setattr(net, "wait_for_tun", lambda **k: 7)
    monkeypatch.setattr(net, "configure_tun", lambda _t: True)
    monkeypatch.setattr(connection.t2s, "kill_stale", lambda: None)
    monkeypatch.setattr(connection.t2s, "bring_up_device", lambda **k: True)
    monkeypatch.setattr(connection, "_wait_port", lambda *a, **k: True)
    monkeypatch.setattr(connection.bootrestore, "install", lambda: None)
    monkeypatch.setattr(connection.bootrestore, "uninstall", lambda: None)
    monkeypatch.setattr(connection, "IS_WIN", False)
    monkeypatch.setattr(connection.hotspot, "supported", lambda: True)
    monkeypatch.setattr(connection.hotspot, "start_linux",
                        lambda ssid, pw, **kw: calls.append("hotspot") or AP)
    monkeypatch.setattr(connection.hotspot, "stop_linux",
                        lambda: calls.append("hotspot_down"))
    monkeypatch.setattr(connection.hotspot, "disable", lambda: calls.append("hotspot_down"))
    monkeypatch.setattr(connection.hotspot, "tethering_state", lambda source="": "Off")
    conn = connection.Connection()
    monkeypatch.setattr(conn, "_retry_without_extras", lambda *a: None)
    monkeypatch.setattr(conn.xray, "start", lambda p: calls.append("xray"))
    monkeypatch.setattr(conn.xray, "stop", lambda: calls.append("xray_stop"))
    monkeypatch.setattr(conn.xray, "is_running", lambda: True)
    monkeypatch.setattr(conn.tun2socks, "stop", lambda: None)
    # What NetworkManager will hand to start_linux; the planned interface is
    # the one the rules have to name before the start. Empty means the machine
    # has no Wi-Fi card to answer with, which is "" as planned_iface() says.
    planned: list[str] = []
    monkeypatch.setattr(connection.hotspot, "planned_iface",
                        lambda: planned[0] if planned else "")
    # The interface of a hotspot that is already up, read from NetworkManager.
    up: list[str] = []
    monkeypatch.setattr(connection.hotspot, "running_iface",
                        lambda: up[-1] if up else "")

    def _start(ssid, pw, **_kw):
        # What NetworkManager really gives back: the planned interface, and it
        # is up from then on, so it has an address to read.
        ap = planned[0] if planned else AP
        if ap not in up:
            up.append(ap)
        calls.append("hotspot")
        return ap

    monkeypatch.setattr(connection.hotspot, "start_linux", _start)
    # The interface's own subnets are read with `ip`, which this machine has no
    # answer for: the guard is driven with what the fake returns. An interface
    # has an address only once it is up, so this follows `up`.
    def _routes(args, **k):
        dev = args[-1]
        if dev == "eth0":
            return types.SimpleNamespace(returncode=0,
                                         stdout='[{"dst": "192.0.2.0/24", "dev": "eth0"}]')
        if dev in up:
            return types.SimpleNamespace(
                returncode=0, stdout=f'[{{"dst": "{AP_SUBNET}", "dev": "{dev}"}}]')
        return types.SimpleNamespace(returncode=0, stdout="[]")

    monkeypatch.setattr(connection.hotspot, "proc",
                        types.SimpleNamespace(run=_routes))
    guard: list[tuple] = []
    monkeypatch.setattr(connection.hotspot_guard, "install",
                        lambda cfg, ap, ap_subnet="", lan_subnets=():
                        (guard.append((copy.deepcopy(cfg), ap, ap_subnet, list(lan_subnets))),
                         calls.append("rules"))[1])
    written: list[list[str]] = []
    monkeypatch.setattr(connection.hotspot_guard, "write_sites",
                        lambda cfg, directory=connection.hotspot_guard.SITES_DIR:
                        (written.append(connection.hotspot_guard.site_names(cfg)),
                         calls.append("sites"))[1])
    monkeypatch.setattr(connection.hotspot_guard, "supported", lambda: True)
    monkeypatch.setattr(connection.hotspot_guard, "remove_sites",
                        lambda directory=connection.hotspot_guard.SITES_DIR:
                        calls.append("sites_gone"))
    monkeypatch.setattr(connection.hotspot_guard, "remove", lambda: calls.append("guard_gone"))
    monkeypatch.setattr(connection.hotspot_guard, "GuardError",
                        connection.hotspot_guard.GuardError)
    profile = Profile(uid="p1", address="192.0.2.9", id="password")
    # The names dnsmasq was told to answer, in the order they were written:
    # once for the interface the start planned, once for the one it got.
    conn.sites_written = written
    return conn, calls, cfg, profile, guard, planned, up


def _guard_cfg(**over):
    return {"enabled": True, "block_lan": True, "ranges": ["192.0.2.0/24"],
            "ports": [], "domains": [], "devices": [], **over}


def test_the_rules_go_in_before_the_hotspot(rig):
    """The table is in before the access point starts, so there is no
    unprotected moment -- and iifname may match a device that is not up yet."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(AP)
    conn._setup_gateway()
    assert calls.index("rules") < calls.index("hotspot")
    # The rules are installed twice: once before the start, on the planned
    # interface, and once after it, on the interface that really came up.
    (before, ap_before, sub_before, lan), (after, ap_after, sub_after, _lan) = guard
    assert ap_before == AP and ap_after == AP
    assert before["ranges"] == ["192.0.2.0/24"]
    # The hotspot's own subnet and the home network are read from the machine.
    assert sub_before == ""  # before the start the address does not exist yet
    assert sub_after == AP_SUBNET and lan == ["192.0.2.0/24"]


def test_the_sites_file_goes_in_with_the_rules(rig):
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg(domains=["example.com"])
    conn._setup_gateway()
    assert "sites" in calls and "sites_gone" not in calls
    # Both rule loads write it: the file has to be there when dnsmasq starts.
    assert conn.sites_written == [["example.com"], ["example.com"]]


def test_protection_off_still_starts_the_hotspot(rig):
    """The rules are the guard's own decision: install() builds nothing."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg(enabled=False)
    conn._setup_gateway()
    assert "hotspot" in calls
    assert guard and guard[0][0]["enabled"] is False
    assert conn.sites_written == [[], []]  # and the dnsmasq file is cleared


def test_a_refused_install_takes_the_hotspot_back_down(rig, monkeypatch):
    """Fail closed: a guest must never be let in unblocked."""
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()

    def refuse(*_a, **_k):
        raise connection.hotspot_guard.GuardError("needs nftables")

    monkeypatch.setattr(connection.hotspot_guard, "install", refuse)
    with pytest.raises(RuntimeError, match="needs nftables"):
        conn._start_gateway(cfg["gateway"])
    assert "hotspot_down" in calls
    assert not conn.state.gateway_on()


def test_a_refusal_is_said_out_rather_than_swallowed(rig, monkeypatch):
    conn, _calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()

    def refuse(*_a, **_k):
        raise connection.hotspot_guard.GuardError("needs nftables")

    monkeypatch.setattr(connection.hotspot_guard, "install", refuse)
    messages = []
    conn._log = messages.append
    conn._setup_gateway()  # never fails the connect
    assert any("needs nftables" in m for m in messages)


def test_a_site_file_that_cannot_be_written_takes_the_hotspot_back_down(rig, monkeypatch):
    """/etc can be read-only, and then the rules are loaded with
    nothing to answer the site names. Both failures are the same failure: undo
    everything, then say the one reason."""
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg(domains=["example.com"])

    def refuse(_cfg, directory=connection.hotspot_guard.SITES_DIR):
        raise OSError("read-only file system")

    monkeypatch.setattr(connection.hotspot_guard, "write_sites", refuse)
    with pytest.raises(RuntimeError, match="read-only file system"):
        conn._start_gateway(cfg["gateway"])
    assert "hotspot_down" in calls
    assert not conn.state.gateway_on()


def test_a_site_file_that_cannot_be_written_is_said_out(rig, monkeypatch):
    """An OSError is not a GuardError, so it must not escape as a crash of the
    connect either: the reason is said like any other."""
    conn, _calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg(domains=["example.com"])

    def refuse(_cfg, directory=connection.hotspot_guard.SITES_DIR):
        raise OSError("read-only file system")

    monkeypatch.setattr(connection.hotspot_guard, "write_sites", refuse)
    messages = []
    conn._log = messages.append
    conn._setup_gateway()
    assert any("read-only file system" in m for m in messages)


def test_stopping_sharing_removes_the_rules_and_the_sites(rig):
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    conn._setup_gateway()
    conn.stop_gateway()
    assert "guard_gone" in calls and "sites_gone" in calls
    assert not conn.state.gateway_on()


def test_disconnect_takes_the_rules_down_before_the_tunnel(rig):
    """_restore() stops the sharing first, while the tunnel still exists."""
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    conn._setup_gateway()
    conn.state.save(UPLINK, "192.0.2.9", 7, DnsState())
    calls.clear()  # the teardown is what is being ordered here
    conn._restore()
    assert "guard_gone" in calls and "xray_stop" in calls
    assert calls.index("guard_gone") < calls.index("xray_stop")


def test_a_crash_left_rules_are_swept_at_startup(rig, monkeypatch):
    """A table from a previous run has nothing left to protect."""
    conn, calls, _cfg, _profile, _guard, planned, up = rig
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    monkeypatch.setattr(connection.hotspot, "running", lambda: False)
    conn.recover_if_stale()
    assert "guard_gone" in calls


def test_a_hotspot_still_up_is_stopped_before_its_table_goes(rig, monkeypatch):
    """The app restarted while its own hotspot was still sharing.
    Dropping the table with a guest on it would open the hotspot without
    anyone asking, so the hotspot comes down first and the table with it."""
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    conn._setup_gateway()
    calls.clear()

    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.state.set_gateway(True)          # the flag the crash left behind
    conn.recover_if_stale()
    assert calls.index("hotspot_down") < calls.index("guard_gone")
    assert calls.index("sites_gone") > calls.index("hotspot_down")


def test_a_change_while_connected_is_applied_without_restarting(rig, monkeypatch):
    """The window saves the settings and hands the protection to
    the connection; the hotspot keeps running on its own name and password."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(AP)
    conn._setup_gateway()
    assert len(guard) == 2  # one load before the start, one for the interface it got
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.apply_protection(_guard_cfg(ranges=["10.0.0.0/8"]))
    assert len(guard) == 3 and guard[-1][0]["ranges"] == ["10.0.0.0/8"]
    assert calls.count("hotspot") == 1  # the hotspot itself was left alone


def test_a_change_with_no_hotspot_running_loads_nothing(rig, monkeypatch):
    """Nothing of ours is up, so the next start reads the settings itself."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(AP)
    conn._setup_gateway()
    assert len(guard) == 2
    conn._ap_iface = ""
    up.clear()
    monkeypatch.setattr(connection.hotspot, "running", lambda: False)
    conn.apply_protection(_guard_cfg(ranges=["10.0.0.0/8"]))
    assert len(guard) == 2  # nothing loaded: no hotspot to load it for


def test_a_refused_change_keeps_the_hotspot_running(rig, monkeypatch):
    """The old rules stay (one load, so a refusal leaves
    them alone), the hotspot keeps running, and the reason goes back to the
    window to show rather than being swallowed."""
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    conn._setup_gateway()
    before = list(calls)

    def refuse(*_a, **_k):
        raise connection.hotspot_guard.GuardError("nft refused it")

    monkeypatch.setattr(connection.hotspot_guard, "install", refuse)
    with pytest.raises(connection.hotspot_guard.GuardError, match="nft refused it"):
        conn.apply_protection(_guard_cfg(ranges=["10.0.0.0/8"]))
    assert calls == before  # nothing else moved: the hotspot was left running


# -- "Yes" restarts the running hotspot itself -------------------
def test_yes_restarts_the_hotspot_and_writes_the_sites_first(rig, monkeypatch):
    """dnsmasq reads the site file when the access point starts, so the file is
    written while it is down and the hotspot comes back up on it."""
    conn, calls, cfg, _profile, _guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg(domains=["example.com"])
    planned.append(AP)
    conn._setup_gateway()
    calls.clear()
    up.append(AP)
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.restart_hotspot(cfg["gateway"])
    assert calls.index("sites") < calls.index("hotspot_down")
    assert calls.index("hotspot_down") < calls.index("hotspot")
    assert calls.count("hotspot") == 1 and "hotspot_down" in calls


def test_a_restart_keeps_the_name_and_password_it_started_with(rig, monkeypatch):
    """A new password would drop every device that joined with the old one."""
    conn, calls, cfg, _profile, _guard, planned, up = rig
    started = []
    monkeypatch.setattr(connection.hotspot, "start_linux",
                        lambda ssid, pw, **kw: started.append((ssid, pw)) or AP)
    planned.append(AP)
    conn._setup_gateway()
    started.clear()
    up.append(AP)
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.restart_hotspot(cfg["gateway"])
    assert started and started[-1] == (cfg["gateway"]["ssid"],
                                       cfg["gateway"]["password"])


def test_a_restart_of_a_hotspot_that_is_not_running_does_nothing(rig, monkeypatch):
    conn, calls, cfg, _profile, _guard, planned, up = rig
    conn._ap_iface = ""
    up.append("")
    calls.clear()
    monkeypatch.setattr(connection.hotspot, "running", lambda: False)
    conn.restart_hotspot(cfg["gateway"])
    assert calls == []


def test_the_windows_hotspot_gets_no_rules(rig, monkeypatch):
    """Windows NATs its clients itself; see the page's one sentence."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    monkeypatch.setattr(connection, "IS_WIN", True)
    monkeypatch.setattr(hotspot, "start_tethering", lambda source="": True)
    cfg["gateway"]["guard"] = _guard_cfg()
    conn._setup_gateway()
    assert guard == []
    assert "hotspot" not in calls  # the Windows path, not start_linux


# -- The rules name the interface that really comes up -----------
def test_an_idle_card_gets_its_rules_on_the_card(rig):
    """A computer on Ethernet has no connected Wi-Fi card, so the
    hotspot runs on the card itself. The rules installed for the virtual
    interface then block nobody while the page says protection is on."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(CARD)
    conn._setup_gateway()
    assert [g[1] for g in guard] == [CARD, CARD]


def test_the_running_interface_is_found_when_the_app_was_restarted(rig, monkeypatch):
    """The app restarted while its hotspot was still up, so
    _ap_iface is empty and NetworkManager is the only one who can say which
    interface the access point is on."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(CARD)
    conn._setup_gateway()
    conn._ap_iface = ""
    up.append(CARD)
    calls.clear()
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.restart_hotspot(cfg["gateway"])
    assert calls.index("rules") < calls.index("hotspot_down")
    assert guard[-1][1] == CARD
    assert guard[-1][2] == AP_SUBNET


def test_a_change_reaches_the_interface_the_hotspot_really_uses(rig, monkeypatch):
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(CARD)
    conn._setup_gateway()
    conn._ap_iface = ""
    up.append(CARD)
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.apply_protection(_guard_cfg(ranges=["10.0.0.0/8"]))
    assert guard[-1][1] == CARD


def test_a_second_install_that_is_refused_takes_the_hotspot_down(rig, monkeypatch):
    """The start went through and the protection would not be loaded for the
    interface that came up, so the hotspot must not stay up unprotected."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(AP)
    starts = []

    def refuse_after_start(_cfg, ap, ap_subnet="", lan_subnets=()):
        if ap == AP and not starts:
            starts.append(ap)
            return
        raise connection.hotspot_guard.GuardError("needs nftables")

    monkeypatch.setattr(connection.hotspot, "start_linux",
                        lambda ssid, pw, **kw: calls.append("hotspot") or AP)
    monkeypatch.setattr(connection.hotspot_guard, "install", refuse_after_start)
    with pytest.raises(RuntimeError, match="needs nftables"):
        conn._start_gateway(cfg["gateway"])
    assert "hotspot_down" in calls
    assert not conn.state.gateway_on()


# -- A restart keeps the hotspot as it was configured ------------
def test_a_restart_keeps_the_options_that_are_not_the_protection(rig, monkeypatch):
    """Security, band, hidden and isolation belong to the gateway,
    not to the guard. A restart reading them from the guard settings turns them
    off, and the hotspot comes back weaker than it went down."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    planned.append(AP)
    conn._setup_gateway()
    started = []
    monkeypatch.setattr(connection.hotspot, "start_linux",
                        lambda ssid, pw, **kw: started.append(kw) or AP)
    up.append(AP)
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.restart_hotspot({**cfg["gateway"], "guard": _guard_cfg(),
                          "security": "wpa3", "band": "a",
                          "hidden": True, "isolation": True})
    assert started and started[-1] == {"security": "wpa3", "band_choice": "a",
                                       "hidden": True, "isolation": True}


def test_a_restart_uses_the_name_and_password_the_dialog_holds(rig, monkeypatch):
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    cfg["gateway"]["ssid"] = "Hotel Mesh"
    cfg["gateway"]["password"] = "newpassword9"
    planned.append(AP)
    conn._setup_gateway()
    started = []
    monkeypatch.setattr(connection.hotspot, "start_linux",
                        lambda ssid, pw, **kw: started.append((ssid, pw)) or AP)
    up.append(AP)
    monkeypatch.setattr(connection.hotspot, "running", lambda: True)
    conn.restart_hotspot(cfg["gateway"])
    assert started and started[-1] == ("Hotel Mesh", "newpassword9")


# -- A failed restart leaves nothing behind ----------------------
def test_a_failed_restart_clears_the_state(rig, monkeypatch):
    """The stop worked and the start failed, so _ap_iface names a dead
    interface and sharing still says it is on."""
    conn, calls, cfg, _profile, guard, planned, up = rig
    cfg["gateway"]["guard"] = _guard_cfg()
    planned.append(AP)
    conn._setup_gateway()
    up.append(AP)

    def refuse_start(ssid, password, **_kw):
        raise RuntimeError("NetworkManager refused the hotspot profile")

    monkeypatch.setattr(connection.hotspot, "start_linux", refuse_start)
    calls.clear()
    with pytest.raises(RuntimeError, match="could not start again"):
        conn.restart_hotspot(cfg["gateway"])
    assert conn._ap_iface == ""
    assert not conn.state.gateway_on()
    assert calls.count("guard_gone") >= 1
