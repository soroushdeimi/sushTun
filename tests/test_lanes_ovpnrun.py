"""core/lanes/ovpnrun.py: the OpenVPN process beside the main tunnel.

OpenVPN is its own process and makes its own device, so this module finds the
binary, writes the config we run, starts it, watches its output and stops it.
Every test here uses a fake process and a fake network: nothing starts
openvpn, and nothing touches routes, sysctl or the firewall on this machine.
"""
from __future__ import annotations

import os
import queue
import re
import signal
import stat
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import xray
from xrayui.core.lanes import ovpnrun, store

# What a real pipe hands back when the process is gone: stop iterating.
_EOF = object()

CONF = """client
dev tun
remote vpntun.example 1194 udp
auth-user-pass
<ca>
-----BEGIN CERTIFICATE-----
ROOT
-----END CERTIFICATE-----
</ca>
"""

# Real openvpn output: the markers this module reads, in the order they come.
UP_LOG = (
    "Thu Dec 18 10:00:01 2026 OpenVPN 2.6.14 x86_64-pc-linux-gnu\n"
    "Thu Dec 18 10:00:03 2026 PUSH: Received control message: "
    "'PUSH_REPLY,route 10.77.0.0 255.255.0.0,"
    "route 192.168.9.0 255.255.255.0,dhcp-option DNS 10.77.0.1'\n"
    "Thu Dec 18 10:00:03 2026 Initialization Sequence Completed\n")
AUTH_LOG = (
    "Thu Dec 18 10:00:01 2026 OpenVPN 2.6.14 x86_64-pc-linux-gnu\n"
    "Thu Dec 18 10:00:04 2026 auth-user-pass[01] USER[s3cr3t]\n"
    "Thu Dec 18 10:00:04 2026 Data Channel OFF: received AUTH_FAILED,CRV1\n")
TLS_LOG = (
    "Thu Dec 18 10:00:01 2026 OpenVPN 2.6.14 x86_64-pc-linux-gnu\n"
    "Thu Dec 18 10:00:05 2026 TLS Error: TLS key negotiation failed to occur "
    "within 60 seconds\n")


class FakeProc:
    """A stand-in for subprocess.Popen: scripted output, no real process."""

    instances: list[FakeProc] = []

    def __init__(self, argv, *, script=(), **kwargs):
        self.argv = list(argv)
        self.kwargs = kwargs
        self.script = list(script)
        self.returncode: int | None = None
        self.terminated = 0
        self.killed = 0
        self.waited: list[float] = []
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
        self.waited.append(timeout)
        if self.returncode is None:
            self.returncode = 0
        return self.returncode


class _FakeStdout:
    """The pipe a real Popen hands us: iterating blocks until a line is there
    and ends only when the process ends, exactly as a real pipe does."""

    def __init__(self, script, blocks=False):
        # Everything the script says is written at once, as an unbuffered
        # openvpn is: it sits in the pipe before the first pump(). `blocks`
        # leaves the pipe empty, so iteration waits for feed().
        self._ready: queue.SimpleQueue = queue.SimpleQueue()
        for chunk in (() if blocks else script):
            self.feed(chunk)

    def feed(self, chunk):
        """What the process writes from now on."""
        for line in chunk.splitlines(keepends=True):
            self._ready.put(line)

    def end(self):
        """EOF: the process is gone."""
        self._ready.put(_EOF)

    def __iter__(self):
        return self

    def __next__(self):
        line = self._ready.get()
        if line is _EOF:
            self.closed = True
            raise StopIteration
        return line


class FakeMachine:
    """The seam ovpnrun asks the system through: the interface list, and the
    one sysctl write. Nothing here touches this machine."""

    def __init__(self, ifaces: list[str] | None = None):
        self.ifaces: list[str] = list(ifaces or [])
        self.sysctls: list[str] = []

    def interfaces(self):
        return list(self.ifaces)

    def set_rp_filter(self, device):
        self.sysctls.append(device)


@pytest.fixture
def machine(monkeypatch, tmp_path):
    """ovpnrun on a fake machine: a temp state directory, a fake machine and a
    fake Popen. `machine.scripts` is what the next started process prints, and
    `machine.real_popen` is the real subprocess.Popen, which the tests that
    run a real child need."""
    state = tmp_path / "state"
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: state)
    fake = FakeMachine()
    monkeypatch.setattr(ovpnrun, "_MACHINE", fake)
    # A binary that is there: the search is a separate test below.
    monkeypatch.setattr(ovpnrun, "find_runnable_binary", lambda: "/usr/sbin/openvpn")
    FakeProc.instances.clear()
    scripts: list[list[str]] = []
    blocks: list[bool] = []

    def popen(argv, **kwargs):
        script = scripts.pop(0) if scripts else []
        wait = blocks.pop(0) if blocks else False
        proc_obj = FakeProc(argv, script=script, **kwargs)
        proc_obj.stdout = _FakeStdout(proc_obj.script, blocks=wait)
        return proc_obj

    real_popen = ovpnrun.subprocess.Popen
    real_run = ovpnrun.proc.run
    real_own_pids = ovpnrun._own_pids
    real_bin = ovpnrun.find_runnable_binary
    # Every real seam a test of a real child needs, in one place: the fixture
    # `machine` replaces them all, and a test that wants a real process takes
    # them back one by one.
    real = types.SimpleNamespace(popen=real_popen, run=real_run,
                                 own_pids=real_own_pids,
                                 find_binary=real_bin)
    monkeypatch.setattr(ovpnrun.subprocess, "Popen", popen)
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    # Status looks the lanes up by uid; the tests register them themselves.
    ovpnrun._lanes.clear()
    return types.SimpleNamespace(
        tmp=tmp_path, state=state, net=fake, scripts=scripts, blocks=blocks,
        real=real, procs=lambda: list(FakeProc.instances))


@pytest.fixture
def real_pids(machine, monkeypatch):
    """Every real seam back, for the tests that run a real child: a real
    Popen, a real pgrep and a real `find_runnable_binary`. `machine` had
    replaced all three, because a fake machine knows no process."""
    monkeypatch.setattr(ovpnrun, "_own_pids", machine.real.own_pids)
    monkeypatch.setattr(ovpnrun.proc, "run", machine.real.run)
    monkeypatch.setattr(ovpnrun.subprocess, "Popen", machine.real.popen)
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        machine.real.find_binary)
    return machine


def record(**kw):
    kw.setdefault("kind", "openvpn")
    kw.setdefault("name", "Office")
    kw.setdefault("uid", "lane1")
    kw.setdefault("profile", {"conf": CONF})
    kw.setdefault("wants", ["10.77.0.0/16"])
    kw.setdefault("server_ip", "203.0.113.10")
    return store.LaneRecord(**kw)


def prepare(rec, routes, server_ips=(), device=""):
    """The lane of one record, built the way assemble builds it: the routes are
    already planned, so this is `ovpnrun.prepare` with them handed in."""
    return ovpnrun.prepare(rec, list(routes), list(server_ips), [], device)


def lane_of(machine, rec=None, wants=None):
    """A prepared lane, its config written, and its process started."""
    machine.scripts.append([UP_LOG])
    lane, why, _notes = prepare(rec or record(),
                                ["10.77.0.0/16"] if wants is None else wants,
                                [])
    assert why == "", why
    lane.write()
    lane.start()
    return lane


def silent_lane_of(machine, rec=None, wants=None):
    """A prepared, started lane whose pipe holds nothing: the process has
    printed nothing yet, and its reader thread is waiting on the pipe."""
    machine.blocks.append(True)
    lane, why, _notes = prepare(rec or record(),
                                ["10.77.0.0/16"] if wants is None else wants,
                                [])
    assert why == "", why
    lane.write()
    lane.start()
    return lane


def _wait_read(lane) -> None:
    """Wait until the reader thread has taken the lines off the pipe and put
    them on the queue, so a test knows the next pump() sees them."""
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        if not lane._reader_alive():
            pytest.fail("start() started no reader thread")
        if not lane._proc.stdout._ready.qsize() and lane._lines.qsize():
            return
        time.sleep(0.005)


# --- the binary -------------------------------------------------------------
def _posix(monkeypatch):
    monkeypatch.setattr(ovpnrun, "IS_LINUX", True)
    monkeypatch.setattr(ovpnrun, "IS_MAC", False)
    monkeypatch.setattr(ovpnrun, "IS_WIN", False)


def test_the_linux_search_is_the_sbin_directories_in_order(monkeypatch):
    _posix(monkeypatch)
    found = ovpnrun.find_binary(lambda p: p in ("/usr/sbin/openvpn", "/sbin/openvpn"))
    assert found == "/usr/sbin/openvpn"


def test_a_directory_without_the_binary_is_passed_over(monkeypatch):
    _posix(monkeypatch)
    assert ovpnrun.find_binary(lambda p: p == "/sbin/openvpn") == "/sbin/openvpn"


