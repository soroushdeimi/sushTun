"""The runner beside the lanes, with a REAL child process.

A small Python script stands in for openvpn: it prints its lines slowly, says
whether the credentials file is there and readable when it starts, and either
honours or ignores SIGTERM. Everything else is faked -- the routes are lists
and the state directory a tmp dir -- so nothing here touches this machine's
network.

What these tests are about is the thread: `start()` returns at once, one line
per state change, a stop that ends every process together, and no lane
starting after the stop has begun.
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core.lanes import ovpnrun, runner, store

# The stand-in for openvpn: the push line and the up marker ovpnrun reads, one
# line saying whether the credentials file could be read, and then a loop that
# either answers SIGTERM by ending or ignores it.
CHILD = r"""
import os, signal, stat, sys, time

print("Thu Dec 18 10:00:02 2026 PUSH: Received control message: "
      "'PUSH_REPLY,route 10.77.0.0 255.255.0.0,dhcp-option DNS 10.77.0.1'",
      flush=True)
auth = sys.argv[sys.argv.index("--auth") + 1]
try:
    mode = oct(stat.S_IMODE(os.stat(auth).st_mode))
    first = open(auth, encoding="utf-8").read().splitlines()[0]
    print(f"AUTH-FILE {mode} {first!r}", flush=True)
except OSError as exc:
    print(f"AUTH-FILE none {exc}", flush=True)
time.sleep(0.1)
print("Thu Dec 18 10:00:03 2026 Initialization Sequence Completed", flush=True)
signal.signal(signal.SIGTERM,
              signal.SIG_IGN if os.environ.get("LANE_IGNORE_SIGTERM") == "1"
              else signal.SIG_DFL)
while True:
    time.sleep(0.05)
"""

# The same child that ends by itself: the crash the ladder is for.
CRASH_CHILD = r"""
import sys, time
time.sleep(0.3)
print("Thu Dec 18 10:00:03 2026 Initialization Sequence Completed", flush=True)
time.sleep(0.3)
sys.exit(1)
"""

# A child that will not start at all without its credentials file: the case a
# lane with a password hits on its second start, when the first process has
# taken the file with it.
AUTH_CHILD = r"""
import os, sys, time
auth = sys.argv[sys.argv.index("--auth") + 1]
if not os.path.exists(auth):
    print("AUTH-FILE missing", flush=True)
    sys.exit(1)
print("AUTH-FILE there", flush=True)
print("Thu Dec 18 10:00:03 2026 Initialization Sequence Completed", flush=True)
signal_signal = __import__("signal")
signal_signal.signal(signal_signal.SIGTERM, signal_signal.SIG_DFL)
while True:
    time.sleep(0.05)
"""

# A server that answers nothing at all: the lane sits at "connecting".
QUIET_CHILD = "import time\nwhile True:\n    time.sleep(0.05)\n"

CONF = """client
dev tun
remote vpntun.example 1194 udp
auth-user-pass
"""


def _wait_until(predicate, timeout=10.0) -> bool:
    """Wait for `predicate`, polling. True when it came true in time."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


