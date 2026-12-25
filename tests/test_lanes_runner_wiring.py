"""The runner wired into core/connection.py.

Every test drives a real `Connection` with the network faked, and the OpenVPN
lane comes from the real store and the real planner: only the machine, the
openvpn binary and the process itself are faked, so no route and no process
touches this machine. What these tests are about is the wiring -- the runner is
made after "Connected.", stopped on every exit path, replugged when the network
changes, and its failure never fails the main connection.
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import connection, firewall, settings
from xrayui.core.lanes import machine as machine_mod
from xrayui.core.lanes import ovpnrun, runner, store
from xrayui.core.network import DnsState, Interface
from xrayui.core.profiles import Profile

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"

MAIN = Profile(name="Main", uid="main", protocol="vless", address="m.example",
               port=443, id="11111111-1111-1111-1111-111111111111", network="tcp",
               security="tls", sni="m.example")
DE = Profile(name="Germany", uid="de1", protocol="vless", address="de.example",
             port=443, id="22222222-2222-2222-2222-222222222222", network="tcp",
             security="reality", sni="www.example.com")
PROFILES = {"main": MAIN, "de1": DE}

# The lane's own server and range, and this machine's uplink.
LANE_SERVER = "203.0.113.20"
LANE_RANGE = "10.77.0.0/16"
GATEWAY = "192.0.2.1"

# The openvpn output the lane reads: the up marker is what makes it "up".
UP_LOG = ("Thu Dec 18 10:00:03 2026 PUSH: Received control message: "
          "'PUSH_REPLY,route 10.77.0.0 255.255.0.0'\n"
          "Thu Dec 18 10:00:03 2026 Initialization Sequence Completed\n")

OVPN = """client
dev tun
remote vpntun.example 1194 udp
auth-user-pass
"""


class FakeMachine:
    """The machine ovpnrun asks about the device, so no test needs one."""

    def interfaces(self):
        return ["lo0", "utun0"]

    def set_rp_filter(self, device):
        pass


class FakeProc:
    """A stand-in for subprocess.Popen: a script of lines and no real process.

    It ends by itself only when a test says so, so a runner's thread is still
    watching when the assertions run.
    """

    instances: list[FakeProc] = []

    def __init__(self, argv, *, script=(), **kwargs):
        self.argv = list(argv)
        self.script = list(script)
        self.returncode: int | None = None
        self.terminated = 0
        self.killed = 0
        self.stdout = _FakeStdout(script)
        FakeProc.instances.append(self)

    @property
    def pid(self) -> int:
        return 4000 + len(FakeProc.instances)

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated += 1

    def kill(self):
        self.killed += 1

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode


class _FakeStdout:
    """The pipe a real Popen hands us: every line at once, then the end."""

    def __init__(self, script):
        self._lines = list(script) or [UP_LOG]

    def __iter__(self):
        yield from self._lines


class LaneRecorder:
    """Every runner the connect makes, and what each one was built with."""

    def __init__(self, monkeypatch, made):
        real = runner.LaneRunner

        class Recorded(real):
            def __init__(self, lanes, add_route, remove_route, log,
                         save_learned=None, already_pinned=(), forget=None):
                made.append(self)
                super().__init__(lanes, add_route, remove_route, log,
                                 save_learned, already_pinned, forget)
                self.already_pinned = list(already_pinned)
                self.lane_uids = [entry.lane.uid for entry in self._entries]
                self.stopped = 0
                self.replugged = 0

            def stop(self):
                self.stopped += 1
                return real.stop(self)

            def replug(self):
                self.replugged += 1
                return real.replug(self)

        monkeypatch.setattr(runner, "LaneRunner", Recorded)


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A real Connection, the network faked, and every route recorded."""
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "runtime_config", lambda: tmp_path / "runtime.json")
    monkeypatch.setattr(paths, "config_template", lambda: TEMPLATE)
    cfg = copy.deepcopy(settings.DEFAULTS)
    monkeypatch.setattr(connection.app_settings, "load", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(connection.ProfileStore, "get",
                        lambda self, uid: PROFILES.get(uid))
    # The lane's own machine and binary: nothing here reads this one's.
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: "/usr/sbin/openvpn")
    # Like connection.IS_WIN below: Windows would ask that binary for an adapter.
    monkeypatch.setattr(ovpnrun, "IS_WIN", False)
    monkeypatch.setattr(ovpnrun, "_MACHINE", FakeMachine())
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    monkeypatch.setattr(connection.machine_mod, "lanes_input",
                        lambda: machine_mod.MachineInput([], []))
    # The process itself: a scripted openvpn, and no real one.
    procs: list[FakeProc] = []

    def popen(argv, **kwargs):
        proc = FakeProc(argv, script=[UP_LOG], **kwargs)
        procs.append(proc)
        return proc

    monkeypatch.setattr(ovpnrun.subprocess, "Popen", popen)
    monkeypatch.setattr(ovpnrun, "_stop_pid",
                        lambda pid, _config=None: True)
    calls: list = []
    net = connection.network
    monkeypatch.setattr(net, "detect_interface",
                        lambda: Interface("eth0", "192.0.2.2", GATEWAY))
    monkeypatch.setattr(net, "foreign_tunnel", lambda _a: None)
    monkeypatch.setattr(net, "backup_dns", lambda _a: DnsState())
    monkeypatch.setattr(connection, "_resolve", lambda host: "192.0.2.9")
    for name in ("remove_routes", "add_host_route", "add_default_routes",
                 "set_dns_loopback", "restore_dns", "replace_host_route",
                 "remove_host_route", "add_killswitch_routes",
                 "remove_killswitch_routes", "block_ipv6", "repair_tun_routes",
                 "repair_tun_dns"):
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
    monkeypatch.setattr(firewall, "supported", lambda: False)
    monkeypatch.setattr(firewall, "is_active", lambda: False)
    monkeypatch.setattr(firewall, "recover_stale", lambda: [])
    monkeypatch.setattr(firewall, "remove", lambda: [])
    monkeypatch.setattr(connection.ai_lock, "is_enabled", lambda: False)
    monkeypatch.setattr(connection.ai_lock, "tunnel_up", lambda *a: None)
    monkeypatch.setattr(connection.ai_lock, "tunnel_down", lambda: None)
    monkeypatch.setattr(connection.ai_lock, "apply_saved", lambda: None)
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: True)
    conn = connection.Connection(on_step=lambda _m: None)
    monkeypatch.setattr(conn, "_setup_gateway", lambda: None)
    monkeypatch.setattr(conn.xray, "start", lambda p: calls.append(("start",)))
    monkeypatch.setattr(conn.xray, "stop", lambda: calls.append(("stop",)))
    monkeypatch.setattr(conn.xray, "is_running", lambda: True)
    monkeypatch.setattr(conn.tun2socks, "stop", lambda: None)
    monkeypatch.setattr(connection, "IS_MAC", False)
    monkeypatch.setattr(connection, "IS_WIN", False)
    made: list[runner.LaneRunner] = []
    LaneRecorder(monkeypatch, made)
    w = _World(conn, calls, cfg, tmp_path, made, procs)
    yield w
    conn._stop_lanes()