def test_no_binary_at_all_is_none(monkeypatch):
    _posix(monkeypatch)
    assert ovpnrun.find_binary(lambda _p: False) is None


def _macos(monkeypatch):
    monkeypatch.setattr(ovpnrun, "IS_LINUX", False)
    monkeypatch.setattr(ovpnrun, "IS_MAC", True)
    monkeypatch.setattr(ovpnrun, "IS_WIN", False)


def test_the_macos_search_starts_at_macports(monkeypatch):
    # MacPorts' sbin is first: the only macOS install that is root's without
    # Tunnelblick.
    _macos(monkeypatch)
    found = ovpnrun.find_binary(
        lambda p: p in ("/opt/local/sbin/openvpn", "/opt/homebrew/sbin/openvpn"))
    assert found == "/opt/local/sbin/openvpn"


def test_a_refused_binary_does_not_hide_the_next_one(monkeypatch):
    # The Homebrew file is the user's, so it is refused; the search does not
    # stop there -- the next candidate that passes is what runs.
    _macos(monkeypatch)
    homebrew = "/opt/homebrew/sbin/openvpn"
    found = ovpnrun.find_binary(
        lambda p: p in (homebrew, "/usr/local/sbin/openvpn"),
        allowed=lambda p: p == "/usr/local/sbin/openvpn")
    assert found == "/usr/local/sbin/openvpn"


def test_the_windows_binary_is_under_program_files(monkeypatch):
    monkeypatch.setattr(ovpnrun, "IS_LINUX", False)
    monkeypatch.setattr(ovpnrun, "IS_MAC", False)
    monkeypatch.setattr(ovpnrun, "IS_WIN", True)
    monkeypatch.setenv("ProgramFiles", r"C:\Program Files")
    # The file is not on this machine, so the existence check says it is.
    # The path is compared as this machine spells it: a Windows path only
    # looks the way Windows writes it.
    assert ovpnrun.find_binary(lambda _p: True) \
        == str(Path(r"C:\Program Files") / "OpenVPN" / "bin" / "openvpn.exe")


def test_the_windows_search_falls_back_to_program_files_x86(monkeypatch):
    # A 32-bit OpenVPN on 64-bit Windows lives under ProgramFiles(x86).
    monkeypatch.setattr(ovpnrun, "IS_LINUX", False)
    monkeypatch.setattr(ovpnrun, "IS_MAC", False)
    monkeypatch.setattr(ovpnrun, "IS_WIN", True)
    monkeypatch.delenv("ProgramFiles", raising=False)
    monkeypatch.setenv("ProgramFiles(x86)", r"C:\Program Files (x86)")
    assert ovpnrun.find_binary(lambda _p: True) \
        == str(Path(r"C:\Program Files (x86)") / "OpenVPN" / "bin" / "openvpn.exe")


def test_a_binary_a_local_user_could_write_is_refused(monkeypatch):
    # We run as root, so root would execute whatever the file is.
    writable = types.SimpleNamespace(st_uid=0, st_mode=0o777)
    root_only = types.SimpleNamespace(st_uid=0, st_mode=0o755)
    someone_elses = types.SimpleNamespace(st_uid=501, st_mode=0o755)
    assert ovpnrun._owner_ok(writable) is False
    assert ovpnrun._owner_ok(root_only) is True
    assert ovpnrun._owner_ok(someone_elses) is False


def test_a_missing_binary_drops_the_lane_and_says_to_install_openvpn(monkeypatch):
    monkeypatch.setattr(ovpnrun, "find_binary",
                        lambda exists=None, allowed=None: None)
    monkeypatch.setattr(ovpnrun, "binary_refusal", lambda: "")
    lane, why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert lane is None
    assert "OpenVPN" in why
    assert "install" in why.lower()


# --- which binary may run --------------------------------------------------
def _mac_dirs(path: str, *, bad: str = "") -> dict:
    """Every directory of a macOS path, root's except `bad`, which is the one
    that may be the user's. The chain check walks all of them, so all of them
    have to be there."""
    out: dict[str, object] = {}
    while path and path != "/":
        out[path] = _st(501, 0o755) if path == bad else ROOT_DIR
        path = str(Path(path).parent)
    out["/"] = ROOT_DIR
    return out


def _fake_fs(monkeypatch, files, dirs, links=None):
    """A fake file system for the ownership check: `files` maps a path to its
    (uid, mode), `dirs` to the directories above it, `links` to the symlinks.
    A path that is in none of them is missing, as os.stat would raise.

    ovpnrun's own `os` is replaced, so `os.path.exists` is part of it too: a
    path the fake does not know is not there, whichever call asks.
    """
    links = links or {}
    real_os = ovpnrun.os
    real_path = real_os.path

    def exists(path):
        try:
            _fs_stat(files, dirs, links, path, dir_entry=False)
        except OSError:
            return False
        return True

    fake = types.SimpleNamespace(
        path=types.SimpleNamespace(
            exists=exists, dirname=real_path.dirname, join=real_path.join,
            realpath=lambda p, **_kw: links.get(p, p)),
        environ=real_os.environ,
        stat=lambda path: _fs_stat(files, dirs, links, path, dir_entry=False),
        lstat=lambda path: _fs_stat(files, dirs, links, path, dir_entry=True))
    monkeypatch.setattr(ovpnrun, "os", fake)
    return real_os


def _fs_stat(files, dirs, links, path, *, dir_entry):
    """The stat of `path`. A path the fake does not have raises, exactly as
    os.stat raises for a missing one."""
    if path in links:
        return _fs_stat(files, dirs, links, links[path], dir_entry=dir_entry)
    if dir_entry or path in dirs:
        return dirs[path]
    if path in files:
        return files[path]
    raise FileNotFoundError(path)


def _st(uid: int, mode: int):
    return types.SimpleNamespace(st_uid=uid, st_mode=mode)


ROOT_DIR = _st(0, 0o755)


def test_a_symlink_to_a_root_file_is_the_file_we_run(monkeypatch):
    # The link's own mode is meaningless; what is checked is what it points at.
    _posix(monkeypatch)
    real = "/opt/local/sbin/openvpn"
    _fake_fs(monkeypatch, {real: _st(0, 0o755)},
             {d: ROOT_DIR for d in ("/", "/opt", "/opt/local", "/opt/local/sbin")},
             links={"/opt/local/bin/openvpn": real})
    found = ovpnrun.find_runnable_binary("/opt/local/bin/openvpn")
    assert found == real


def test_a_root_file_in_a_user_owned_directory_is_refused(monkeypatch):
    _posix(monkeypatch)
    home = "/usr/local/sbin/openvpn"
    _fake_fs(monkeypatch, {home: _st(0, 0o755)},
             {"/": ROOT_DIR, "/usr": ROOT_DIR, "/usr/local": ROOT_DIR,
              "/usr/local/sbin": _st(501, 0o755)})
    assert ovpnrun.find_runnable_binary(home) is None
    assert ovpnrun.find_binary() == home
    assert ovpnrun.binary_refusal() == (
        "/usr/local/sbin/openvpn can be changed by other users, so sushTun "
        "does not run it as administrator.")


def test_a_group_writable_file_is_refused(monkeypatch):
    _posix(monkeypatch)
    _fake_fs(monkeypatch, {"/usr/sbin/openvpn": _st(0, 0o775)},
             {"/": ROOT_DIR, "/usr": ROOT_DIR, "/usr/sbin": ROOT_DIR})
    assert ovpnrun.find_runnable_binary("/usr/sbin/openvpn") is None


def test_a_world_writable_directory_above_is_refused(monkeypatch):
    # `/` and the sticky directories are no exception: a directory anybody can
    # write is a directory somebody can swap the file in.
    _posix(monkeypatch)
    _fake_fs(monkeypatch, {"/usr/sbin/openvpn": _st(0, 0o755)},
             {"/": _st(0, 0o1777), "/usr": ROOT_DIR, "/usr/sbin": ROOT_DIR})
    assert ovpnrun.find_runnable_binary("/usr/sbin/openvpn") is None


def test_homebrew_is_refused_with_its_own_reason(monkeypatch):
    # Homebrew's file belongs to the user, so the reason names it and asks for
    # MacPorts.
    _macos(monkeypatch)
    homebrew = "/opt/homebrew/sbin/openvpn"
    _fake_fs(monkeypatch, {homebrew: _st(501, 0o755)},
             {d: ROOT_DIR for d in ("/", "/opt", "/opt/homebrew",
                                    "/opt/homebrew/sbin")})
    assert ovpnrun.find_runnable_binary(homebrew) is None
    assert ovpnrun.binary_refusal() == (
        "OpenVPN from Homebrew can be changed by any of your programs, so "
        "sushTun does not run it as administrator. Install OpenVPN with "
        "MacPorts and try again.")