@pytest.fixture
def world(monkeypatch, tmp_path):
    """Everything a runner test needs: a state directory, a fake Popen that
    runs the stand-in instead of openvpn, and the four lists the runner is
    handed -- the routes it adds and removes, the log, and what a lane
    learned."""
    directory = tmp_path / "state"
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: directory)
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: "/usr/sbin/openvpn")
    # A machine that names its devices: nothing here reads this one's.
    class FakeMachine:
        def interfaces(self):
            return ["lo0", "utun0"]

        def set_rp_filter(self, device):
            pass

    monkeypatch.setattr(ovpnrun, "_MACHINE", FakeMachine())
    ovpnrun._lanes.clear()

    class World:
        pass

    world = World()
    world.state = directory
    # Which stand-in the next process runs: a test that wants a crashing child
    # sets this before it starts the runner.
    world.script = CHILD
    # A lane this list names cannot be started at all: what a full disk does
    # to a Popen.
    world.unstartable: list = []
    added: list[str] = []
    removed: list[str] = []
    lines: list[str] = []
    saved: list[tuple[str, list[str]]] = []
    world.added = added
    world.removed = removed
    world.lines = lines
    world.saved = saved

    real_popen = ovpnrun.subprocess.Popen
    children: list[tuple[str, subprocess.Popen]] = []
    world.children = children

    def popen(argv, **kwargs):
        # argv is [binary, "--config", path]: the child takes the credentials
        # file the config names, and prints through the same pipe openvpn's
        # output goes through. `ifconfig` and the other system reads go
        # through the very same Popen, so they are left alone.
        if "--config" not in argv:
            return real_popen(argv, **kwargs)
        config = Path(argv[argv.index("--config") + 1])
        if any(lane.config_path == config for lane in world.unstartable):
            raise OSError("no room on the disk")
        for gone in ("cwd", "env", "stdout", "stderr", "text", "creationflags",
                     "startupinfo"):
            kwargs.pop(gone, None)
        proc_obj = real_popen(
            [sys.executable, "-u", "-c", world.script,
             "--config", str(config),
             "--auth", str(config.with_suffix(".auth"))],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            **kwargs)
        children.append((str(config), proc_obj))
        return proc_obj

    monkeypatch.setattr(ovpnrun.subprocess, "Popen", popen)

    def lanes(*records, wants=None):
        """Prepared lanes of these records. Nothing is started yet: that is
        the runner's job."""
        out = []
        for record in records:
            routes = list(wants) if wants is not None else list(record.wants)
            lane, why, _notes = ovpnrun.prepare(record, routes, [], [], "")
            assert why == "", why
            out.append(lane)
        return out

    def runner_of(lane_list, already_pinned=()):
        return runner.LaneRunner(lane_list, added.append, removed.append,
                                 lines.append,
                                 lambda uid, ranges: saved.append(
                                     (uid, list(ranges))),
                                 already_pinned)

    def end(*lane_list):
        """End the children of these lanes, whatever the test left behind."""
        for lane in lane_list:
            for config, proc_obj in children:
                if config == str(lane.config_path) and proc_obj.poll() is None:
                    proc_obj.kill()
                    proc_obj.wait(timeout=5)

    world.lanes = lanes
    world.runner = runner_of
    world.end = end
    yield world
    for _config, proc_obj in children:
        if proc_obj.poll() is None:
            proc_obj.kill()
            try:
                proc_obj.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
    ovpnrun._lanes.clear()


def rec(uid="lane1", name="Office", **kw):
    kw.setdefault("kind", "openvpn")
    kw.setdefault("profile", {"conf": CONF})
    kw.setdefault("wants", ["10.77.0.0/16"])
    kw.setdefault("server_ip", "203.0.113.10")
    kw.setdefault("username", "user")
    kw.setdefault("password", "s3cr3t")
    return store.LaneRecord(uid=uid, name=name, **kw)


# --- the thread ---------------------------------------------------------------
def test_start_returns_at_once_and_the_lane_comes_up(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    started = time.monotonic()
    lane_runner.start()
    # A runner that waited for the tunnel to come up would take longer than
    # the child needs to print its first line: start() is over before the
    # process has said anything at all.
    assert time.monotonic() - started < 0.5
    assert lane.state in (ovpnrun.CONNECTING, ovpnrun.UP)
    assert _wait_until(lambda: lane.state == ovpnrun.UP)
    assert lane.alive() is True
    lane_runner.stop()


def test_the_lane_logs_one_line_when_it_comes_up(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: any(": connected" in line
                                   for line in world.lines))
    # One line per state change: the next turn has nothing to say, and says
    # it never.
    assert sum(": connected" in line for line in world.lines) == 1
    before = list(world.lines)
    time.sleep(0.8)
    assert world.lines == before
    lane_runner.stop()


def test_the_stop_joins_the_thread(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    thread = lane_runner._thread
    assert thread is not None and thread.is_alive()
    lane_runner.stop()
    assert thread.is_alive() is False


# --- the files and the process ------------------------------------------------
def test_the_credentials_file_is_read_by_the_child(world):
    # The whole point of writing the files before the start: the process reads
    # them at startup, so a lane whose config names a file that is not there
    # would sit at a prompt nobody can answer.
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.UP)
    auth = lane.auth_path
    assert auth is not None
    assert stat.S_IMODE(os.stat(auth).st_mode) == 0o600
    assert auth.read_text(encoding="utf-8").splitlines() == ["user", "s3cr3t"]
    # The child said so itself, through the pipe.
    assert any("AUTH-FILE 0o600 'user'" in line for line in lane.tail), lane.tail
    lane_runner.stop()


# --- the routes ---------------------------------------------------------------
def test_the_routes_of_the_lane_are_pinned_and_removed(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert world.added == ["203.0.113.10"]
    assert _wait_until(lambda: lane.state == ovpnrun.UP)
    lane_runner.stop()
    # Only the routes this runner added.
    assert world.removed == ["203.0.113.10"]


def test_an_address_already_pinned_is_left_alone(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane], already_pinned=["203.0.113.10"])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.UP)
    assert world.added == []
    lane_runner.stop()
    assert world.removed == []


