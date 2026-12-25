"""Connect readiness and timing with fake DNS, devices and clocks."""
from __future__ import annotations

import re
import threading
from collections import Counter
from functools import partial
from queue import Empty, Queue
from types import SimpleNamespace

import pytest

from xrayui.core import _net_posix as posix
from xrayui.core import connection, tun2socks
from xrayui.core.network import DnsState, Interface
from xrayui.core.profiles import Profile

ENTRY = "entry.example"
EXTRA = "extra.example"
SERVER_IP = "192.0.2.9"
EXTRA_IP = "198.51.100.7"


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def extra(address):
    return Profile(address=address)


def exit_for(address):
    return SimpleNamespace(profile=extra(address))


@pytest.fixture
def rig(monkeypatch, tmp_path):
    clock = Clock()
    messages = []
    conn = connection.Connection(messages.append)
    cfg = {"routing": {}, "firewall": {"enabled": True}}
    calls = []

    def step(label, seconds=0.0, result=None):
        def run(*args, **kwargs):
            calls.append((label, args))
            clock.now += seconds
            return result
        return run

    monkeypatch.setattr(connection, "time", clock)
    monkeypatch.setattr(connection, "IS_MAC", False)
    monkeypatch.setattr(connection, "IS_WIN", False)
    monkeypatch.setattr(connection, "_resolve", step("resolve", 0.1, SERVER_IP))
    monkeypatch.setattr(connection.app_settings, "load", lambda: cfg)
    monkeypatch.setattr(connection.routing, "build_rules", lambda _cfg: [])
    monkeypatch.setattr(connection, "_free_metrics_port", lambda: 10000)
    monkeypatch.setattr(connection, "_remove_routes", step("remove routes"))
    for name, fake in {
        "detect_interface": step("interface", 0.2, Interface("test-nic", "192.0.2.2", "192.0.2.1")),
        "foreign_tunnel": step("other tunnel"),
        "backup_dns": step("backup DNS", result=DnsState()),
        "add_host_route": step("host route"),
        "wait_for_tun": step("adapter", 0.2, 7),
        "configure_tun": step("configure", result=True),
        "add_default_routes": step("tunnel routes"),
        "set_dns_loopback": step("DNS", 0.3, True),
        "restore_dns": step("restore DNS", 0.3, True),
        "release_stranded_dns": step("stranded DNS", result=[]),
        "mac_other_vpn": step("mac other tunnel"),
        "mac_ensure_scoped_default": step("scoped default", result=False),
        "mac_wait_for_device": step("adapter", 0.2, True),
        "mac_add_split_routes": step("tunnel routes"),
        "mac_route_device": step("route check", result=tun2socks.DEVICE),
    }.items():
        monkeypatch.setattr(connection.network, name, fake, raising=False)
    monkeypatch.setattr(connection.bootrestore, "install", step("boot restore"))
    monkeypatch.setattr(tun2socks, "kill_stale", step("kill stale bridge"))
    monkeypatch.setattr(connection.ai_lock, "tunnel_up", step("AI lock"))
    monkeypatch.setattr(connection.ai_lock, "tunnel_down", step("AI lock down"))
    monkeypatch.setattr(connection.firewall, "supported", lambda: True)
    monkeypatch.setattr(connection.firewall, "install", step("firewall", 0.4))
    monkeypatch.setattr(connection.firewall, "remove", step("firewall down", 0.2, []))
    monkeypatch.setattr(conn.xray, "stop", step("Xray stop", 0.1))
    monkeypatch.setattr(conn.tun2socks, "stop", step("bridge stop"))
    for name, fake in {
        "_drain_pending_dns": step("pending DNS"),
        "_exits": lambda _cfg: [exit_for(EXTRA)],
        "_forwards": lambda _cfg: [],
        "_local_proxies": lambda *args: [],
        "_site_routes": lambda _cfg: [],
        "_lanes": lambda *args: SimpleNamespace(wg=[], ovpn=[]),
        "_built": lambda *args: tmp_path / "config.json",
        "_start_xray": step("Xray", 0.3),
        "_retry_without_extras": step("retry"),
        "_install_killswitch": step("kill switch"),
        "_block_ipv6": step("IPv6 block"),
        "_setup_gateway": step("gateway"),
        "_open_telemetry": step("telemetry"),
        "_start_lanes": step("lanes"),
        "_sweep_leftover_lanes": step("sweep lanes"),
        "_uninstall_boot_if_done": step("boot cleanup"),
    }.items():
        monkeypatch.setattr(conn, name, fake)
    return conn, clock, calls, messages, Profile(uid="p1", address=ENTRY, id="password")