def test_a_tunnelblick_copy_is_never_returned(monkeypatch):
    # /Applications can be changed by any admin user, so the copy root would
    # execute is not one of ours: not even with the ownership it has.
    _macos(monkeypatch)
    tunnelblick = ("/Applications/Tunnelblick.app/Contents/Resources/openvpn"
                   "/openvpn-2.6.14/openvpn")
    _fake_fs(monkeypatch, {tunnelblick: _st(0, 0o755)},
             _mac_dirs(tunnelblick))
    found = ovpnrun.find_binary(
        lambda p: p == tunnelblick, allowed=ovpnrun._path_allowed)
    assert found is None


def test_a_missing_binary_says_nothing_about_ownership(monkeypatch):
    _posix(monkeypatch)
    _fake_fs(monkeypatch, {}, {"/": ROOT_DIR, "/usr": ROOT_DIR})
    assert ovpnrun.find_binary(lambda _p: False) is None
    assert ovpnrun.binary_refusal() == ""


# --- the device name --------------------------------------------------------
def test_linux_devices_are_stl0_then_stl1(monkeypatch):
    _posix(monkeypatch)
    monkeypatch.setattr(ovpnrun, "IS_MAC", False)
    assert ovpnrun.device_name(0, taken=lambda _n: False) == "stl0"
    assert ovpnrun.device_name(1, taken=lambda _n: False) == "stl1"


def test_a_taken_linux_device_is_passed_over(monkeypatch):
    _posix(monkeypatch)
    assert ovpnrun.device_name(0, taken=lambda n: n in ("stl0", "stl1")) == "stl2"


def test_macos_devices_start_at_utun240(monkeypatch):
    monkeypatch.setattr(ovpnrun, "IS_LINUX", False)
    monkeypatch.setattr(ovpnrun, "IS_MAC", True)
    monkeypatch.setattr(ovpnrun, "IS_WIN", False)
    assert ovpnrun.device_name(0, taken=lambda _n: False) == "utun240"


def test_a_macos_device_in_use_is_passed_over(monkeypatch):
    monkeypatch.setattr(ovpnrun, "IS_LINUX", False)
    monkeypatch.setattr(ovpnrun, "IS_MAC", True)
    monkeypatch.setattr(ovpnrun, "IS_WIN", False)
    assert ovpnrun.device_name(
        0, taken=lambda n: n in ("utun240", "utun241")) == "utun242"


def test_a_device_name_is_never_longer_than_fifteen_characters(monkeypatch):
    _posix(monkeypatch)
    for index in (0, 1, 2):
        assert len(ovpnrun.device_name(index, taken=lambda _n: False)) <= 15


# What `openvpn --show-adapters` prints on Windows: a header line, then one
# line per adapter, the alias in single quotes and the driver after it.
ADAPTERS = (
    "Adapter name                              GUID                                    Driver\n"
    "'Local Area Connection'                   {B7C1B0CD-1E1D-4C04-9E1B-1A2F3C4D5E6F} tap-windows6\n"
    "'Office VPN'                              {0A1B2C3D-4E5F-6A7B-8C9D-0E1F2A3B4C5D} tap-windows6\n")


def _windows(monkeypatch):
    monkeypatch.setattr(ovpnrun, "IS_LINUX", False)
    monkeypatch.setattr(ovpnrun, "IS_MAC", False)
    monkeypatch.setattr(ovpnrun, "IS_WIN", True)


def test_windows_takes_an_adapter_openvpn_lists_and_is_free(monkeypatch):
    _windows(monkeypatch)
    calls: list[list[str]] = []

    def fake_run(args, **_k):
        calls.append(list(args))
        return types.SimpleNamespace(returncode=0, stdout=ADAPTERS, stderr="")

    monkeypatch.setattr(ovpnrun.proc, "run", fake_run)
    assert ovpnrun.windows_adapter("C:/OpenVPN/bin/openvpn.exe") == \
        "Local Area Connection"
    # The binary we found is what is run, not a name from PATH.
    assert calls == [["C:/OpenVPN/bin/openvpn.exe", "--show-adapters"]]


def test_only_the_quoted_name_is_taken(monkeypatch):
    # The GUID and the driver are not the name: the alias is what Xray binds
    # to, so a whole line would never match an interface.
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun.proc, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout=ADAPTERS, stderr=""))
    assert ovpnrun.windows_adapter("openvpn.exe") == "Local Area Connection"


def test_an_adapter_in_use_is_not_taken(monkeypatch):
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun.proc, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout=ADAPTERS, stderr=""))
    assert ovpnrun.windows_adapter("openvpn.exe",
                                   taken={"Local Area Connection"}) == "Office VPN"


def test_no_free_adapter_is_none(monkeypatch):
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun.proc, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout=ADAPTERS, stderr=""))
    assert ovpnrun.windows_adapter(
        "openvpn.exe",
        taken={"Local Area Connection", "Office VPN"}) is None


def test_an_openvpn_that_cannot_list_adapters_gives_none(monkeypatch):
    # macOS 2.7.8 does not know --show-adapters at all: exit 2, no answer.
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun.proc, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=2, stdout="", stderr="Unrecognized option"))
    assert ovpnrun.windows_adapter("openvpn.exe") is None


def test_a_crashed_listing_gives_none(monkeypatch):
    # The binary is there and the listing cannot be read: no adapter, so the
    # lane is dropped with the message about OpenVPN's own installer.
    _windows(monkeypatch)

    def boom(*_a, **_k):
        raise OSError("no openvpn")

    monkeypatch.setattr(ovpnrun.proc, "run", boom)
    assert ovpnrun.windows_adapter("openvpn.exe") is None


# --- the config we write ----------------------------------------------------
def test_a_lane_on_windows_runs_on_an_adapter_and_says_which(machine, monkeypatch):
    # The alias is the interface name Xray binds to, so the tunnel and the
    # outbound cannot use two different adapters.
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun, "xraywg_resolve",
                        lambda _host: "203.0.113.10")
    monkeypatch.setattr(ovpnrun.proc, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout=ADAPTERS, stderr=""))
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: r"C:\Program Files\OpenVPN\bin\openvpn.exe")
    lane, why, _notes = prepare(record(server_ip=""), ["10.77.0.0/16"], [])
    assert why == "", why
    assert lane.device == "Local Area Connection"
    assert lane.device_node == "Local Area Connection"
    assert 'dev-node "Local Area Connection"\n' in lane.config
    # `dev tun` stays: the adapter is named next to it, not instead of it.
    assert "dev-type tun\n" in lane.config
    # The binary prepare() found is the one the listing is asked of.
    asked: list[list[str]] = []

    def record_call(args, **_k):
        asked.append(list(args))
        return types.SimpleNamespace(returncode=0, stdout=ADAPTERS, stderr="")

    monkeypatch.setattr(ovpnrun.proc, "run", record_call)
    machine.net.ifaces = ["Local Area Connection"]
    other, _why, _notes = prepare(record(server_ip="", uid="lane2"),
                                  ["10.77.0.0/16"], [])
    assert other is not None, _why
    assert other.device == "Office VPN"
    assert asked == [[r"C:\Program Files\OpenVPN\bin\openvpn.exe",
                      "--show-adapters"]]


def test_no_free_adapter_drops_the_lane_with_a_message(machine, monkeypatch):
    # Windows has one adapter per lane and OpenVPN's installer adds them.
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun, "xraywg_resolve",
                        lambda _host: "203.0.113.10")
    monkeypatch.setattr(ovpnrun.proc, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout=ADAPTERS, stderr=""))
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: r"C:\Program Files\OpenVPN\bin\openvpn.exe")
    # Both adapters the listing names are already in use.
    machine.net.ifaces = ["Local Area Connection", "Office VPN"]
    lane, why, _notes = prepare(record(server_ip=""), ["10.77.0.0/16"], [])
    assert lane is None
    assert why == ("Office: OpenVPN has no free network adapter. Add one with "
                   "OpenVPN's own installer.")


# --- the config we write ----------------------------------------------------
def test_the_config_is_built_from_the_profile(machine):
    lane, why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert why == ""
    assert "client\n" in lane.config
    assert f"dev {lane.device}\n" in lane.config
    # We add no kernel route: the ranges are Xray's rules, not the device's.
    assert "route " not in lane.config
    # The record's server address is what gets dialled, not the file's name.
    # ovpn.build_config writes the protocol only when it is not udp.
    assert "remote 203.0.113.10 1194\n" in lane.config
    assert "vpntun.example" not in lane.config


def test_a_literal_server_address_is_written_as_it_is(machine):
    rec = record(server_ip="", profile={"conf": CONF.replace("vpntun.example",
                                                            "203.0.113.99")})
    lane, _why, _notes = prepare(rec, ["10.77.0.0/16"], [])
    assert "remote 203.0.113.99 1194\n" in lane.config