class _World:
    def __init__(self, conn, calls, cfg, tmp_path, made, procs):
        self.conn = conn
        self.calls = calls
        self.cfg = cfg
        self.tmp = tmp_path
        self.made = made
        self.procs = procs
        self.saved: list[tuple[str, list[str]]] = []
        self.lines: list[str] = []
        conn._log = self.lines.append

    @property
    def runners(self):
        return self.made


def _record(**kw):
    kw.setdefault("kind", "openvpn")
    kw.setdefault("name", "Tunnel")
    kw.setdefault("server_ip", LANE_SERVER)
    kw.setdefault("profile", {"conf": OVPN})
    kw.setdefault("wants", [LANE_RANGE])
    kw.setdefault("username", "user")
    kw.setdefault("password", "s3cr3t")
    return store.LaneRecord(**kw)


@pytest.fixture
def one_lane(monkeypatch, world):
    """A world with one saved OpenVPN lane in the store."""
    record = _record(uid="bbb")
    monkeypatch.setattr(connection.store_mod.LaneStore, "list",
                        lambda self: [record])
    real_save = store.LaneStore.save

    def save(self, rec):
        world.saved.append((rec.uid, list(rec.learned)))
        return real_save(self, rec)

    monkeypatch.setattr(store.LaneStore, "save", save)
    world.record = record
    return world