def test_lookups_overlap_with_at_most_eight_active(monkeypatch):
    conn = connection.Connection()
    names = [f"server-{index}.example" for index in range(9)]
    batch = threading.Barrier(8)
    lock = threading.Lock()
    active = peak = 0

    def resolve(host):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            if host != names[-1]:
                batch.wait(timeout=0.05)
            return EXTRA_IP
        except threading.BrokenBarrierError as exc:
            raise OSError("lookups did not overlap") from exc
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(connection, "_resolve", resolve)
    assert conn._firewall_server_ips("", [], {}, map(extra, names)) == [EXTRA_IP] * len(names)
    assert peak == 8


def test_ai_lock_and_firewall_share_successful_lookup(rig, monkeypatch):
    conn, _, calls, _, profile = rig
    names = []

    def resolve(host):
        names.append(host)
        return SERVER_IP if host == ENTRY else EXTRA_IP

    monkeypatch.setattr(connection, "_resolve", resolve)
    conn.connect(profile)
    assert names == [ENTRY, EXTRA]
    for label in ("AI lock", "firewall"):
        args, = [args for name, args in calls if name == label]
        assert args[1] == [SERVER_IP, EXTRA_IP]


def test_success_is_resolved_again_on_next_connect(rig, monkeypatch):
    conn, _, calls, _, profile = rig
    answers = iter([EXTRA_IP, "198.51.100.8"])
    monkeypatch.setattr(connection, "_resolve",
                        lambda host: SERVER_IP if host == ENTRY else next(answers))
    conn.connect(profile)
    conn.disconnect()
    conn.connect(profile)
    assert [args[1] for label, args in calls if label == "firewall"] == [
        [SERVER_IP, EXTRA_IP], [SERVER_IP, "198.51.100.8"]]


def test_guarded_firewall_retries_failed_name_after_xray(rig, monkeypatch):
    conn, _, calls, messages, profile = rig
    conn._guard_held = True
    conn._resolved[EXTRA] = "198.51.100.8"
    attempts = []

    def resolve(host):
        if host == ENTRY:
            return SERVER_IP
        started = any(label == "Xray" for label, _ in calls)
        attempts.append(started)
        if not started:
            raise OSError("DNS unavailable")
        return EXTRA_IP

    monkeypatch.setattr(connection, "_resolve", resolve)
    conn.connect(profile)
    assert attempts == [False, True]
    assert [args[1] for label, args in calls if label == "firewall"] == [
        [SERVER_IP, "198.51.100.8"], [SERVER_IP, EXTRA_IP]]
    assert all(EXTRA not in message for message in messages)


def test_failure_is_retried_and_warned_once_in_each_connect(rig, monkeypatch):
    conn, _, _, messages, profile = rig
    counts = Counter()

    def resolve(host):
        counts[host] += 1
        if host == ENTRY:
            return SERVER_IP
        raise OSError("DNS unavailable")

    monkeypatch.setattr(connection, "_resolve", resolve)
    conn.connect(profile)
    conn.disconnect()
    conn.connect(profile)
    assert counts == {ENTRY: 2, EXTRA: 4}
    assert [m for m in messages if m.startswith("WARNING: could not resolve")] == [
        f"WARNING: could not resolve {EXTRA}: DNS unavailable"] * 2


def test_allowlist_keeps_source_order_and_duplicate_addresses(monkeypatch):
    resolved = []
    conn = connection.Connection()

    def resolve(host):
        resolved.append(host)
        assert host == EXTRA
        return EXTRA_IP

    monkeypatch.setattr(connection, "_resolve", resolve)
    exits = [exit_for(EXTRA), exit_for("[2001:db8::1]"), exit_for("")]
    others = [extra("198.51.100.8"), extra(EXTRA)]
    lanes = [SimpleNamespace(endpoints={"peer": EXTRA_IP, "other": "203.0.113.6"}),
             SimpleNamespace(server_ips=["203.0.113.6", "203.0.113.7"])]
    dns = {"servers": ["https://192.0.2.53/dns-query"]}
    assert conn._firewall_server_ips(SERVER_IP, exits, dns, others, lanes) == [
        SERVER_IP, EXTRA_IP, "2001:db8::1", "198.51.100.8", EXTRA_IP,
        "203.0.113.6", "203.0.113.7", "192.0.2.53",
    ]
    assert resolved == [EXTRA]