# --- several servers -------------------------------------------------------
def test_each_remote_gets_its_own_address(machine, monkeypatch):
    # The first server's address used to be written over ALL of them, so the
    # second was dialled at the first's port on the first's address.
    answers = {"one.example": "203.0.113.10", "two.example": "203.0.113.11"}
    monkeypatch.setattr(ovpnrun, "xraywg_resolve",
                        lambda host: answers[host])
    text = ("client\ndev tun\nremote one.example 1194 udp\n"
            "remote two.example 1195 tcp-client\n")
    lane, why, _notes = prepare(record(server_ip="", profile={"conf": text}),
                                ["10.77.0.0/16"], [])
    assert why == ""
    assert "remote 203.0.113.10 1194\n" in lane.config
    assert "remote 203.0.113.11 1195 tcp-client\n" in lane.config
    assert lane.server_ips == ["203.0.113.10", "203.0.113.11"]
    # `server_ip` is the first of them, which is the one dialled.
    assert lane.server_ip == "203.0.113.10"


def test_a_server_that_does_not_resolve_is_dropped_and_the_lane_runs(machine, monkeypatch):
    def resolve(host):
        if host == "dead.example":
            raise OSError("no such name")
        return "203.0.113.10"

    monkeypatch.setattr(ovpnrun, "xraywg_resolve", resolve)
    text = ("client\ndev tun\nremote dead.example 1194 udp\n"
            "remote live.example 1195 udp\n")
    lane, why, _notes = prepare(record(server_ip="", profile={"conf": text}),
                                ["10.77.0.0/16"], [])
    assert why == ""
    assert "dead.example" not in lane.config
    assert lane.server_ips == ["203.0.113.10"]
    # One remote line, at the address of the one that answered.
    assert lane.config.count("remote ") == 1


def test_a_dead_first_server_does_not_move_the_second_to_its_port(machine, monkeypatch):
    # A:1194 is gone and B:443 is there. The addresses used to be handed out
    # in order over the remotes that were left, so B's address ended up at
    # A's port; each remote must keep its own.
    answers = {"a.example": "203.0.113.10", "b.example": "203.0.113.11"}
    monkeypatch.setattr(ovpnrun, "xraywg_resolve",
                        lambda host: answers[host]
                        if host == "b.example"
                        else (_ for _ in ()).throw(OSError("no such name")))
    text = ("client\ndev tun\nremote a.example 1194 udp\n"
            "remote b.example 443 udp\n")
    lane, why, _notes = prepare(record(server_ip="", profile={"conf": text}),
                                ["10.77.0.0/16"], [])
    assert why == ""
    assert lane.remote_ips == ["", "203.0.113.11"]
    # One address per remote, without the dead one and without repeats.
    assert lane.server_ips == ["203.0.113.11"]
    assert lane.server_ip == "203.0.113.11"
    assert "remote 203.0.113.11 443\n" in lane.config
    assert lane.config.count("remote ") == 1


def test_a_file_whose_servers_all_fail_drops_the_lane_with_a_reason(machine, monkeypatch):
    monkeypatch.setattr(ovpnrun, "xraywg_resolve",
                        lambda _host: (_ for _ in ()).throw(OSError("no")))
    text = "client\ndev tun\nremote one.example 1194 udp\nremote two.example 1195 udp\n"
    lane, why, _notes = prepare(record(server_ip="", profile={"conf": text}),
                                ["10.77.0.0/16"], [])
    assert lane is None
    assert why == "Office: none of its servers resolved"


def test_the_stored_profile_is_never_written_over(machine, monkeypatch):
    # The config is built from a COPY: the lane's own profile still names the
    # hosts, so a second run resolves and writes them again.
    answers = {"one.example": "203.0.113.10", "two.example": "203.0.113.11"}
    monkeypatch.setattr(ovpnrun, "xraywg_resolve", lambda host: answers[host])
    text = ("client\ndev tun\nremote one.example 1194 udp\n"
            "remote two.example 1195 udp\n")
    rec = record(server_ip="", profile={"conf": text})
    lane, _why, _notes = prepare(rec, ["10.77.0.0/16"], [])
    assert lane is not None
    # The lane's own profile is untouched: the addresses went into a copy.
    assert [r.host for r in lane.profile.remotes] == ["one.example",
                                                      "two.example"]
    assert lane.server_ips == ["203.0.113.10", "203.0.113.11"]
    # A second lane from the same record gets the same two addresses.
    again, _why, _notes = prepare(rec, ["10.77.0.0/16"], [])
    assert again is not None
    assert again.server_ips == ["203.0.113.10", "203.0.113.11"]
    assert "remote 203.0.113.10 1194\n" in again.config
    assert "remote 203.0.113.11 1195\n" in again.config


def test_the_record_address_stands_for_every_remote(machine):
    # What the user saved is what is dialled, and the file's own hosts are
    # kept only for their ports and protocols.
    rec = record(server_ip="203.0.113.7")
    lane, _why, _notes = prepare(rec, ["10.77.0.0/16"], [])
    assert lane.server_ips == ["203.0.113.7"]
    assert lane.server_ip == "203.0.113.7"


def test_verify_x509_name_and_remote_cert_tls_survive(machine):
    text = CONF + "verify-x509-name vpn.example name\nremote-cert-tls server\n"
    lane, _why, _notes = prepare(record(profile={"conf": text}),
                                 ["10.77.0.0/16"], [])
    assert "verify-x509-name vpn.example name\n" in lane.config
    assert "remote-cert-tls server\n" in lane.config


def test_the_files_are_named_before_the_config_is_built(machine):
    # The config says which credentials file to read, so the paths exist the
    # moment prepare() answers -- not only after write().
    lane, why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert why == ""
    assert lane.config_path == machine.state / "lane-lane1.conf"
    assert lane.auth_path == machine.state / "lane-lane1.auth"
    assert f"auth-user-pass {lane.auth_path}\n" in lane.config


def test_the_files_go_in_the_state_directory_at_mode_0600(machine):
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    assert lane.config_path.parent == machine.state
    assert stat.S_IMODE(os.stat(lane.config_path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(lane.auth_path).st_mode) == 0o600


def test_the_files_are_never_in_the_users_folder(machine):
    lane, _why, _notes = prepare(record(file="/home/user/office.ovpn"),
                                 ["10.77.0.0/16"], [])
    lane.write()
    assert lane.config_path.parent == machine.state


def test_the_credentials_file_stays_while_the_process_runs(machine):
    # openvpn reads it again at every renegotiation, so it must not be gone
    # when the tunnel is up.
    lane = lane_of(machine)
    lane.pump()
    assert lane.state == ovpnrun.UP
    assert lane.auth_path.exists()
    assert f"auth-user-pass {lane.auth_path}\n" in lane.config


def test_the_credentials_file_is_gone_when_the_process_ends(machine):
    lane = lane_of(machine)
    machine.procs()[0].returncode = 0
    lane.reap()
    assert not lane.auth_path.exists()


def test_a_lane_with_no_credentials_writes_no_file(machine):
    text = CONF.replace("auth-user-pass\n", "")
    lane, _why, _notes = prepare(record(profile={"conf": text}),
                                 ["10.77.0.0/16"], [])
    lane.write()
    assert lane.auth_path is None


def test_no_route_line_is_written_for_the_planners_ranges(machine):
    # The ranges are Xray's rules. A `route` line would put them on
    # the device as well and bypass what the planner decided.
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert lane.routes == ["10.77.0.0/16"]
    assert "route " not in lane.config


def test_no_auth_nocache_when_the_credentials_file_is_used(machine):
    # openvpn re-reads the file at every renegotiation and fails on an empty one.
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert "auth-nocache" not in lane.config


def test_the_password_is_written_to_the_file_not_into_the_config(machine):
    rec = record(password="s3cr3t", username="user")
    lane, _why, _notes = prepare(rec, ["10.77.0.0/16"], [])
    lane.write()
    assert "s3cr3t" not in lane.config
    assert lane.auth_path.read_text(encoding="utf-8").split("\n") == ["user", "s3cr3t", ""]


def test_the_config_file_never_holds_the_password(machine):
    rec = record(password="s3cr3t")
    lane, _why, _notes = prepare(rec, ["10.77.0.0/16"], [])
    lane.write()
    assert "s3cr3t" not in lane.config_path.read_text(encoding="utf-8")


# --- the output -------------------------------------------------------------
def test_a_completed_initialisation_is_up(machine):
    lane = lane_of(machine)
    lane.pump()
    assert lane.state == ovpnrun.UP


def test_the_pushed_ranges_are_read_out_of_the_log(machine):
    lane = lane_of(machine)
    lane.pump()
    assert lane.pushed.routes == ["10.77.0.0/16", "192.168.9.0/24"]
    assert lane.pushed.dns == ["10.77.0.1"]


def test_auth_failed_is_failed_with_a_plain_reason(machine):
    machine.scripts.append([AUTH_LOG])
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.start()
    lane.pump()
    assert lane.state == ovpnrun.FAILED
    assert lane.reason
    assert lane.wait_seconds is None


def test_a_tls_failure_stays_connecting_with_a_reason(machine):
    # A lost packet is common and openvpn retries by itself.
    machine.scripts.append([TLS_LOG])
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.start()
    lane.pump()
    assert lane.state == ovpnrun.CONNECTING
    assert lane.reason
    assert ovpnrun.status(lane.uid).reason == lane.reason


def test_a_credential_is_never_logged(machine):
    machine.scripts.append([AUTH_LOG])
    lane, _why, _notes = prepare(record(password="s3cr3t"), ["10.77.0.0/16"], [])
    lane.write()
    lane.start()
    lines = lane.pump()
    assert lines
    assert "s3cr3t" not in "".join(lines)


def test_the_last_lines_are_kept_for_the_user(machine):
    lane = lane_of(machine)
    lane.pump()
    assert lane.tail
    assert all(line.strip() for line in lane.tail)
    assert any("Initialization Sequence Completed" in line for line in lane.tail)


def test_rp_filter_is_set_on_the_device_once_it_is_up(machine, monkeypatch):
    # The device is only written to once it exists, and only on Linux: with
    # `all.rp_filter=1` every reply would otherwise be dropped.
    monkeypatch.setattr(ovpnrun, "IS_LINUX", True)
    machine.net.ifaces = ["stl0"]
    machine.scripts.append([UP_LOG])
    lane, why, _notes = prepare(record(), ["10.77.0.0/16"], [], device="stl0")
    assert why == ""
    lane.write()
    lane.start()
    lane.pump()
    assert lane.state == ovpnrun.UP
    assert machine.net.sysctls == ["stl0"]


def test_a_device_that_is_up_is_not_looked_up_again(machine, monkeypatch):
    # The lookup is a command: twice a second for a whole session is a waste.
    monkeypatch.setattr(ovpnrun, "IS_LINUX", True)
    machine.net.ifaces = ["stl0"]
    machine.scripts.extend([[UP_LOG], [UP_LOG]])
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [], device="stl0")
    lane.start()
    for _turn in range(5):
        lane.pump()
    assert machine.net.sysctls == ["stl0"]
    # openvpn restarted by itself: the same process, a new device.
    lane._lines.put(UP_LOG)
    lane.pump()
    lane.pump()
    assert machine.net.sysctls == ["stl0"] * 2
    # So does a new run.
    lane.restart()
    lane.pump()
    assert machine.net.sysctls == ["stl0"] * 3