# -- the runner is made after "Connected." ------------------------------------
def test_a_connect_with_no_lane_makes_no_runner(world):
    world.conn.connect(MAIN)
    assert world.conn.is_connected()
    assert world.runners == []
    assert world.conn._lanes_runner is None
    # Popen is patched for the whole process, so a late thread of another test
    # may land here too: only a lane's own process counts.
    assert [p.argv for p in world.procs if "openvpn" in str(p.argv[0])] == []


def test_the_runner_is_started_after_connected_with_one_lane(one_lane):
    one_lane.conn.connect(MAIN)
    assert one_lane.conn.is_connected()
    assert len(one_lane.runners) == 1
    # The lane is under it, and its server address is pinned to the gateway of
    # this connect -- the same call the main server's route is pinned with.
    assert one_lane.runners[0].lane_uids == ["bbb"]
    # Pinned with `replace_host_route`: after a crash the old route is still in
    # the table and a plain add would fail on it.
    assert ("replace_host_route", LANE_SERVER, GATEWAY) in one_lane.calls


def test_the_lane_comes_up_after_connected(one_lane):
    one_lane.conn.connect(MAIN)
    lane = one_lane.conn._lanes_runner._entries[0].lane
    assert lane.state == ovpnrun.CONNECTING
    assert lane.pid_path is not None and lane.pid_path.exists()
    assert len(one_lane.procs) == 1


def test_the_main_server_and_the_exits_are_already_pinned(one_lane):
    # A route for those is already pinned, so it is not the runner's to add or
    # to take back out.
    one_lane.cfg["exits"] = {"enabled": True, "port": 10809, "password": "p",
                             "items": [{"user": "work", "profile_uid": "de1"}]}
    one_lane.conn.connect(MAIN)
    # Only the main server has a host route: an exit is bound by socket, not by
    # a route, and its address may be a host name.
    assert one_lane.runners[0].already_pinned == ["192.0.2.9"]


def test_a_wireguard_lane_alone_makes_no_runner(one_lane, monkeypatch):
    # Only an OpenVPN lane is a process: a WireGuard lane runs inside Xray.
    record = _record(uid="aaa", kind="wireguard",
                     profile={"conf": "[Interface]\n[Peer]\n"})
    monkeypatch.setattr(connection.store_mod.LaneStore, "list",
                        lambda self: [record])
    one_lane.conn.connect(MAIN)
    assert one_lane.conn.is_connected()
    assert one_lane.runners == []


# -- every exit path stops the runner -----------------------------------------
def test_disconnect_stops_the_runner_and_removes_its_route(one_lane):
    one_lane.conn.connect(MAIN)
    added = one_lane.calls.index(("replace_host_route", LANE_SERVER, GATEWAY))
    one_lane.conn.disconnect()
    assert one_lane.conn._lanes_runner is None
    assert one_lane.runners[0].stopped == 1
    removed = one_lane.calls.index(("remove_host_route", LANE_SERVER))
    assert removed > added
    # The runner ends before the tunnel does.
    assert one_lane.calls.index(("stop",)) > removed


def test_a_failed_connect_stops_the_runner_that_is_already_up(one_lane,
                                                             monkeypatch):
    # The runner starts only after "Connected.", so a failure before that has
    # nothing to stop -- and the connect must still be clean.
    monkeypatch.setattr(connection.network, "set_dns_loopback",
                        lambda _a: (_ for _ in ()).throw(OSError("no dns")))
    with pytest.raises(connection.ConnectError):
        one_lane.conn.connect(MAIN)
    assert one_lane.conn._lanes_runner is None
    assert one_lane.conn._lanes_gateway == ""
    assert one_lane.runners == []