def test_hung_lookup_is_bounded_daemon_and_late_answer_cannot_cross_connect(
        rig, monkeypatch):
    conn, clock, calls, messages, profile = rig
    started = threading.Event()
    release = threading.Event()
    threads = []
    waits = []
    later = "198.51.100.8"

    def resolve(host):
        if host == ENTRY:
            return SERVER_IP
        if not threads:
            threads.append(threading.current_thread())
            started.set()
            release.wait()
            return EXTRA_IP
        return later

    class DeadlineQueue(Queue):
        def get(self, block=True, timeout=None):
            if not waits:
                assert started.wait(0.05)
                waits.append(timeout)
                clock.sleep(timeout)
                raise Empty
            return super().get(block=block, timeout=min(timeout, 0.05))

    monkeypatch.setattr(connection, "Queue", DeadlineQueue)
    monkeypatch.setattr(connection, "_resolve", resolve)
    try:
        assert conn._firewall_server_ips(SERVER_IP, [exit_for(EXTRA)], {}) == [SERVER_IP]
        assert waits == [5.0]
        assert clock.now == 5.0
        assert threads[0].daemon and threads[0].is_alive()
        assert messages == [f"WARNING: could not resolve {EXTRA}: lookup timed out"]
        conn.connect(profile)
    finally:
        release.set()
        if threads:
            threads[0].join(0.05)
    assert not threads[0].is_alive()
    assert conn._firewall_server_ips(SERVER_IP, [exit_for(EXTRA)], {}) == [SERVER_IP, later]
    assert conn._resolved[EXTRA] == later
    assert [args[1] for label, args in calls if label == "firewall"] == [[SERVER_IP, later]]


def test_hung_lookups_do_not_starve_the_next_call(rig, monkeypatch):
    conn, clock, _, _, _ = rig
    answers = {f"server-{index}.example": f"198.51.100.{index}" for index in range(1, 9)}
    exits = [exit_for(name) for name in answers]
    started = threading.Barrier(len(answers) + 1)
    release = threading.Event()
    threads = []
    retry = False

    def resolve(host):
        if not retry:
            started.wait(timeout=0.1)
            release.wait()
        return answers[host]

    def make_thread(**kwargs):
        thread = threading.Thread(**kwargs)
        threads.append(thread)
        return thread

    class DeadlineQueue(Queue):
        def get(self, block=True, timeout=None):
            if not retry:
                started.wait(timeout=0.1)
                clock.sleep(timeout)
                raise Empty
            try:
                return super().get(block=block, timeout=min(timeout, 0.05))
            except Empty:
                clock.sleep(timeout)
                raise

    monkeypatch.setattr(connection, "Queue", DeadlineQueue)
    monkeypatch.setattr(connection, "threading", SimpleNamespace(Thread=make_thread))
    monkeypatch.setattr(connection, "_resolve", resolve)
    try:
        assert conn._firewall_server_ips(SERVER_IP, exits, {}) == [SERVER_IP]
        assert len(threads) == len(answers)
        assert all(thread.is_alive() for thread in threads)
        retry = True
        assert conn._firewall_server_ips(SERVER_IP, exits, {}) == [SERVER_IP, *answers.values()]
    finally:
        release.set()
        for thread in threads:
            thread.join(0.05)


@pytest.mark.parametrize(("backend", "interval", "ready", "missing"), [
    ("linux", 0.05, 7, None),
    ("mac", 0.05, True, False),
    ("bridge", 0.05, True, False),
    ("socks", 0.05, True, False),
    ("windows", 0.2, 7, None),
])
@pytest.mark.parametrize("mode", ["immediate", "next", "timeout", "dead"])
def test_readiness_poll(monkeypatch, win_net, backend, interval, ready, missing, mode):
    clock = Clock()
    checks = []
    configured = []

    def visible():
        checks.append(clock.now)
        return mode == "immediate" or (mode == "next" and len(checks) == 2)

    def run(args):
        if backend == "linux":
            return SimpleNamespace(stdout='[{"ifindex": 7}]' if visible() else "[]")
        if len(args) > 2:
            configured.append(args)
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=0 if visible() else 1)

    if backend == "socks":
        def probe(_address):
            if not visible():
                raise OSError("not listening")

        monkeypatch.setattr(connection, "time", clock)
        monkeypatch.setattr(connection.socket, "socket", lambda *args: SimpleNamespace(
            connect=probe, settimeout=lambda _timeout: None, close=lambda: None))
        poll = partial(connection._wait_port, connection.SOCKS_HOST, connection.SOCKS_PORT)
    elif backend == "windows":
        monkeypatch.setattr(win_net, "time", clock)
        monkeypatch.setattr(win_net.proc, "ps_lines", lambda _script: ["7"] if visible() else [])
        poll = win_net.wait_for_tun
    else:
        module = tun2socks if backend == "bridge" else posix
        monkeypatch.setattr(module, "time", clock)
        monkeypatch.setattr(module.proc, "run", run)
        monkeypatch.setattr(posix, "IS_MAC", backend == "mac")
        poll = {"linux": posix.wait_for_tun, "mac": posix.mac_wait_for_device,
                "bridge": tun2socks.bring_up_device}[backend]

    timeout = 2.5 * interval
    result = poll(timeout=timeout, alive=lambda: mode != "dead")
    if mode == "immediate":
        assert result == ready
        assert checks == [0.0]
        assert clock.sleeps == []
    elif mode == "next":
        assert result == ready
        assert checks == [0.0, interval]
        assert clock.sleeps == [interval]
    elif mode == "timeout":
        assert result is missing
        assert checks == [0.0, interval, 2 * interval]
        assert clock.now == timeout
    else:
        assert result is missing
        assert checks == ([] if backend == "socks" else [0.0])
        assert clock.sleeps == []
    assert len(configured) == int(backend == "bridge" and mode in ("immediate", "next"))