def test_rp_filter_is_left_alone_when_the_device_has_not_appeared(machine, monkeypatch):
    # Xray may start before the device exists, so "not yet" is not a failure:
    # the write happens on the next pass, once the device is there. The pump
    # is called again with what openvpn then says, exactly as the caller does.
    monkeypatch.setattr(ovpnrun, "IS_LINUX", True)
    machine.scripts.append([UP_LOG])
    lane, why, _notes = prepare(record(), ["10.77.0.0/16"], [], device="stl0")
    assert why == ""
    lane.write()
    lane.start()
    lane.pump()
    assert machine.net.sysctls == []
    machine.net.ifaces = ["stl0"]
    machine.scripts.append(["ping-restart: 60 seconds\n"])
    lane.pump()
    assert machine.net.sysctls == ["stl0"]


def test_rp_filter_is_left_alone_on_macos(machine, monkeypatch):
    monkeypatch.setattr(ovpnrun, "IS_LINUX", False)
    monkeypatch.setattr(ovpnrun, "IS_MAC", True)
    machine.net.ifaces = ["utun240"]
    lane = lane_of(machine)
    lane.pump()
    assert lane.state == ovpnrun.UP
    assert machine.net.sysctls == []


# --- the restart ladder -----------------------------------------------------
def test_the_waits_grow_and_stop_at_sixty_seconds():
    assert ovpnrun.RETRY_WAITS == (2, 5, 15, 30, 60)


def test_a_lane_that_died_is_retried_after_two_seconds(machine):
    lane = lane_of(machine)
    machine.procs()[0].returncode = 1
    lane.reap()
    assert lane.state == ovpnrun.RETRYING
    assert lane.wait_seconds == 2


def test_twelve_failures_in_a_row_give_the_ladder_then_sixty_forever(machine):
    lane = lane_of(machine)
    expected = list(ovpnrun.RETRY_WAITS) + [60] * 7
    for index in range(12):
        machine.procs()[-1].returncode = 1
        lane.reap()
        assert lane.state == ovpnrun.RETRYING
        assert lane.wait_seconds == expected[index], index
        machine.scripts.append([""])
        lane.restart()


def test_after_an_up_run_the_ladder_starts_at_two_seconds_again(machine):
    # A run that came up is a new run: its own first failure waits 2 s, not
    # the 60 s the ladder had reached before it.
    lane = lane_of(machine)
    waits = []
    for _ in range(11):
        machine.procs()[-1].returncode = 1
        lane.reap()
        waits.append(lane.wait_seconds)
        machine.scripts.append([""])
        lane.restart()
    assert waits == [2, 5, 15, 30, 60, 60, 60, 60, 60, 60, 60]
    machine.scripts.append([UP_LOG])
    lane.restart()
    lane.pump()
    assert lane.state == ovpnrun.UP
    machine.procs()[-1].returncode = 1
    lane.reap()
    assert lane.state == ovpnrun.RETRYING
    assert lane.wait_seconds == 2


def test_auth_failed_schedules_no_wait(machine):
    lane = lane_of(machine)
    lane.pump()
    machine.procs()[0].returncode = 1
    lane.reap()
    assert lane.wait_seconds == 2
    machine.scripts.append([AUTH_LOG])
    lane.restart()
    lane.pump()
    assert lane.state == ovpnrun.FAILED
    assert lane.wait_seconds is None
    machine.procs()[-1].returncode = 1
    lane.reap()
    assert lane.state == ovpnrun.FAILED
    assert lane.wait_seconds is None


def test_a_start_with_no_binary_fails_and_starts_nothing(machine, monkeypatch):
    # The binary is there when prepare() answers and gone by the time the lane
    # is started, so start() -- not prepare() -- has to say so.
    machine.scripts.append([UP_LOG])
    lane, why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert why == ""
    monkeypatch.setattr(ovpnrun, "find_runnable_binary", lambda: None)
    lane.start()
    assert machine.procs() == []
    assert lane.state == ovpnrun.FAILED
    assert lane.reason
    assert lane.wait_seconds is None


def test_auth_failed_is_not_retried_after_a_good_run(machine):
    lane = lane_of(machine)
    lane.pump()
    assert lane.state == ovpnrun.UP
    machine.procs()[0].returncode = 1
    lane.reap()
    assert lane.state == ovpnrun.RETRYING
    machine.scripts.append([AUTH_LOG])
    lane.restart()
    lane.pump()
    assert lane.state == ovpnrun.FAILED
    # The wait is gone with the failure: nothing is scheduled any more.
    assert lane.wait_seconds is None
    lane.reap()
    assert lane.state == ovpnrun.FAILED


# --- stopping ---------------------------------------------------------------
def test_stop_terminates_then_kills_after_three_seconds(machine):
    lane = lane_of(machine)
    fake = machine.procs()[0]

    def hung_wait(timeout=None):
        fake.waited.append(timeout)
        raise subprocess.TimeoutExpired(lane.device, timeout)

    fake.wait = hung_wait
    lane.stop()
    assert fake.terminated == 1
    # Three seconds of grace, then the kill, then three more before giving up.
    assert fake.waited == [3.0, 3.0]
    assert fake.killed == 1


def test_a_clean_terminate_is_not_killed(machine):
    lane = lane_of(machine)
    fake = machine.procs()[0]
    fake.wait = lambda timeout=None: fake.waited.append(timeout) or 0
    lane.stop()
    assert fake.terminated == 1
    assert fake.killed == 0


def test_a_pid_file_is_written_and_removed(machine):
    lane = lane_of(machine)
    assert lane.pid_path.exists()
    assert int(lane.pid_path.read_text(encoding="utf-8")) == machine.procs()[0].pid
    lane.stop()
    assert not lane.pid_path.exists()


def test_a_pid_that_is_not_ours_is_not_killed(machine, monkeypatch):
    # The pid file of a crashed run: that pid belongs to another program now.
    # The process table is the only thing that can tell, so it is faked.
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [7777])
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.pid_path.write_text("4242\n", encoding="utf-8")
    assert lane.adopt() is False
    assert lane.alive() is False
    lane.stop()
    # Nothing was started and nothing was killed: the pid is not ours.
    assert machine.procs() == []


def test_a_live_openvpn_of_ours_is_adopted_and_ended(machine, monkeypatch):
    # The process a crashed app session left: the pid file names it and the
    # process table says it is still an openvpn of ours, so stop() ends it.
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [4242])
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.pid_path.write_text("4242\n", encoding="utf-8")
    assert lane.adopt() is True
    assert lane.alive() is True
    stopped: list[int] = []
    monkeypatch.setattr(ovpnrun, "_stop_pid",
                        lambda pid, _config=None: stopped.append(pid) or True)
    lane.stop()
    assert stopped == [4242]
    # The pid file and the credentials go with it, and no process was started.
    assert not lane.pid_path.exists()
    assert not lane.auth_path.exists()
    assert machine.procs() == []