def test_a_failure_after_the_runner_is_up_stops_it(one_lane, monkeypatch):
    # The runner starts only after "Connected.", so a failure inside the connect
    # has nothing to stop; the exit paths after it do.
    one_lane.conn.connect(MAIN)
    live = one_lane.conn._lanes_runner
    with pytest.raises(connection.ConnectError, match="the tunnel died"):
        one_lane.conn._fail_connect("192.0.2.9", "the tunnel died")
    assert live.stopped == 1
    assert one_lane.conn._lanes_runner is None


def test_a_guarded_reconnect_stops_the_runner_before_it_rebuilds(one_lane):
    one_lane.conn.connect(MAIN)
    first = one_lane.conn._lanes_runner
    one_lane.cfg["killswitch"]["enabled"] = True
    one_lane.conn._killswitch_active = True  # the guard is held across it
    one_lane.calls.clear()
    one_lane.conn.reconnect(MAIN)
    assert first.stopped == 1
    # A new runner is up, and it is the live one.
    assert len(one_lane.runners) == 2
    assert one_lane.conn._lanes_runner is not first
    # The old lanes' route went out before the rebuild, and the new one is in.
    assert ("remove_host_route", LANE_SERVER) in one_lane.calls
    assert one_lane.calls.index(("remove_host_route", LANE_SERVER)) < \
        one_lane.calls.index(("replace_host_route", LANE_SERVER, GATEWAY))


def test_app_exit_stops_the_runner(one_lane):
    one_lane.conn.connect(MAIN)
    first = one_lane.conn._lanes_runner
    one_lane.conn._atexit()
    assert first.stopped == 1
    assert one_lane.conn._lanes_runner is None


# -- a failure of the runner never fails the main connection ------------------
def test_a_runner_that_raises_never_fails_the_connect(one_lane, monkeypatch):
    def boom(self):
        raise OSError("no room for the device")

    monkeypatch.setattr(runner.LaneRunner, "start", boom)
    one_lane.conn.connect(MAIN)
    assert one_lane.conn.is_connected()
    assert any("WARNING" in line and "lane" in line for line in one_lane.lines)
    # Nothing is left of the runner that never started.
    assert one_lane.conn._lanes_runner is None


def test_a_stop_that_raises_is_one_warning(one_lane):
    one_lane.conn.connect(MAIN)
    first = one_lane.conn._lanes_runner

    def boom():
        raise OSError("the process would not end")

    real_stop, first.stop = first.stop, boom
    one_lane.conn.disconnect()
    assert any("WARNING" in line and "lane" in line for line in one_lane.lines)
    assert one_lane.conn._lanes_runner is None
    real_stop()


def test_a_replug_that_raises_is_one_warning(one_lane):
    one_lane.conn.connect(MAIN)
    live = one_lane.conn._lanes_runner
    live.replug = lambda: (_ for _ in ()).throw(OSError("the gateway is gone"))
    one_lane.conn._replug_lanes()
    assert any("WARNING" in line for line in one_lane.lines)


# -- the gateway moved: replug ------------------------------------------------
def test_a_new_gateway_replugs_the_lanes(one_lane, monkeypatch):
    one_lane.conn.connect(MAIN)
    live = one_lane.conn._lanes_runner
    monkeypatch.setattr(connection.network, "detect_interface",
                        lambda: Interface("eth0", "192.0.2.2", "192.0.2.5"))
    message = one_lane.conn.repair_route_if_needed()
    assert message and "Gateway changed" in message
    assert live.replugged == 1
    # From now on the lanes' routes are pinned to the new gateway.
    assert one_lane.conn._lanes_gateway == "192.0.2.5"


