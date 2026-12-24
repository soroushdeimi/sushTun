"""core/lanes/assemble.py: one planner call for every lane of both kinds.

Two lanes wanting the same range, one of them by priority; an OpenVPN lane
asking for the LAN; a broken record among three. Every test here runs the real
plan(), the real xraywg.prepare and the real ovpnrun.prepare -- only the
machine and the OpenVPN binary are faked, so no route and no process comes
from any of them.
"""
from __future__ import annotations

import base64

import pytest

from xrayui import paths
from xrayui.core.lanes import assemble, machine, ovpnrun, store

# --- fixtures ---------------------------------------------------------------
PRIV = base64.b64encode(bytes(range(32))).decode()
PUB = base64.b64encode(bytes(range(32, 64))).decode()


def wg_conf(allowed="10.10.0.0/16", endpoint="203.0.113.10:51820"):
    return (f"[Interface]\nPrivateKey = {PRIV}\nAddress = 10.13.0.2/32\n\n"
            f"[Peer]\nPublicKey = {PUB}\nEndpoint = {endpoint}\n"
            f"AllowedIPs = {allowed}\n")


OVPN = """client
dev tun
remote vpntun.example 1194 udp
auth-user-pass
"""


def wg_record(**kw):
    kw.setdefault("kind", "wireguard")
    kw.setdefault("name", "Wire")
    kw.setdefault("server_ip", "203.0.113.10")
    kw.setdefault("profile", {"conf": wg_conf()})
    return store.LaneRecord(**kw)


def ovpn_record(**kw):
    kw.setdefault("kind", "openvpn")
    kw.setdefault("name", "Tunnel")
    kw.setdefault("server_ip", "203.0.113.20")
    kw.setdefault("profile", {"conf": OVPN})
    return store.LaneRecord(**kw)


@pytest.fixture
def lane_machine(tmp_path, monkeypatch):
    """The seams assemble's two prepares need: a state directory, an OpenVPN
    binary that is there, and the interfaces already in use."""
    state = tmp_path / "state"
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: state)
    taken = ["lo0", "utun0"]

    class FakeMachine:
        def interfaces(self):
            return list(taken)

        def set_rp_filter(self, device):
            pass

    monkeypatch.setattr(ovpnrun, "_MACHINE", FakeMachine())
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: "/usr/sbin/openvpn")
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    return tmp_path


def machine_of(lan=(), foreign=()):
    return machine.MachineInput(list(lan), list(foreign))


# --- one call, one winner ---------------------------------------------------
def test_two_lanes_wanting_one_range_give_it_to_the_higher_priority(lane_machine):
    # Both want 10.77.0.0/16. The OpenVPN lane has priority 10 and the
    # WireGuard one 0, so the OpenVPN lane gets it and the WireGuard lane is
    # dropped with a line naming both.
    wire = wg_record(uid="aaa", wants=["10.77.0.0/16"], priority=0)
    tunnel = ovpn_record(uid="bbb", wants=["10.77.0.0/16"], priority=10)
    out = assemble.assemble([wire, tunnel], machine_of(), [])
    assert [lane.name for lane in out.ovpn] == ["Tunnel"]
    assert out.wg == []
    assert out.ovpn[0].routes == ["10.77.0.0/16"]
    # The planner reported the tie once, and it is the loser's line.
    assert len(out.warnings) == 1
    assert out.warnings == ["10.77.0.0/16 is wanted by Tunnel and Wire;"
                            "Wire (priority 0) does not get it"]


def test_the_priority_decides_whichever_order_the_records_come_in(lane_machine):
    # The same two, in the other order: the winner is the same, because the
    # planner decides by priority and not by the order of the list.
    wire = wg_record(uid="aaa", wants=["10.77.0.0/16"], priority=0)
    tunnel = ovpn_record(uid="bbb", wants=["10.77.0.0/16"], priority=10)
    out = assemble.assemble([tunnel, wire], machine_of(), [])
    assert [lane.name for lane in out.ovpn] == ["Tunnel"]
    assert out.wg == []


def test_one_planner_call_for_every_lane_of_both_kinds(lane_machine, monkeypatch):
    # The whole point of assemble: one call, so a tie between the two kinds is
    # seen at all. Counting the calls is what proves it.
    calls: list[list] = []
    real = assemble.plan_mod.plan

    def counting(lanes, *args, **kwargs):
        calls.append([lane.uid for lane in lanes])
        return real(lanes, *args, **kwargs)

    monkeypatch.setattr(assemble.plan_mod, "plan", counting)
    wire = wg_record(uid="aaa", wants=["10.10.0.0/16"])
    tunnel = ovpn_record(uid="bbb", wants=["10.77.0.0/16"])
    out = assemble.assemble([wire, tunnel], machine_of(), [])
    assert calls == [["aaa", "bbb"]]
    assert len(out.wg) == 1 and len(out.ovpn) == 1