def test_a_live_openvpn_of_ours_that_will_not_end_keeps_its_files(machine, monkeypatch):
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [4242])
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.pid_path.write_text("4242\n", encoding="utf-8")
    monkeypatch.setattr(ovpnrun, "_stop_pid", lambda _pid, _config=None: False)
    lane.stop()
    assert lane.pid_path.exists()
    assert machine.procs() == []


def test_an_openvpn_we_never_started_is_left_alone(machine):
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    assert lane.adopt() is False
    lane.stop()
    assert lane.state == ovpnrun.IDLE
    assert machine.procs() == []


# --- only our own processes --------------------------------------------------
def test_the_pattern_is_our_config_path_at_the_end_of_the_command_line(machine):
    # The path, escaped, and the end of the command line.
    cfg = machine.state / "lane-lane1.conf"
    pattern = ovpnrun._own_pattern(cfg)
    assert pattern == f"--config {re.escape(str(cfg))}$"
    assert re.compile(pattern).search(f"/usr/sbin/openvpn --config {cfg}")
    # Another client's config, and a longer path that starts with ours: not
    # ours, so neither is matched.
    assert not re.compile(pattern).search(
        "/usr/sbin/openvpn --config /home/u/office.ovpn")
    assert not re.compile(pattern).search(f"/usr/sbin/openvpn --config {cfg}.bak")


def test_a_path_with_a_dot_is_not_matched_as_any_character(machine):
    # The dot in a directory name is literal, exactly as in the xray pattern.
    cfg = machine.state / "lane-one.conf"
    pattern = ovpnrun._own_pattern(cfg)
    assert re.compile(pattern).search(f"openvpn --config {cfg}")
    assert not re.compile(pattern).search(
        f"openvpn --config {str(cfg).replace('lane-one', 'lanexone')}")


def test_pgrep_is_asked_for_the_command_line_not_the_image_name(real_pids, machine, monkeypatch):
    # The argv the real pgrep is asked for, on POSIX: `real_pids` puts the real
    # process table back, so this is the command the real one gets.
    _posix(monkeypatch)
    calls: list[list[str]] = []
    monkeypatch.setattr(
        ovpnrun.proc, "run",
        lambda args, **kw: calls.append(list(args))
        or types.SimpleNamespace(returncode=0, stdout="4242\n", stderr=""))
    cfg = machine.state / "lane-lane1.conf"
    assert ovpnrun._own_pids(cfg) == [4242]
    assert calls == [["pgrep", "-f", "--", f"--config {re.escape(str(cfg))}$"]]


def test_a_process_table_that_answers_nothing_gives_no_pids(machine, monkeypatch):
    monkeypatch.setattr(ovpnrun.proc, "run", lambda *a, **k:
                        types.SimpleNamespace(returncode=1, stdout="", stderr=""))
    assert ovpnrun._own_pids(machine.state / "lane-lane1.conf") == []


def test_the_windows_query_asks_for_openvpn_with_the_path_in_an_env_var(
        real_pids, machine, monkeypatch):
    _posix(monkeypatch)
    monkeypatch.setattr(ovpnrun, "IS_WIN", True)
    seen: list[tuple[str, dict]] = []

    def query(script, **kw):
        seen.append((script, kw.get("env", {})))
        return ["4242"]

    monkeypatch.setattr(ovpnrun.proc, "ps_lines", query)
    assert ovpnrun._own_pids(machine.state / "lane-lane1.conf") == [4242]
    script, env = seen[0]
    assert "Win32_Process" in script and "openvpn.exe" in script
    assert "[regex]::Escape($env:SUSHTUN_CONFIG)" in script
    # The path crosses in an environment variable, never inside the script.
    assert env == {"SUSHTUN_CONFIG": str(machine.state / "lane-lane1.conf")}
    assert "lane-lane1.conf" not in script


def test_the_windows_query_is_the_one_xray_builds_word_for_word(
        real_pids, machine, monkeypatch):
    # The same script xray._own_pids builds, with the image name and the
    # option replaced: two patterns drifting apart would find the two cores
    # by different rules.
    _posix(monkeypatch)
    monkeypatch.setattr(ovpnrun, "IS_WIN", True)
    ours = _windows_script(
        ovpnrun, lambda: ovpnrun._own_pids(machine.state / "lane-lane1.conf"))
    theirs = _windows_script(xray, xray._own_pids)
    assert ours == theirs.replace("xray.exe", "openvpn.exe") \
        .replace("' -c \"?'", "' --config \"?'")


def _windows_script(module, call) -> str:
    """The PowerShell text `call` asks for, with nothing run. `call` is a
    function that ends in `module._own_pids(...)`.
    """
    seen: list[str] = []

    def query(script, **_kw):
        seen.append(script)
        return []

    original = module.proc.ps_lines
    module.proc.ps_lines = query
    try:
        call()
    finally:
        module.proc.ps_lines = original
    assert len(seen) == 1
    return seen[0]


def test_an_own_pids_lookup_of_an_unreadable_table_is_no_pids(machine, monkeypatch):
    # pgrep is gone or wedged: an unknown is no process, so nothing is killed.
    def boom(*_a, **_k):
        raise OSError("no pgrep")

    monkeypatch.setattr(ovpnrun.proc, "run", boom)
    assert ovpnrun._own_pids(machine.state / "lane-lane1.conf") == []


# --- the leftovers of a crash ------------------------------------------------
def _lane_files(machine, uid: str, pid: str) -> None:
    """One leftover lane's three files, as a crash would leave them."""
    (machine.state / f"lane-{uid}.conf").write_text("client\n", encoding="utf-8")
    (machine.state / f"lane-{uid}.pid").write_text(f"{pid}\n", encoding="utf-8")
    (machine.state / f"lane-{uid}.auth").write_text("user\ns3cr3t\n",
                                                    encoding="utf-8")


def test_stop_leftovers_ends_the_processes_and_clears_the_files(machine, monkeypatch):
    # The process table is the only thing that says what is ours: it names the
    # pid the file has, so both halves of the sweep have something to end.
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [4242])
    machine.state.mkdir(parents=True, exist_ok=True)
    _lane_files(machine, "lane1", "4242")
    _lane_files(machine, "lane2", "4242")
    ended: list[int] = []
    monkeypatch.setattr(ovpnrun, "_stop_pid",
                        lambda pid, _config=None: ended.append(pid) or True)
    assert ovpnrun.stop_leftovers() == ["lane1", "lane2"]
    assert ended == [4242, 4242]
    assert sorted(p.name for p in machine.state.iterdir()) == []


def test_stop_leftovers_keeps_the_files_of_something_that_is_not_a_lane(machine):
    # No `lane-*.conf` at all: a pid file alone is not a lane, so nothing of
    # it is touched and nothing is ended.
    machine.state.mkdir(parents=True, exist_ok=True)
    (machine.state / "lanes.json").write_text("[]\n", encoding="utf-8")
    (machine.state / "config.runtime.json").write_text("{}\n", encoding="utf-8")
    (machine.state / "lane-lane1.pid").write_text("4242\n", encoding="utf-8")
    ended: list[int] = []
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [4242])
    monkeypatch.setattr(ovpnrun, "_stop_pid",
                        lambda pid, _config=None: ended.append(pid) or True)
    try:
        assert ovpnrun.stop_leftovers() == []
    finally:
        monkeypatch.undo()
    assert ended == []
    assert (machine.state / "lanes.json").exists()
    assert (machine.state / "lane-lane1.pid").exists()


def test_stop_leftovers_with_nothing_to_sweep(machine):
    assert ovpnrun.stop_leftovers() == []


def test_stop_leftovers_removes_a_broken_pid_file_too(machine, monkeypatch):
    # Nothing to end: the file is gone instead of staying behind.
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    machine.state.mkdir(parents=True, exist_ok=True)
    _lane_files(machine, "lane1", "not a pid")
    ended: list[int] = []
    monkeypatch.setattr(ovpnrun, "_stop_pid",
                        lambda pid, _config=None: ended.append(pid) or True)
    ovpnrun.stop_leftovers()
    assert ended == []
    assert sorted(p.name for p in machine.state.iterdir()) == []


def test_a_pid_file_that_names_a_gone_process_leaves_no_files(machine, monkeypatch):
    # The leftover's process died before the sweep ran. The table names no pid
    # for the lane, so nothing is ended, and the three files do not stay
    # behind: there is no process left to keep them for.
    machine.state.mkdir(parents=True, exist_ok=True)
    _lane_files(machine, "lane1", "4242")
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    monkeypatch.setattr(ovpnrun, "_pid_alive", lambda _pid, _config=None: False)
    ended: list[int] = []
    monkeypatch.setattr(ovpnrun, "_stop_pid",
                        lambda pid, _config=None: ended.append(pid) or True)
    ovpnrun.stop_leftovers()
    assert ended == []
    assert sorted(p.name for p in machine.state.iterdir()) == []