def test_a_lane_route_follows_the_new_gateway(one_lane, monkeypatch):
    # The gateway the route is pinned to is read when the pin happens, not when
    # the runner was built: connect on A, roam to B, and the lane's route goes
    # to B.
    one_lane.conn.connect(MAIN)
    assert ("replace_host_route", LANE_SERVER, GATEWAY) in one_lane.calls
    monkeypatch.setattr(connection.network, "detect_interface",
                        lambda: Interface("eth0", "192.0.2.2", "192.0.2.5"))
    one_lane.conn.repair_route_if_needed()
    assert ("replace_host_route", LANE_SERVER, "192.0.2.5") in one_lane.calls


def test_an_ipv6_lane_server_gets_no_host_route(one_lane, monkeypatch):
    # The same rule as the main server: the tunnel is IPv4-only.
    IPv6 = "2001:db8::20"
    record = _record(uid="bbb", server_ip=IPv6)
    monkeypatch.setattr(connection.store_mod.LaneStore, "list",
                        lambda self: [record])
    one_lane.conn.connect(MAIN)
    assert one_lane.conn.is_connected()
    assert one_lane.runners[0].lane_uids == ["bbb"]
    # Only the main server's own host route is there, and nothing of the lane's.
    assert [call for call in one_lane.calls if "replace_host_route" in call] == []
    assert not [call for call in one_lane.calls if IPv6 in call]


def test_a_replug_with_no_runner_is_nothing(one_lane):
    one_lane.conn._lanes_runner = None
    one_lane.conn._replug_lanes()
    assert not [line for line in one_lane.lines if "WARNING" in line]


# -- what a lane learned ------------------------------------------------------
def test_what_a_lane_learned_goes_through_the_store(one_lane):
    one_lane.conn.connect(MAIN)
    one_lane.conn._save_learned(one_lane.record.uid, ["10.88.0.0/16"])
    assert one_lane.saved == [("bbb", ["10.88.0.0/16"])]
    # And the file holds it, so the next connect plans with it.
    on_disk = store.LaneStore(one_lane.tmp).get(one_lane.record.uid)
    assert on_disk is not None
    assert on_disk.learned == ["10.88.0.0/16"]


def test_a_learned_record_that_is_gone_is_not_a_problem(one_lane):
    # The user deleted the lane while it was learning: nothing to write to.
    one_lane.conn._save_learned("gone", ["10.88.0.0/16"])
    assert one_lane.saved == []


# -- a crash leaves the lanes' routes behind ----------------------------------
def test_the_lane_route_is_named_by_the_state_file(one_lane):
    one_lane.conn.connect(MAIN)
    assert one_lane.conn.state.lane_routes() == [LANE_SERVER]
    one_lane.conn.disconnect()
    assert one_lane.conn.state.lane_routes() == []


def test_a_crash_leftover_route_is_removed_before_the_state_is_cleared(
        monkeypatch, world):
    # A crash leaves the host route in the table and the state file is the only
    # thing that names it.
    world.conn.state.set_lane_routes([LANE_SERVER, "203.0.113.21"])
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    world.conn.recover_if_stale()
    assert ("remove_host_route", LANE_SERVER) in world.calls
    assert ("remove_host_route", "203.0.113.21") in world.calls
    assert world.conn.state.lane_routes() == []


def test_a_leftover_route_that_will_not_go_is_one_warning(monkeypatch, world):
    def boom(_address):
        raise OSError("the route table is read only")

    world.conn.state.set_lane_routes([LANE_SERVER])
    monkeypatch.setattr(connection.network, "remove_host_route", boom)
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    world.conn.recover_if_stale()
    assert any("WARNING" in line for line in world.lines)


# -- the guard is not opened by a lane's route --------------------------------
def test_a_lane_route_never_touches_the_blackholes(one_lane):
    # `remove_routes()` would take the /1 routes and the blackholes with it; a
    # lane's own route is one command that names the address and nothing else.
    one_lane.conn.connect(MAIN)
    one_lane.conn.disconnect()
    removed = [call for call in one_lane.calls
               if call[0] == "remove_host_route"]
    assert removed == [("remove_host_route", LANE_SERVER)]