def test_a_dead_server_does_not_stop_the_runner(world):
    # A server that answers nothing: the lane sits at "connecting" and the
    # thread keeps turning. Nothing here waits for the tunnel.
    world.script = QUIET_CHILD
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    started = time.monotonic()
    lane_runner.start()
    assert time.monotonic() - started < 0.5
    assert lane.state == ovpnrun.CONNECTING
    assert lane.alive() is True
    lane_runner.stop()
    assert lane.alive() is False


# --- crash, retry and stop ----------------------------------------------------
def test_a_crashed_lane_is_retried(world):
    # The child ends, the lane goes to the ladder, and the runner starts it
    # again: the wait of two seconds runs out and the process comes back.
    world.script = CRASH_CHILD
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.RETRYING, timeout=10.0)
    assert _wait_until(lambda: lane.attempts >= 2, timeout=10.0), (
        lane.state, lane.attempts, lane.wait_seconds)
    # The second run came up, so the ladder starts again at the top: the wait
    # is two seconds, not the one this lane had reached.
    assert _wait_until(lambda: lane.wait_seconds == 2, timeout=10.0)
    lane_runner.stop()


def test_a_crashed_lane_is_retried_for_ever(world):
    # The ladder does not give up: every crash is followed by another start,
    # and the runner is still there after the third one.
    world.script = CRASH_CHILD
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    ups = lambda: world.lines.count("Office: connected")  # noqa: E731
    assert _wait_until(lambda: ups() >= 3, timeout=20.0), (
        lane.state, lane.attempts, lane.wait_seconds)
    assert lane_runner._thread.is_alive()
    lane_runner.stop()


def test_a_lane_with_a_password_comes_back_after_its_first_drop(world):
    # The process that ended took the credentials file with it, so the next
    # start writes it again. A child that will not run without it never comes
    # back up -- which is what happened before `start()` wrote every time.
    world.script = AUTH_CHILD
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.UP, timeout=10.0)
    # Now kill it the way a stop does, and let the ladder start it again.
    lane._proc.terminate()
    assert _wait_until(lambda: lane.state == ovpnrun.RETRYING, timeout=10.0)
    assert _wait_until(lambda: lane.state == ovpnrun.UP, timeout=15.0), (
        lane.state, lane.attempts, lane.wait_seconds, lane.tail)
    assert lane.auth_path is not None and lane.auth_path.exists()
    lane_runner.stop()


def test_one_lane_that_will_not_start_does_not_stop_the_other(world):
    # The first lane cannot be started at all (a Popen that raises): one
    # WARNING line, and the second lane is up as if nothing happened.
    first = world.lanes(rec(uid="lane1", name="Office"))[0]
    second = world.lanes(rec(uid="lane2", name="Home",
                             server_ip="203.0.113.11"))[0]
    world.unstartable.append(first)
    lane_runner = world.runner([first, second])
    lane_runner.start()  # nothing raises out of it
    assert _wait_until(lambda: second.state == ovpnrun.UP, timeout=10.0)
    assert "Home: connected" in world.lines
    assert any("Office" in line for line in world.lines), world.lines
    assert lane_runner._thread.is_alive()
    lane_runner.stop()


def test_stop_ends_a_lane_that_ignores_sigterm(world, monkeypatch):
    # The grace runs out, the child is killed, and the whole stop stays inside
    # the four seconds: the others are not held up by it. The child is a
    # process of ours, so the sweep reaps it: its own wait is not ours to
    # make, and `poll()` alone can still be None.
    monkeypatch.setenv("LANE_IGNORE_SIGTERM", "1")
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.UP)
    child = world.children[0][1]
    started = time.monotonic()
    lane_runner.stop()
    waited = time.monotonic() - started
    assert ovpnrun.STOP_GRACE_S <= waited < runner.STOP_SECONDS
    assert lane.alive() is False
    assert child.poll() is not None