def test_a_leftover_the_process_table_does_not_name_loses_its_files(machine, monkeypatch):
    # The pid file of a crashed run names a program that is still running and
    # is not an openvpn of ours: nothing of ours to end, so nothing stays. The
    # .auth holds a password, so a lane with no process left does not keep it.
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    machine.state.mkdir(parents=True, exist_ok=True)
    _lane_files(machine, "lane1", "4242")
    ended: list[int] = []
    monkeypatch.setattr(ovpnrun, "_stop_pid",
                        lambda pid, _config=None: ended.append(pid) or True)
    # The pid is another program's, and it is still running.
    monkeypatch.setattr(ovpnrun, "_pid_alive", lambda _pid, _config=None: True)
    ovpnrun.stop_leftovers()
    assert ended == []
    assert sorted(p.name for p in machine.state.iterdir()) == []


def test_a_leftover_that_will_not_end_keeps_its_files(machine, monkeypatch):
    # One of ours that survives SIGTERM and SIGKILL: the lane stays, because
    # its config is still the one the running process reads.
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [4242])
    machine.state.mkdir(parents=True, exist_ok=True)
    _lane_files(machine, "lane1", "4242")
    monkeypatch.setattr(ovpnrun, "_pid_alive", lambda _pid, _config=None: True)
    monkeypatch.setattr(ovpnrun, "_stop_pid", lambda _pid, _config=None: False)
    ovpnrun.stop_leftovers()
    assert (machine.state / "lane-lane1.conf").exists()
    assert (machine.state / "lane-lane1.pid").exists()


# --- status for the UI ------------------------------------------------------
def test_an_unknown_lane_has_no_status(machine):
    assert ovpnrun.status("nope").state == ovpnrun.IDLE


def test_status_goes_connecting_up_retrying(machine):
    lane = lane_of(machine)
    assert ovpnrun.status(lane.uid).state == ovpnrun.CONNECTING
    lane.pump()
    assert ovpnrun.status(lane.uid).state == ovpnrun.UP
    machine.procs()[0].returncode = 1
    lane.reap()
    status = ovpnrun.status(lane.uid)
    assert status.state == ovpnrun.RETRYING
    assert status.seconds == 2


def test_status_of_a_failed_lane_carries_its_reason(machine):
    machine.scripts.append([AUTH_LOG])
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.start()
    lane.pump()
    status = ovpnrun.status(lane.uid)
    assert status.state == ovpnrun.FAILED
    assert status.reason == lane.reason


def test_a_first_run_with_pushed_ranges_asks_for_a_reconnect(machine):
    # No wants and nothing learned: the lane comes up, stores what was pushed
    # and says so, rather than silently routing nothing.
    machine.scripts.append([UP_LOG])
    lane, _why, _notes = prepare(record(wants=[], learned=[]), [], [])
    assert lane is not None
    assert lane.needs_reconnect is True
    lane.write()
    lane.start()
    lane.pump()
    assert lane.state == ovpnrun.UP
    assert lane.learned == ["10.77.0.0/16", "192.168.9.0/24"]


def test_a_lane_with_learned_ranges_needs_no_reconnect(machine):
    rec = record(wants=[], learned=["10.77.0.0/16"])
    lane, _why, _notes = prepare(rec, ["10.77.0.0/16"], [])
    assert lane.needs_reconnect is False
    assert lane.routes == ["10.77.0.0/16"]


# --- reading the pipe without blocking --------------------------------------
def test_pump_returns_at_once_when_the_process_has_said_nothing(machine):
    # read() on the pipe would block until openvpn ends; the reader thread
    # and the queue mean pump() only takes what is already there.
    lane = silent_lane_of(machine)
    started = time.monotonic()
    assert lane.pump() == []
    assert time.monotonic() - started < 0.2
    assert lane.state == ovpnrun.CONNECTING


def test_a_line_given_later_is_read_by_the_next_pump(machine):
    lane = silent_lane_of(machine)
    machine.procs()[0].stdout.feed("ping-restart: 60 seconds\n")
    _wait_read(lane)
    # The reader thread put it on the queue already: pump() takes it from
    # there, without touching the pipe.
    lines = lane.pump()
    assert lines == ["ping-restart: 60 seconds"]
    assert lane.tail == ["ping-restart: 60 seconds"]


def test_an_auth_failure_of_the_first_run_does_not_fail_the_second(machine):
    # The marker of a finished run must not decide the state of the next one.
    machine.blocks.append(True)
    first, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert _why == ""
    first.write()
    first.start()
    first._proc.stdout.feed(AUTH_LOG)
    _wait_read(first)
    first.pump()
    assert first.state == ovpnrun.FAILED
    machine.procs()[0].returncode = 1
    first.reap()
    machine.scripts.append([UP_LOG])
    first.restart()
    assert first.state == ovpnrun.CONNECTING
    _wait_read(first)
    first.pump()
    assert first.state == ovpnrun.UP
    assert first.reason == ""


def test_a_marker_of_the_earlier_lines_is_not_read_again(machine):
    # The tail is the last twenty lines and each line is handled once: the
    # AUTH_FAILURE of a run that already came back cannot fail the new one.
    lane = silent_lane_of(machine)
    lane._proc.stdout.feed(AUTH_LOG)
    _wait_read(lane)
    lane.pump()
    assert lane.state == ovpnrun.FAILED
    lane.state = ovpnrun.RETRYING
    lane.pump()
    assert lane.state == ovpnrun.RETRYING


def test_the_tail_never_grows_past_twenty_lines(machine):
    lane = silent_lane_of(machine)
    for index in range(50):
        lane._proc.stdout.feed(f"line {index}\n")
        _wait_read(lane)
        lane.pump()
    assert len(lane.tail) == ovpnrun.TAIL_LINES == 20
    assert lane.tail[-1] == "line 49"
    assert lane.tail[0] == "line 30"


def test_the_pushed_ranges_come_from_the_push_lines_of_this_run(machine):
    # Only PUSH_REPLY lines are kept, and they are parsed when the UP line
    # comes -- so a push of an earlier run is never read again.
    lane = lane_of(machine)
    lane.pump()
    assert lane.pushed.routes == ["10.77.0.0/16", "192.168.9.0/24"]
    assert lane.pushed.dns == ["10.77.0.1"]
    lane._proc.stdout.feed("ping-restart: 60 seconds\n")
    lane.pump()
    assert lane.pushed.routes == ["10.77.0.0/16", "192.168.9.0/24"]


def test_the_pushed_ranges_are_parsed_only_when_the_up_line_comes(machine):
    # The push arrives first and the UP line after it: the ranges of this run
    # are read then, and nothing before the UP line counts as up.
    lane = silent_lane_of(machine)
    lane._proc.stdout.feed(UP_LOG.split("Initialization Sequence Completed")[0])
    _wait_read(lane)
    lane.pump()
    assert lane.state == ovpnrun.CONNECTING
    assert lane.pushed.routes == []
    lane._proc.stdout.feed("Initialization Sequence Completed\n")
    _wait_read(lane)
    lane.pump()
    assert lane.state == ovpnrun.UP
    assert lane.pushed.routes == ["10.77.0.0/16", "192.168.9.0/24"]


def test_the_status_shape_is_the_same_for_a_wireguard_lane(machine):
    # "up" while connected, and nothing else: a WireGuard lane has no process.
    assert ovpnrun.status("wg", connected=True).state == ovpnrun.UP
    assert ovpnrun.status("wg", connected=False).state == ovpnrun.IDLE