@pytest.mark.parametrize(("ready_after", "attempts", "elapsed"), [
    (0.0, 1, 0.0), (0.1, 1, 0.1), (1.1, 2, 1.1), (None, 5, 5.0),
])
def test_claim_tun_dns_polls_then_flushes(monkeypatch, ready_after, attempts, elapsed):
    clock = Clock()
    commands = []
    checks = []

    monkeypatch.setattr(posix, "time", clock)
    monkeypatch.setattr(posix.shutil, "which", lambda _name: None)
    monkeypatch.setattr(posix.proc, "run", commands.append)

    def applied():
        checks.append(clock.now)
        return ready_after is not None and clock.now >= ready_after

    monkeypatch.setattr(posix, "_tun_dns_applied", applied)
    assert posix._claim_tun_dns() is (ready_after is not None)
    attempt = [["resolvectl", "dns", posix.TUN_NAME, posix.TUN_DNS],
               ["resolvectl", "domain", posix.TUN_NAME, "~."],
               ["resolvectl", "default-route", posix.TUN_NAME, "yes"]]
    assert commands == attempt * attempts + [["resolvectl", "flush-caches"]]
    assert checks[0] == 0.0
    assert clock.now == pytest.approx(elapsed)
    assert all(0 < pause <= 0.05 for pause in clock.sleeps)


@pytest.mark.parametrize("mac", [False, True])
def test_connect_and_disconnect_phases_add_up(rig, monkeypatch, mac):
    conn, clock, calls, messages, profile = rig

    def resolve(host):
        clock.now += 0.1 if host == ENTRY else 0.5
        return SERVER_IP if host == ENTRY else EXTRA_IP

    monkeypatch.setattr(connection, "_resolve", resolve)
    monkeypatch.setattr(connection, "IS_MAC", mac)
    conn.connect(profile)
    connected_at = clock.now
    conn.disconnect()

    for action, marker, elapsed in [
        ("Connect", "Connected.", connected_at),
        ("Disconnect", "Network restored.", clock.now - connected_at),
    ]:
        lines = [line for line in messages if line.startswith(f"{action} took ")]
        line, = lines
        assert messages[messages.index(marker) - 1] == line
        total, phases = re.fullmatch(
            rf"{action} took (\d+\.\d) s: ([a-z0-9., ]+)", line).groups()
        durations = {phase: float(seconds) for phase, seconds in
                     (part.split() for part in phases.split(", "))}
        assert float(total) == pytest.approx(elapsed)
        assert sum(durations.values()) == pytest.approx(float(total))
        assert all(value not in line for value in (ENTRY, EXTRA, SERVER_IP, EXTRA_IP, "test-nic"))
        if action == "Connect":
            assert durations == {"prepare": 0.2, "names": 0.6, "xray": 0.3,
                                 "adapter": 0.2, "firewall": 0.4, "dns": 0.3,
                                 "finish": 0.0}
        else:
            assert durations == {"prepare": 0.0, "teardown": 0.1, "firewall": 0.2,
                                 "dns": 0.3, "cleanup": 0.0}
    steps = [label for label, _ in calls]
    assert (steps.index("DNS") < steps.index("AI lock")) is mac


@pytest.mark.parametrize("during_start", [True, False])
def test_failing_clock_does_not_break_connect(rig, monkeypatch, during_start):
    conn, clock, _, messages, _ = rig
    monkeypatch.setattr(conn, "_exits", lambda _cfg: [])
    original = clock.monotonic
    reads = 0

    def broken_clock():
        nonlocal reads
        reads += 1
        if reads == (1 if during_start else 2):
            raise RuntimeError("clock unavailable")
        return original()

    monkeypatch.setattr(clock, "monotonic", broken_clock)
    conn.connect(Profile(uid="p1", address=SERVER_IP, id="password"))
    assert "Connected." in messages
    assert not any(line.startswith("Connect took ") for line in messages)