def test_stop_during_a_wait_starts_nothing_again(world):
    # A crash, then a stop in the middle of the wait: the ladder goes with it,
    # and no process starts after the stop has begun.
    world.script = CRASH_CHILD
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.RETRYING, timeout=20.0)
    children = len(world.children)
    lane_runner.stop()
    time.sleep(1.0)
    assert len(world.children) == children
    assert lane.state == ovpnrun.IDLE
    assert lane.wait_seconds is None


def test_stop_twice_is_safe(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.UP)
    lane_runner.stop()
    lane_runner.stop()
    assert world.removed.count("203.0.113.10") == 1


def test_stop_before_start_is_safe(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.stop()
    assert world.added == []
    assert world.removed == []
    assert lane.state == ovpnrun.IDLE


def test_one_lane_of_two_does_not_stop_the_other(world):
    # Two lanes, one server address: the route is added once, for the first
    # lane to ask for it, and the second is not left without one.
    first = world.lanes(rec(uid="lane1", name="Office"))[0]
    second = world.lanes(rec(uid="lane2", name="Home",
                             server_ip="203.0.113.11"))[0]
    lane_runner = world.runner([first, second])
    lane_runner.start()
    assert world.added == ["203.0.113.10", "203.0.113.11"]
    assert _wait_until(lambda: first.state == ovpnrun.UP)
    assert _wait_until(lambda: second.state == ovpnrun.UP)
    assert world.lines.count("Office: connected") == 1
    assert world.lines.count("Home: connected") == 1
    lane_runner.stop()
    assert first.alive() is False and second.alive() is False
    assert world.removed == ["203.0.113.10", "203.0.113.11"]


def test_an_exception_in_one_lane_does_not_end_the_thread(world):
    # A lane whose pump raises: a line in the log, and the other lane goes on
    # as if nothing happened.
    first = world.lanes(rec(uid="lane1", name="Office"))[0]
    second = world.lanes(rec(uid="lane2", name="Home",
                             server_ip="203.0.113.11"))[0]
    first.pump = lambda: (_ for _ in ()).throw(OSError("the pipe is gone"))
    lane_runner = world.runner([first, second])
    lane_runner.start()
    assert _wait_until(lambda: second.state == ovpnrun.UP)
    # One line for the broken lane, and the other one still comes up.
    assert any("Office" in line and "pipe is gone" in line
               for line in world.lines), world.lines
    assert "Home: connected" in world.lines
    # The thread is still there: the other lane keeps being watched, and the
    # broken one does not fill the log with the same sentence for ever.
    time.sleep(0.8)
    count = len([line for line in world.lines if "pipe is gone" in line])
    assert 0 < count <= runner.SAID_TIMES
    assert lane_runner._thread.is_alive()
    lane_runner.stop()


# --- what the lane learned ----------------------------------------------------
def test_the_learned_ranges_are_saved_once(world):
    # A lane with no wants and nothing learned: it comes up, learns what the
    # server pushes, and the runner stores it once.
    lane = world.lanes(rec(wants=[], learned=[]), wants=[])[0]
    assert lane.needs_reconnect is True
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: bool(world.saved))
    assert world.saved == [("lane1", ["10.77.0.0/16"])]
    # Once, not once per turn.
    time.sleep(0.8)
    assert world.saved == [("lane1", ["10.77.0.0/16"])]
    lane_runner.stop()


# --- the uplink changed -------------------------------------------------------
def test_replug_pins_the_routes_again(world):
    lane = world.lanes(rec())[0]
    lane_runner = world.runner([lane])
    lane_runner.start()
    assert _wait_until(lambda: lane.state == ovpnrun.UP)
    lane_runner.replug()
    # The routes went and came back, in that order.
    assert world.added == ["203.0.113.10", "203.0.113.10"]
    assert world.removed == ["203.0.113.10"]
    lane_runner.stop()
    assert world.removed == ["203.0.113.10", "203.0.113.10"]