# --- a real child process ----------------------------------------------------
def _start_child(machine, path,
                 script="import time; time.sleep(60)") -> subprocess.Popen:
    """A real process whose command line ends the way our own openvpn's does:
    the lane config of the state directory is the last argument, as it is in
    `start()`. The real Popen, because the fake one has no process."""
    return machine.real.popen(
        [sys.executable, "-c", script, "--config", str(path)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _reap(*procs) -> None:
    for proc_obj in procs:
        if proc_obj.poll() is None:
            proc_obj.kill()
        proc_obj.wait(timeout=5)


def test_a_real_child_of_our_config_is_found_and_the_other_one_is_not(
        real_pids, machine):
    machine.state.mkdir(parents=True, exist_ok=True)
    ours = machine.state / "lane-lane1.conf"
    theirs = machine.state / "lane-lane2.conf"
    mine = _start_child(machine, ours)
    other = _start_child(machine, theirs)
    try:
        # The user's own openvpn and an openvpn server are the second one:
        # the same binary and another config, so only ours is reported.
        assert ovpnrun._own_pids(ours) == [mine.pid]
        assert ovpnrun._own_pids(theirs) == [other.pid]
    finally:
        _reap(mine, other)


def test_a_real_child_of_our_config_is_ended_by_stop(real_pids, machine):
    machine.state.mkdir(parents=True, exist_ok=True)
    ours = machine.state / "lane-lane1.conf"
    ours.write_text("client\n", encoding="utf-8")
    mine = _start_child(machine, ours)
    lane, why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    assert why == ""
    lane.write()
    # A lane the app session did not start: only the pid file names it.
    lane._proc = None
    lane.pid_path.write_text(f"{mine.pid}\n", encoding="utf-8")
    started = time.monotonic()
    lane.stop()
    waited = time.monotonic() - started
    # Ended, and inside the three seconds of grace: a child that only sleeps
    # has no reason to outlive the signal, so nothing was killed. The grace is
    # a ceiling, not a wait -- nothing here sleeps through it.
    assert waited < ovpnrun.STOP_GRACE_S
    assert mine.poll() is not None
    assert not lane.pid_path.exists()
    _reap(mine)


def test_a_leftover_of_ours_with_no_pid_file_is_ended(real_pids, machine):
    # The crash took the pid file with it, or never wrote one: the process is
    # still running and reading the lane's config, so the sweep finds it in
    # the process table and ends it. Its files go with it.
    machine.state.mkdir(parents=True, exist_ok=True)
    ours = machine.state / "lane-lane1.conf"
    ours.write_text("client\n", encoding="utf-8")
    (machine.state / "lane-lane1.auth").write_text("user\ns3cr3t\n",
                                                   encoding="utf-8")
    mine = _start_child(machine, ours)
    try:
        assert ovpnrun.stop_leftovers() == ["lane1"]
        assert mine.poll() is not None
        assert sorted(p.name for p in machine.state.iterdir()) == []
    finally:
        _reap(mine)


def test_a_leftover_whose_pid_is_another_program_survives_the_sweep(
        real_pids, machine):
    # The pid file of lane1 names a live child of another config: not an
    # openvpn of lane1, so it is left running -- and lane1's files go, because
    # the .auth holds a password and no process of ours keeps the lane.
    machine.state.mkdir(parents=True, exist_ok=True)
    _lane_files(machine, "lane1", "4242")
    theirs = _start_child(machine, machine.state / "lane-lane2.conf")
    try:
        assert ovpnrun.stop_leftovers() == ["lane1"]
        assert theirs.poll() is None  # another program: still running
        # Only lane1's files were in the directory: lane2's config was the
        # child's argument, never a lane file of its own.
        assert sorted(p.name for p in machine.state.iterdir()) == []
    finally:
        _reap(theirs)


def test_a_real_child_of_another_config_survives_our_stop(real_pids, machine):
    machine.state.mkdir(parents=True, exist_ok=True)
    ours = machine.state / "lane-lane1.conf"
    theirs = machine.state / "lane-lane2.conf"
    mine = _start_child(machine, ours)
    other = _start_child(machine, theirs)
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.pid_path.write_text(f"{mine.pid}\n", encoding="utf-8")
    lane.stop()
    assert mine.poll() is not None
    assert other.poll() is None  # the second child is still alive
    _reap(mine, other)


def test_a_real_child_that_ignores_sigterm_is_killed_after_the_grace(
        real_pids, machine):
    machine.state.mkdir(parents=True, exist_ok=True)
    ours = machine.state / "lane-lane1.conf"
    ready = machine.tmp / "ready"
    script = ("import pathlib, signal, time\n"
              "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
              f"pathlib.Path({str(ready)!r}).touch()\n"
              "time.sleep(60)\n")
    mine = _start_child(machine, ours, script)
    lane, _why, _notes = prepare(record(), ["10.77.0.0/16"], [])
    lane.write()
    lane.pid_path.write_text(f"{mine.pid}\n", encoding="utf-8")
    # The child has to ignore the signal before it is sent: a pid alone only
    # says that Python is starting.
    while mine.poll() is None and not ready.exists():
        time.sleep(0.01)
    started = time.monotonic()
    lane.stop()
    waited = time.monotonic() - started
    # The grace ran out first, then the kill: at least three seconds, never
    # minutes. The child was reaped by the sweep's own waitpid, so its return
    # code is not Popen's any more.
    assert ovpnrun.STOP_GRACE_S <= waited < ovpnrun.STOP_GRACE_S * 3
    assert mine.poll() is not None
    _reap(mine)


def test_a_pid_that_is_gone_counts_as_ended(real_pids, machine):
    # A leftover whose process died before the crash sweep ran.
    machine.state.mkdir(parents=True, exist_ok=True)
    gone = _start_child(machine, machine.state / "lane-lane1.conf")
    gone.kill()
    gone.wait(timeout=5)
    assert ovpnrun._stop_pid(gone.pid) is True


def test_a_stop_of_a_process_that_will_not_die_reports_it(monkeypatch):
    # A pid that never goes away: the sweep waits the grace, kills it and then
    # says "not ended" instead of claiming it is gone.
    sent: list[int] = []
    monkeypatch.setattr(ovpnrun.os, "kill",
                        lambda pid, sig: sent.append(sig) or None)
    # The process is there and the grace has run out, so the sweep waits,
    # kills and gives up. One clock reading per loop: the deadline, then the
    # comparison that ends it. Nothing sleeps.
    ticks = iter([0.0, 3.0, 3.0, 6.0, 6.0])
    monkeypatch.setattr(ovpnrun, "_pid_alive", lambda _pid, _config=None: True)
    monkeypatch.setattr(ovpnrun.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(ovpnrun.time, "sleep", lambda _s: None)
    assert ovpnrun._stop_pid(4242) is False
    assert sent == [signal.SIGTERM, signal.SIGKILL]


# --- Windows: no signals, so taskkill and the process table -------------------
_CONFIG = "C:/state/lane-lane1.conf"


def _taskkill(monkeypatch, alive: list[int], elapsed: list[float]) -> list[list[str]]:
    """taskkill that records what it was asked for, and a process table that
    names `alive`. The clock starts at 0 and every reading adds one second, so
    the three seconds of grace are three readings and no real waiting."""
    asked: list[list[str]] = []

    def run(args, **_k):
        asked.append(list(args))
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def clock():
        elapsed[0] += 1.0
        return elapsed[0]

    monkeypatch.setattr(ovpnrun.proc, "run", run)
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: list(alive))
    monkeypatch.setattr(ovpnrun.time, "monotonic", clock)
    monkeypatch.setattr(ovpnrun.time, "sleep", lambda _s: None)
    return asked


def test_a_stop_on_windows_ends_the_process_with_taskkill(monkeypatch):
    # Windows has no signals at all: os.kill would END the process it came to
    # ask about, so taskkill does the ending and the process table says
    # whether it is gone.
    _windows(monkeypatch)
    alive: list[int] = [4242]
    asked = _taskkill(monkeypatch, alive, [0.0])
    # The process is still there when the grace is over: not ended.
    assert ovpnrun._stop_pid(4242, _CONFIG) is False
    assert asked == [["taskkill", "/f", "/pid", "4242", "/t"]]
    # taskkill ended it and the table no longer names it: gone.
    alive.clear()
    assert ovpnrun._stop_pid(4242, _CONFIG) is True
    assert asked == [["taskkill", "/f", "/pid", "4242", "/t"]] * 2


def test_a_stop_on_windows_that_cannot_run_taskkill_is_not_gone(monkeypatch):
    _windows(monkeypatch)

    def boom(*_a, **_k):
        raise OSError("no taskkill")

    monkeypatch.setattr(ovpnrun.proc, "run", boom)
    assert ovpnrun._stop_pid(4242, _CONFIG) is False


def test_os_kill_is_never_called_on_windows(monkeypatch):
    # os.kill(pid, 0) on Windows is not a question, it is TerminateProcess:
    # asking "are you there?" would end the process being asked about.
    _windows(monkeypatch)

    def killer(*args):
        raise AssertionError(f"os.kill/waitpid {args} on Windows")

    monkeypatch.setattr(ovpnrun.os, "kill", killer)
    monkeypatch.setattr(ovpnrun.os, "waitpid", killer)
    # taskkill has run once it is asked, and the table stops naming the pid
    # right after: the first reading of the grace finds it gone.
    asked = _taskkill(monkeypatch, [4242], [0.0])
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    assert ovpnrun._stop_pid(4242, _CONFIG) is True
    # Nothing else was asked for: no os.kill, no second pass at the process.
    assert asked == [["taskkill", "/f", "/pid", "4242", "/t"]]
    assert ovpnrun._pid_alive(4242, _CONFIG) is False


def test_a_pid_the_process_table_still_names_is_alive(monkeypatch):
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [4242])
    assert ovpnrun._pid_alive(4242, _CONFIG) is True
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [])
    assert ovpnrun._pid_alive(4242, _CONFIG) is False


def test_a_pid_with_no_config_to_match_is_not_alive(monkeypatch):
    # Nothing says which config it ran, so the table cannot answer for it.
    _windows(monkeypatch)
    monkeypatch.setattr(ovpnrun, "_own_pids", lambda _config: [4242])
    assert ovpnrun._pid_alive(4242) is False