def test_the_two_kinds_get_different_ranges_together(lane_machine):
    # Nothing shared: each kind keeps its own range, from the one call.
    wire = wg_record(uid="aaa", wants=["10.10.0.0/16"])
    tunnel = ovpn_record(uid="bbb", wants=["10.77.0.0/16"])
    out = assemble.assemble([wire, tunnel], machine_of(), [])
    assert [lane.routes for lane in out.wg] == [["10.10.0.0/16"]]
    assert [lane.routes for lane in out.ovpn] == [["10.77.0.0/16"]]
    assert out.warnings == []


# --- the LAN ----------------------------------------------------------------
def test_an_openvpn_lane_on_the_lan_it_did_not_ask_for_is_refused(lane_machine):
    # 10.0.0.0/8 is the LAN and this record did not ask for it, so the
    # planner gives it no route at all and the lane is dropped, with the
    # reason on one line.
    tunnel = ovpn_record(uid="bbb", wants=["10.0.0.0/8"])
    out = assemble.assemble([tunnel], machine_of(["10.0.0.0/8"]), [])
    assert out.ovpn == []
    assert out.warnings == ["Tunnel: 10.0.0.0/8 is on the LAN and the lane"
                            " did not ask for it (allow_lan)"]


def test_an_openvpn_lane_that_asks_for_the_lan_keeps_it(lane_machine):
    # The same range and allow_lan: the lane runs with it.
    tunnel = ovpn_record(uid="bbb", wants=["10.0.0.0/8"], allow_lan=True)
    out = assemble.assemble([tunnel], machine_of(["10.0.0.0/8"]), [])
    assert [lane.uid for lane in out.ovpn] == ["bbb"]
    assert out.ovpn[0].routes == ["10.0.0.0/8"]
    assert out.warnings == []


def test_a_foreign_route_is_left_alone_for_both_kinds(lane_machine):
    # 10.20.0.0/16 belongs to another VPN on tun0, so neither lane takes it:
    # one line naming the device, and both lanes are gone.
    wire = wg_record(uid="aaa", wants=["10.20.0.0/16"])
    tunnel = ovpn_record(uid="bbb", wants=["10.20.0.0/16"])
    out = assemble.assemble([wire, tunnel],
                            machine_of(foreign=[("10.20.0.0/16", "tun0")]), [])
    assert out.wg == []
    assert out.ovpn == []
    assert sorted(out.warnings) == [
        "10.20.0.0/16 belongs to tun0; it is left alone",
        "10.20.0.0/16 is wanted by Tunnel and Wire;"
        "Tunnel (priority 0) does not get it"]


# --- one broken record among three ------------------------------------------
def test_one_broken_record_does_not_stop_the_others(lane_machine):
    good_one = wg_record(name="GoodOne", uid="aaa", wants=["10.10.0.0/16"])
    broken = store.LaneRecord(kind="wireguard", name="Broken", uid="bbb",
                              wants=["10.11.0.0/16"])  # no stored profile
    good_two = ovpn_record(name="GoodTwo", uid="ccc", wants=["10.77.0.0/16"])
    out = assemble.assemble([broken, good_one, good_two], machine_of(), [])
    assert [lane.name for lane in out.wg] == ["GoodOne"]
    assert [lane.name for lane in out.ovpn] == ["GoodTwo"]
    assert out.warnings == ["Broken: it has no stored profile"]


def test_an_inactive_record_never_reaches_the_planner(lane_machine):
    off = ovpn_record(name="Off", uid="ddd", wants=["10.77.0.0/16"],
                      enabled=False)
    on = wg_record(uid="aaa", wants=["10.77.0.0/16"])
    out = assemble.assemble([off, on], machine_of(), [])
    assert out.ovpn == []
    assert [lane.name for lane in out.wg] == ["Wire"]
    assert out.warnings == []


def test_a_wireguard_record_with_no_profile_is_one_line_only(lane_machine):
    # Its AllowedIPs are unknown too, so there is nothing to plan for it.
    out = assemble.assemble([wg_record(wants=[], profile={})], machine_of(), [])
    assert out.wg == []
    assert out.warnings == ["Wire: the plan gave it no route"]


# --- the warnings are one line each ------------------------------------------
def test_every_warning_is_one_line_and_says_what_happened(lane_machine):
    # A range another VPN owns, and a range two lanes both want: two records
    # dropped, two lines, each one line long and each naming the range.
    wire = wg_record(name="Wire", uid="aaa",
                     wants=["10.20.0.0/16", "10.30.0.0/16"])
    tunnel = ovpn_record(name="Tunnel", uid="bbb",
                         wants=["10.20.0.0/16", "10.30.0.0/16"])
    out = assemble.assemble([wire, tunnel],
                            machine_of(foreign=[("10.20.0.0/16", "tun0")]), [])
    # The WireGuard lane keeps 10.30.0.0/16, so the only dropped record is
    # the OpenVPN one, which lost 10.20.0.0/16 twice over.
    assert [lane.uid for lane in out.wg] == ["aaa"]
    assert out.ovpn == []
    assert out.warnings == ["10.20.0.0/16 is wanted by Tunnel and Wire;"
                            "Tunnel (priority 0) does not get it"]
    for warning in out.warnings:
        assert "\n" not in warning