def test_a_guarded_reconnect_keeps_every_blackhole(one_lane, monkeypatch):
    # The same through a guarded reconnect, with the blackholes actually in:
    # every route sweep of the guarded half passes keep_killswitch, so nothing
    # takes a blackhole down and the machine stays shut the whole way.
    one_lane.conn.connect(MAIN)
    one_lane.cfg["killswitch"]["enabled"] = True
    one_lane.conn._killswitch_active = True
    one_lane.calls.clear()
    seen: list[tuple] = []
    real = connection.network.remove_routes

    def spy(server_ip=None, keep_killswitch=False):
        seen.append((server_ip, keep_killswitch))
        return real(server_ip, keep_killswitch=keep_killswitch)

    monkeypatch.setattr(connection.network, "remove_routes", spy)
    one_lane.conn.reconnect(MAIN)
    assert one_lane.conn.killswitch_active
    assert seen and all(keep for _ip, keep in seen)
    # And no lane call took a blackhole down: the only route sweeps left are
    # the tunnel's own, and every one of them kept the blackholes.
    assert not [call for call in one_lane.calls
                if call[0] == "remove_killswitch_routes"]
    assert ("add_killswitch_routes",) in one_lane.calls


# -- after a crash ------------------------------------------------------------
def test_recover_stale_sweeps_the_leftover_lanes(monkeypatch, world):
    swept: list[str] = []
    monkeypatch.setattr(ovpnrun, "stop_leftovers", lambda: swept.append("s") or [])
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    world.conn.recover_if_stale()
    assert swept == ["s"]


def test_a_crashed_leftover_that_cannot_be_swept_is_one_warning(monkeypatch, world):
    def boom():
        raise OSError("the state directory is gone")

    monkeypatch.setattr(ovpnrun, "stop_leftovers", boom)
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    world.conn.recover_if_stale()
    assert any("WARNING" in line for line in world.lines)


def test_a_stopped_lane_is_gone_from_the_registry(one_lane):
    # `status(uid)` is the UI's answer for a lane: while it runs it says what
    # the lane is doing, and once the runner stopped it, the lane is gone.
    one_lane.conn.connect(MAIN)
    lane = one_lane.conn._lanes_runner._entries[0].lane
    assert ovpnrun.status(lane.uid).state == ovpnrun.CONNECTING
    one_lane.conn.disconnect()
    assert ovpnrun.status(lane.uid).state == ovpnrun.IDLE


def test_a_disconnect_ends_the_lanes_of_an_app_that_crashed(one_lane, monkeypatch):
    # The app died, Xray lived on and a new app took the connection over: it
    # has no runner, and only the files name the openvpn and its route.
    swept: list[str] = []
    monkeypatch.setattr(ovpnrun, "stop_leftovers", lambda: swept.append("s") or [])
    one_lane.conn.connect(MAIN)
    theirs, one_lane.conn._lanes_runner = one_lane.conn._lanes_runner, None
    one_lane.conn.state.set_lane_routes(["203.0.113.77"])
    one_lane.calls.clear()
    one_lane.conn.disconnect()
    assert swept == ["s"]
    assert ("remove_host_route", "203.0.113.77") in one_lane.calls
    assert one_lane.conn.state.lane_routes() == []
    theirs.stop()


def test_a_refused_reconnect_leaves_the_lanes_running(one_lane, monkeypatch):
    one_lane.conn.connect(MAIN)
    runner = one_lane.conn._lanes_runner
    one_lane.conn._killswitch_active = True

    def refuse(profile):
        raise connection.ConnectError("no id")

    monkeypatch.setattr(one_lane.conn, "_check", refuse)
    one_lane.calls.clear()
    with pytest.raises(connection.ConnectError):
        one_lane.conn.reconnect(MAIN)
    assert one_lane.conn._lanes_runner is runner
    assert one_lane.runners[0].stopped == 0
    assert not [call for call in one_lane.calls if call[0] == "remove_host_route"]