def test_the_server_addresses_stay_out_of_every_lane(lane_machine):
    # 203.0.113.30 is the main connection's server, so no lane routes it.
    wire = wg_record(uid="aaa", wants=["203.0.113.30/32", "10.10.0.0/16"])
    out = assemble.assemble([wire], machine_of(), ["203.0.113.30"])
    assert out.wg[0].routes == ["10.10.0.0/16"]


def test_an_openvpn_lane_with_a_range_the_plan_refused_says_why(lane_machine):
    # The only range it asked for belongs to another VPN: no lane, and the one
    # line names the device that owns it.
    tunnel = ovpn_record(uid="bbb", wants=["10.77.0.0/16"])
    out = assemble.assemble([tunnel],
                            machine_of(foreign=[("10.77.0.0/16", "tun0")]), [])
    assert out.ovpn == []
    assert out.warnings == ["10.77.0.0/16 belongs to tun0; it is left alone"]


# --- the record that asked for nothing ---------------------------------------
def test_an_openvpn_record_with_no_wants_is_prepared_with_no_routes(lane_machine):
    # Nothing it asked for and nothing learned: the planner gives it no route,
    # and that is not a refusal -- it has to connect once to learn what the
    # server pushes. So the lane is prepared, with no route of its own.
    tunnel = ovpn_record(uid="bbb", wants=[], learned=[])
    out = assemble.assemble([tunnel], machine_of(), [])
    assert out.wg == []
    assert [lane.uid for lane in out.ovpn] == ["bbb"]
    assert out.ovpn[0].routes == []
    assert out.warnings == []


def test_a_prepared_openvpn_lane_with_no_routes_carries_its_addresses(lane_machine):
    # The lane is only prepared here, never started, so the addresses are on
    # it for the firewall lists and the runner: they are the ones dialled
    # straight out the physical NIC.
    tunnel = ovpn_record(uid="bbb", wants=[], learned=[])
    out = assemble.assemble([tunnel], machine_of(), [])
    lane = out.ovpn[0]
    assert lane.server_ips == ["203.0.113.20"]
    assert lane.server_ip == "203.0.113.20"
    assert lane.needs_reconnect is True
    assert lane.why


def test_a_wireguard_record_with_no_wants_is_still_dropped(lane_machine):
    # The change is the OpenVPN one only: a WireGuard record asks for its
    # AllowedIPs, and a record with neither gets the same warning as before.
    rec = wg_record(uid="aaa", wants=[], profile={"conf": wg_conf(allowed="")})
    out = assemble.assemble([rec], machine_of(), [])
    assert out.wg == []
    assert out.warnings == ["Wire: the plan gave it no route"]


def test_a_record_that_asked_and_got_none_keeps_its_warning(lane_machine):
    # It asked for the LAN and did not ask for the LAN: dropped, with the one
    # line saying so -- exactly as before.
    tunnel = ovpn_record(uid="bbb", wants=["10.0.0.0/8"])
    out = assemble.assemble([tunnel], machine_of(["10.0.0.0/8"]), [])
    assert out.ovpn == []
    assert out.warnings == ["Tunnel: 10.0.0.0/8 is on the LAN and the lane"
                            " did not ask for it (allow_lan)"]


def test_the_connection_hands_the_routeless_lane_to_the_render(monkeypatch):
    # Through `Connection._lanes`: the same assembled list the render, the
    # firewall and the AI lock take. A routeless lane is one of them, with its
    # server address for the allow lists.
    from xrayui.core import connection

    tunnel = ovpn_record(uid="bbb", wants=[], learned=[])
    # An OpenVPN lane needs a binary and a machine, like every other test of
    # `_lanes` here.
    from xrayui.core.lanes import ovpnrun
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: "/usr/sbin/openvpn")

    class FakeMachine:
        def interfaces(self):
            return ["lo0", "utun0"]

        def set_rp_filter(self, device):
            pass

    monkeypatch.setattr(ovpnrun, "_MACHINE", FakeMachine())
    monkeypatch.setattr(connection.store_mod.LaneStore, "list",
                        lambda self: [tunnel])
    monkeypatch.setattr(connection.machine_mod, "lanes_input",
                        lambda: machine.MachineInput([], []))
    conn = connection.Connection.__new__(connection.Connection)
    conn._log = lambda _line: None
    assembled = conn._lanes({}, None)
    assert [lane.uid for lane in assembled.ovpn] == ["bbb"]
    assert assembled.ovpn[0].routes == []
    assert assembled.warnings == []
