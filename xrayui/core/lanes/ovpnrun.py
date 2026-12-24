"""An OpenVPN lane: its own process, its own device, watched and restarted.

WireGuard runs inside Xray (see xraywg.py). OpenVPN cannot: it is a client
that makes its own device, so Xray's `freedom` outbound pins its sockets to
that device instead (`streamSettings.sockopt.interface`), and the ranges are
routing rules like any other lane's. Nothing here is added to the kernel route
table -- the planner owns the routes, this module owns the process.

Measured with Xray 26.11.9 and OpenVPN 2.6.14 on Linux: the round trip works
with the main tunnel's /1 routes and the kill-switch blackholes in place;
killing openvpn fails the connection instead of leaking out another interface; starting it
again makes the lane work with no Xray restart, so Xray may start before the
device exists; and `net.ipv4.conf.all.rp_filter=1` drops every reply unless
the device's own `rp_filter` is set to 2.

Never starts anything at import time, and never raises out of `prepare`.
"""
from __future__ import annotations

import copy
import ipaddress
import os
import queue
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ... import paths
from .. import fsio, proc
from . import ovpn
from . import plan as plan_mod
from . import store as store_mod

IS_LINUX = sys.platform.startswith("linux")
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

# The directories the binary is looked for in, in order. Never PATH and never
# a user-writable place: we run as root, so whatever root executes must be
# root's (see userfs._tool for the same rule on the other tools).
_LINUX_DIRS = ("/usr/sbin", "/usr/local/sbin", "/sbin")
_MAC_DIRS = ("/opt/local/sbin", "/opt/homebrew/sbin", "/usr/local/sbin")
_WIN_RELATIVE = ("OpenVPN", "bin", "openvpn.exe")

# The reason when every binary found belongs to someone else: the file is
# root-executed, so a user-writable one would be root's program.
_HOMEBREW_REFUSAL = ("OpenVPN from Homebrew can be changed by any of your "
                     "programs, so sushTun does not run it as administrator. "
                     "Install OpenVPN with MacPorts and try again.")
# The same on Linux, where no second install is named: the message says whose
# the file is and what is asked of it.
_OTHER_OWNER_REFUSAL = ("{path} can be changed by other users, so sushTun "
                        "does not run it as administrator.")

# The macOS utun numbers are free from here up. tun2socks holds utun233 and
# Xray's own TUN asks for a low one, so 240 leaves a margin and no overlap.
_MAC_UTUN_FIRST = 240
_LINUX_DEVICE_PREFIX = "stl"
_DEVICE_MAX = 15

# Growing waits between starts, in seconds. The last one is kept for ever:
# only a refused credential or a missing binary stops the ladder.
RETRY_WAITS = (2, 5, 15, 30, 60)
# Seconds between SIGTERM and SIGKILL, the same grace xray.py gives its core.
STOP_GRACE_S = 3.0
# Lines of output kept for the user.
TAIL_LINES = 20

# The markers this module reads out of openvpn's output.
UP_MARKER = "Initialization Sequence Completed"
AUTH_MARKER = "AUTH_FAILED"
TLS_MARKER = "TLS Error"

# The states of one lane, for the UI.
IDLE = "idle"
CONNECTING = "connecting"
UP = "up"
RETRYING = "retrying"
FAILED = "failed"
NEEDS_RECONNECT = "needs-reconnect"

@dataclass
class _Machine:
    """What this module has to ask the system, in one place, so a test can
    fake the whole of it: nothing below reads a route, a sysctl or an
    interface that is not here."""

    def interfaces(self) -> list[str]:
        """Every interface name the machine has, in use or not. `ip -j -d addr
        show` on Linux (JSON on every distribution), `ifconfig` on macOS
        (the only thing it has), `netsh` on Windows."""
        if IS_LINUX:
            return _linux_interfaces()
        if IS_MAC:
            return _mac_interfaces()
        return _win_interfaces()

    def set_rp_filter(self, device: str) -> None:
        """rp_filter 2 (loose) on one device. `all.rp_filter=1` drops every
        reply coming back through a device that is not the best route for the
        source address -- which is exactly what a second tunnel looks like."""
        proc.run(["sysctl", "-w", f"net.ipv4.conf.{device}.rp_filter=2"],
                 timeout=10)


def _machine() -> _Machine:
    """The seam. The tests replace this with a fake; nothing else does."""
    return _MACHINE


_MACHINE = _Machine()


def _linux_interfaces() -> list[str]:
    import json

    try:
        rows = json.loads(proc.run(["ip", "-j", "-d", "addr", "show"],
                                   timeout=10).stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return []
    return [str(row["ifname"]) for row in rows if row.get("ifname")]


def _mac_interfaces() -> list[str]:
    try:
        text = proc.run(["ifconfig"], timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.split(":", 1)[0] for line in text.splitlines()
            if line and not line[0].isspace()]


def _win_interfaces() -> list[str]:
    try:
        text = proc.run(["netsh", "interface", "show", "interfaces"],
                        timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    out: list[str] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit():
            out.append(" ".join(parts[1:]))
    return out


def find_binary(exists: Callable[[str], bool] | None = None,
                allowed: Callable[[str], bool] | None = None) -> str | None:
    """The first openvpn binary found, or None when there is none.

    `exists` is the existence check and `allowed` the ownership check, so a
    test can fake the file system. Without `allowed` this is only the search:
    the first binary found, whoever owns it. With `allowed` it is the first we
    may run, and the ones before it were refused.
    """
    check = exists or os.path.exists
    may = allowed or (lambda _p: True)
    if IS_WIN:
        # 64-bit Windows first; a 32-bit install of OpenVPN on 64-bit Windows
        # keeps ProgramFiles(x86) and nothing else. os.path.join keeps the
        # separators Windows itself uses.
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(variable)
            if not base:
                continue
            candidate = os.path.join(base, *_WIN_RELATIVE)
            if check(candidate):
                return candidate
        return None
    for candidate in _candidates():
        if check(candidate) and may(candidate):
            return candidate
    return None


def _candidates() -> list[str]:
    """Every place the binary is looked for, in the order it is tried.

    Tunnelblick's copy is not one: /Applications can be changed by any admin
    user, so a program of theirs could swap the file root runs.
    """
    if IS_LINUX:
        return [f"{directory}/openvpn" for directory in _LINUX_DIRS]
    if IS_MAC:
        return [f"{directory}/openvpn" for directory in _MAC_DIRS]
    return []


def _owner_ok(st) -> bool:
    """root-owned and not group- or world-writable.

    The same test macos_helper applies to a bundle root executes: a binary a
    local user could write is a binary root would run as root.
    """
    return st.st_uid == 0 and not (st.st_mode & (stat.S_IWGRP | stat.S_IWOTH))


def _chain_safe(path: str) -> bool:
    """Every directory from `path` up to the root: root-owned and not group-
    or world-writable. `/` and the sticky directories are no exception, the
    same rule macos_helper._parents_are_safe applies.
    """
    parent = os.path.dirname(path)
    while True:
        try:
            st = os.lstat(parent or "/")
        except OSError:
            return False
        if not _owner_ok(st):
            return False
        if parent in ("", "/") or parent == os.path.dirname(parent):
            return True
        parent = os.path.dirname(parent)


def _path_allowed(path: str) -> bool:
    """The real file behind every link of `path` is root's, and so is every
    directory above it. A symlink is not refused for its own mode (which is
    0777 whatever it points at): what is checked is the file it resolves to.
    """
    real = os.path.realpath(path)
    try:
        if not _owner_ok(os.stat(real)):
            return False
    except OSError:
        return False
    return _chain_safe(real)


def find_runnable_binary(binary: str | None = None) -> str | None:
    """The binary to run, as its real path, or None when none may be run.

    On POSIX the real file and every directory above it must be root's and not
    group- or world-writable, and the resolved path is what comes back, so a
    symlink is run as its target. Windows has no ownership to check:
    %ProgramFiles% is the only place looked at.
    """
    if binary is not None:
        if IS_WIN:
            return binary
        return os.path.realpath(binary) if _path_allowed(binary) else None
    found = find_binary(allowed=_path_allowed)
    return os.path.realpath(found) if found is not None else None


def binary_refusal() -> str:
    """Why no binary may be run, in words the UI shows. Empty when there is no
    openvpn at all: then the message is the plain "install OpenVPN" one.

    The candidates are the search's own, in the search's own order: the first
    one that is there is the one the user installed, whoever owns it.
    """
    if IS_WIN:
        return ""
    for candidate in _candidates():
        try:
            if not os.path.exists(candidate):
                continue
        except OSError:
            continue
        if _path_allowed(candidate):
            return ""  # one we may run: nothing to refuse
        if IS_MAC:
            return _HOMEBREW_REFUSAL
        return _OTHER_OWNER_REFUSAL.format(path=candidate)
    return ""


def device_name(index: int, taken: Callable[[str], bool] | None = None) -> str:
    """The device of the lane number `index`: `stl0` on Linux, `utun240` and
    up on macOS, both at most 15 characters (the kernel's IFNAMSIZ is 16 with
    the terminator, and ovpn._DEV_NAME allows 15)."""
    used = taken or (lambda _n: False)
    if IS_MAC:
        number = _MAC_UTUN_FIRST
        while number < _MAC_UTUN_FIRST + 1000:
            name = f"utun{number}"
            if len(name) <= _DEVICE_MAX and not used(name):
                return name
            number += 1
        raise ValueError("no free utun device")
    number = index
    while True:
        name = f"{_LINUX_DEVICE_PREFIX}{number}"
        if len(name) <= _DEVICE_MAX and not used(name):
            return name
        number += 1


# The output of `openvpn --show-adapters`: a header line, then one line per
# adapter, the name in single quotes and the driver after it:
#   Adapter name                              GUID                                    Driver
#   'Local Area Connection'                   {B7C1...}                                tap-windows6
_ADAPTER_LINE = re.compile(r"^\s*'(?P<name>[^']+)'")


def windows_adapter(binary: str,
                    taken: set[str] | None = None) -> str | None:
    """An adapter `binary --show-adapters` lists that is not in use, or None.

    Only the quoted name of each line is kept: the GUID and the driver after
    it are not the name. The alias is also the interface name Xray binds to,
    so the device and the outbound cannot disagree. Measured: macOS openvpn
    2.7.8 does not know the flag at all (exit 2, "Unrecognized option"), and
    `--dev-node` is there -- which is why this is Windows-only.
    """
    used = taken or set()
    try:
        result = proc.run([binary, "--show-adapters"], timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        found = _ADAPTER_LINE.match(line)
        if found is None:
            continue
        name = found.group("name").strip()
        if name and name not in used:
            return name
    return None


@dataclass
class Status:
    """What the UI shows for one lane: a state, and the number or the reason
    that goes with it. Qt-free by design."""

    uid: str = ""
    state: str = IDLE
    seconds: int | None = None
    reason: str = ""


@dataclass
class OvpnLane:
    """One OpenVPN lane: its record, its files and its process."""

    uid: str = ""
    name: str = ""
    tag: str = ""
    # The device Xray binds the lane's outbound to: the same name openvpn runs
    # on, `dev` here and `dev-node` on Windows.
    device: str = ""
    # Windows only: the adapter alias the lane runs on. It goes in the config
    # as `dev-node "<alias>"`, and it is the name Xray binds to, so the
    # tunnel and the outbound are the same adapter. Empty everywhere else.
    device_node: str = ""
    routes: list[str] = field(default_factory=list)
    # Every address the profile's servers resolved to, in the profile's own
    # order. `server_ip` is the first of them, which is the one dialled.
    server_ips: list[str] = field(default_factory=list)
    server_ip: str = ""
    # Every address the profile's remotes resolved to, one per remote and in
    # the file's own order, "" for a remote that did not resolve. `server_ips`
    # is the same list without its empty ones and without repeats.
    remote_ips: list[str] = field(default_factory=list)
    profile: ovpn.OvpnProfile | None = None
    record: store_mod.LaneRecord | None = None
    username: str = ""
    password: str = field(default="", repr=False)
    config_path: Path | None = None
    auth_path: Path | None = None
    pid_path: Path | None = None
    # The config text, built once and written once. A property rather than a
    # method so nothing can write a second, different config by accident.
    _config: str = ""
    # Set when nothing was started: no binary, no free device.
    why: str = ""
    # Set when the server pushed ranges this lane never asked for, so the
    # ranges are stored and the next connect uses them.
    needs_reconnect: bool = False
    learned: list[str] = field(default_factory=list)
    pushed: ovpn.Pushed = field(default_factory=ovpn.Pushed)
    tail: list[str] = field(default_factory=list)
    reason: str = ""
    state: str = IDLE
    wait_seconds: int | None = None
    attempts: int = 0

    def __repr__(self) -> str:
        # The password stays out: this object ends up in a log line.
        return (f"OvpnLane(uid={self.uid!r}, name={self.name!r}, "
                f"tag={self.tag!r}, device={self.device!r}, "
                f"routes={self.routes!r}, server_ip={self.server_ip!r}, "
                f"server_ips={self.server_ips!r}, remote_ips={self.remote_ips!r}, "
                f"state={self.state!r})")

    def __post_init__(self) -> None:
        # Nothing is started until start(): a lane that was only prepared has
        # no process and says so.
        self._proc: subprocess.Popen | None = None
        self._device_set = False  # this run's device is there and set up
        # Every line this run wrote, and only those: a new start() puts a new
        # queue and a new reader here, so a restart never mixes two runs.
        self._lines: queue.SimpleQueue = queue.SimpleQueue()
        self._push_lines: list[str] = []
        self._reader: threading.Thread | None = None
        # Built in prepare(), never later: write() must not rebuild it, or a
        # lane could run a config the planner never saw.
        self._config = ""

    # -- the files ----------------------------------------------------------
    @property
    def config(self) -> str:
        """The config we run: our builder over the stored profile, the server
        address in place of the host name, and the planner's routes. Built by
        prepare(), so a test can read it without writing anything."""
        return self._config

    def _choose_paths(self) -> None:
        """Where this lane's files go. The config names the credentials file,
        so this has to run before the config is built."""
        directory = paths.state_dir()
        self.config_path = directory / f"lane-{self.uid}.conf"
        self.pid_path = directory / f"lane-{self.uid}.pid"
        if self.profile is not None and self.profile.needs_auth:
            self.auth_path = directory / f"lane-{self.uid}.auth"

    def write(self) -> None:
        """The config and the credentials, 0600 in the state directory. Never
        in the user's folder: the credentials are a secret and the folder is
        not."""
        if self.config_path is None:
            self._choose_paths()
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fsio.write_private(self.config_path, self._config)
        if self.auth_path is not None:
            fsio.write_private(self.auth_path,
                               f"{self.username}\n{self.password}\n")

    def _forget_credentials(self) -> None:
        """Gone when the process ends: openvpn reads the file again at every
        renegotiation, so it stays while the process runs."""
        if self.auth_path is not None:
            try:
                self.auth_path.unlink(missing_ok=True)
            except OSError:
                pass

    # -- the process --------------------------------------------------------
    def start(self) -> None:
        """Start openvpn. With no runnable binary the lane is failed for this
        run and nothing is started: there is nothing to retry against."""
        # Every start, not only the first: the process that ended took the
        # credentials file with it, and openvpn reads it again at every start.
        self.write()
        binary = find_runnable_binary()
        if binary is None:
            self._proc = None
            self.state = FAILED
            self.wait_seconds = None
            self.reason = "the OpenVPN binary is not there to run"
            return
        argv = [binary, "--config", str(self.config_path)]
        self._proc = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(paths.base_dir()),
            env=proc.child_env(),
            creationflags=proc.CREATE_NO_WINDOW,
            startupinfo=proc._startupinfo(),
            text=True,
        )
        self._lines = queue.SimpleQueue()
        self._push_lines = []
        self._device_set = False
        self.state = CONNECTING
        self.attempts += 1
        self._watch_output()
        if self.pid_path is not None:
            try:
                fsio.write_private(self.pid_path, f"{self._proc.pid}\n")
            except OSError:
                pass

    def _watch_output(self) -> None:
        """One daemon thread per run: every line this process writes goes into
        this lane's queue, and pump() reads the queue without ever waiting on
        the pipe. The thread holds the process and the queue it was given, so
        a restart cannot mix the two runs together."""
        proc_obj = self._proc
        lines = self._lines
        if proc_obj is None:
            return
        stdout = getattr(proc_obj, "stdout", None)
        if stdout is None:
            return

        def read_all() -> None:
            try:
                for line in stdout:
                    lines.put(line)
            except (OSError, ValueError):
                pass  # the pipe went away with the process: nothing to read

        self._reader = threading.Thread(
            target=read_all, name=f"lane-{self.uid}-output", daemon=True)
        self._reader.start()

    def _reader_alive(self) -> bool:
        """Is this run's reader still on the pipe? A test waits on it."""
        return self._reader is not None and self._reader.is_alive()

    def pump(self) -> list[str]:
        """Take whatever openvpn said since the last call, keep the tail, and
        act on the markers. Returns the lines this call produced, credentials
        scrubbed. Never waits on the process."""
        if self._proc is None:
            return []
        scrubbed: list[str] = []
        auth = tls = up = False
        while True:
            try:
                line = self._lines.get_nowait()
            except queue.Empty:
                break
            # Each line is handled once and in order: a marker of an earlier
            # pass is already acted on, and the output is never kept whole.
            if "PUSH_REPLY" in line:
                self._push_lines.append(line)
            text = line.rstrip("\n")
            auth = auth or AUTH_MARKER in text
            tls = tls or TLS_MARKER in text
            up = up or UP_MARKER in text
            if not text.strip():
                continue
            scrubbed.append(_scrub(text, self.password))
        self.tail = (self.tail + scrubbed)[-TAIL_LINES:]
        if up:
            # openvpn also restarts inside one process, and then it may have
            # made the device again.
            self._device_set = False
        if auth:
            self.state = FAILED
            # A refused credential is not a flake: no wait is scheduled, or
            # the lane would come back to fail the same way for ever.
            self.wait_seconds = None
            self.reason = "the server refused the username or the password"
        elif tls and not up:
            # A lost packet is common and openvpn retries by itself, so this
            # is not a failure: connecting, with the reason.
            self.state = CONNECTING
            self.wait_seconds = None
            self.reason = "the TLS handshake with the server failed"
        elif up and self.state != UP:
            self.state = UP
            self.wait_seconds = None
            self.reason = ""
            self.pushed = ovpn.parse_pushed_routes("\n".join(self._push_lines))
            if self.needs_reconnect:
                # Nothing the user set and nothing learned: what the server
                # pushes is stored, and the next connect uses it.
                self.learned = list(self.pushed.routes)
        # Every pass until the device is there, not only the one that saw the
        # marker: it can appear a second after openvpn says it is up.
        if self.state == UP and IS_LINUX and not self._device_set and self._device_up():
            _machine().set_rp_filter(self.device)
            self._device_set = True
        return scrubbed

    def _device_up(self) -> bool:
        """Has the device appeared yet? Xray may start before it does, so a
        false here is not a failure -- it is "not yet"."""
        return self.device in _machine().interfaces()

    def reap(self) -> None:
        """The process ended. Retry with a growing wait that never gives up."""
        if self._proc is None or self._proc.poll() is None:
            return
        self._forget_credentials()
        if self.state == FAILED:
            # AUTH_FAILED is the only failure of a run: nothing else here
            # decides for good, so no wait is scheduled and none is kept.
            self.wait_seconds = None
            return
        if self.state == UP:
            # A run that came up and then died: the ladder starts at the top.
            self.attempts = 1
        index = self.attempts - 1
        if index < len(RETRY_WAITS):
            self.wait_seconds = RETRY_WAITS[index]
        else:
            # The last wait, for ever: a dead server must not end the lane.
            self.wait_seconds = RETRY_WAITS[-1]
        self.state = RETRYING

    def restart(self) -> None:
        """Start again after a retry wait. Never loops by itself: the caller
        decides when the wait is over."""
        self._stop_process()
        self.start()

    def stop(self) -> None:
        """Terminate, wait 3 s, kill. Never kills an openvpn we did not start."""
        # A lane this process only adopted keeps its state: nothing was
        # started, so there is nothing to say it ended.
        started = self._proc is not None
        self._stop_process()
        if started:
            self.state = IDLE
        self.wait_seconds = None

    def _stop_process(self) -> None:
        if self._proc is None:
            # A process a crashed app session left behind: the pid file is
            # the only thing that still names it. A pid that is not ours is
            # left alone, so its files are left alone with it.
            pid = self._adopted_pid()
            if pid is not None and _stop_pid(pid, self.config_path):
                self._forget_pid()
                self._forget_credentials()
            return
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=STOP_GRACE_S)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                try:
                    self._proc.wait(timeout=STOP_GRACE_S)
                except subprocess.TimeoutExpired:
                    pass  # unreapable; never stall a disconnect for it
        self._proc = None
        self._forget_credentials()
        self._forget_pid()

    def _forget_pid(self) -> None:
        if self.pid_path is not None:
            try:
                self.pid_path.unlink(missing_ok=True)
            except OSError:
                pass

    # -- recovery after a crash of the app ----------------------------------
    def _adopted_pid(self) -> int | None:
        """The pid in the pid file when it names a live openvpn of ours, else
        None. A pid left behind by a crashed run may belong to another program
        by now, and killing it would take that program down.
        """
        if self.pid_path is None or not self.pid_path.exists():
            return None
        try:
            pid = int(self.pid_path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None
        if self.config_path is None:
            return None
        return pid if pid in _own_pids(self.config_path) else None

    def adopt(self) -> bool:
        """True when this lane has a process: one we started, or a live
        openvpn of ours the pid file still names."""
        if self._proc is not None and self._proc.poll() is None:
            return True
        return self._adopted_pid() is not None

    def alive(self) -> bool:
        if self._proc is not None:
            return self._proc.poll() is None
        return self.adopt()


def _scrub(line: str, password: str) -> str:
    """A credential never reaches the log or the tail."""
    if password and password in line:
        return line.replace(password, "***")
    return line


def _own_pattern(config_path) -> str:
    """pgrep -f pattern for the openvpn processes reading `config_path`, and
    for no other.

    The bare name `openvpn` matches the user's own client and an openvpn
    server on the same machine, and stopping a lane would then take them down
    too. The same regex xray._own_pattern builds: the path we hand openvpn
    with --config, escaped for the regex engine, at the end of the command
    line. pgrep matches the pattern against the whole command line, so a
    config that is only a prefix of ours does not match.
    """
    cfg = re.escape(str(config_path))
    return f"--config {cfg}$"


def _own_pids(config_path) -> list[int]:
    """The pids of the openvpn processes running `config_path`, and no others.

    The same question xray._own_pids answers: pgrep on POSIX, the process
    table on Windows, because only those report how a process was started.
    """
    if IS_WIN:
        return _win_pids(config_path)
    try:
        result = proc.run(["pgrep", "-f", "--", _own_pattern(config_path)],
                          timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return [int(line) for line in result.stdout.split() if line.isdigit()]


def _win_pids(config_path) -> list[int]:
    # The path crosses the console encoding boundary inside an environment
    # variable; only ASCII pids come back across the other side. The two halves
    # are xray._own_pids' own, word for word: one drifted pattern would let the
    # two cores be found by different rules.
    script = ('$pattern = \' --config "?\' + [regex]::Escape($env:SUSHTUN_CONFIG)'
              + ' + \'"?\\s*$\'; '
              'Get-CimInstance Win32_Process -Filter "Name=\'openvpn.exe\'" | '
              'Where-Object { $_.CommandLine -match $pattern } | '
              'ForEach-Object { $_.ProcessId }')
    return [int(line) for line in proc.ps_lines(
        script, env={"SUSHTUN_CONFIG": str(config_path)}, timeout=10)
        if line.isascii() and line.isdigit()]


def _stop_pid(pid: int, config_path=None) -> bool:
    """End a process this app session did not start. True when it is gone.

    On POSIX: SIGTERM, `STOP_GRACE_S` seconds, then SIGKILL -- the same ladder
    a child of ours gets. A pid that is already gone counts as ended; a pid we
    may not signal (another user's) does not.

    On Windows there are no signals at all, so `taskkill /f /pid <pid> /t`
    ends it and the whole tree with it, the way xray's orphan sweep does.
    """
    if IS_WIN:
        try:
            proc.run(["taskkill", "/f", "/pid", str(pid), "/t"], timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return _wait_gone(pid, config_path)
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    if _wait_gone(pid, config_path):
        return True
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return _wait_gone(pid, config_path)


def _wait_gone(pid: int, config_path=None) -> bool:
    """Wait up to `STOP_GRACE_S` for `pid` to end. Never longer.

    `config_path` is asked of `_own_pids` on Windows, where the process table
    is the only thing that can say a pid is gone.
    """
    deadline = time.monotonic() + STOP_GRACE_S
    while time.monotonic() < deadline:
        if not _pid_alive(pid, config_path):
            return True
        time.sleep(0.05)
    return False


def _pid_alive(pid: int, config_path=None) -> bool:
    """Is `pid` still running?

    A pid of another user we may not signal counts as alive; one that is gone
    raises ProcessLookupError. A child of this process is reaped first, with
    WNOHANG: a dead child it has not reaped yet would otherwise still answer
    the signal, and the sweep would kill a process that was already gone.

    On Windows `os.kill(pid, 0)` does not ask a question, it ENDS the process
    (Python's own os.kill calls TerminateProcess for a signal that is not
    SIGTERM), so the process table answers instead: a pid the table still
    names is alive.
    """
    if IS_WIN:
        return config_path is not None and pid in _own_pids(config_path)
    try:
        os.waitpid(pid, os.WNOHANG)
    except (ChildProcessError, OSError):
        pass  # not our child: the signal below is the only answer
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def stop_leftovers() -> list[str]:
    """End the openvpn processes a crashed app session left, and remove their
    files. Returns the uids of the lanes it swept.

    Every `lane-*.conf` in the state directory is one such lane: its process
    is still running, its pid file is all that names it, and the next start
    would find the device already taken. Called after a crash, before any
    lane is built.
    """
    directory = paths.state_dir()
    try:
        configs = sorted(directory.glob("lane-*.conf"))
    except OSError:
        return []
    uids: list[str] = []
    for config in configs:
        uid = config.name[len("lane-"):-len(".conf")]
        if not uid:
            continue
        uids.append(uid)
        _stop_leftover_lane(directory, uid)
    return uids


def _stop_leftover_lane(directory: Path, uid: str) -> None:
    """One leftover lane: the openvpn of ours ends, then its three files go.

    The process table decides what is ours, never a pid file: after a crash
    that number may name any program, and we run as root. The table also finds
    a leftover whose pid file is missing. One of ours that will not end keeps
    its files; without one they go, because the .auth holds a password.
    """
    config = directory / f"lane-{uid}.conf"
    pid_path = directory / f"lane-{uid}.pid"
    auth_path = directory / f"lane-{uid}.auth"
    own = _own_pids(config)
    # Every one is asked to end, even after one that would not.
    if not all([_stop_pid(pid, config) for pid in own]):
        return
    for path in (config, pid_path, auth_path):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


# --- preparing a lane -------------------------------------------------------
def prepare(record: store_mod.LaneRecord, routes: list[str],
            server_ips: list[str],
            problems: list[plan_mod.Problem] | None = None,
            device: str = "") -> tuple[OvpnLane | None, str, list[str]]:
    """One record as one lane, or None with the reason it was dropped.

    `routes` are the prefixes the planner gave this record and `problems` its
    own share of what the planner said: the one call for every lane lives in
    assemble.py, so nothing here plans anything. `server_ips` are the
    addresses that stay on the physical uplink. The device is chosen when it
    is not given, so two lanes never share one.

    The third element is the lane's notes: the parts of the plan this lane ran
    with fewer ranges than it asked for. They go on the record for the UI.

    Never raises: a record with no binary, no profile or no free device drops
    its own lane and says why in plain words.
    """
    if not record.enabled:
        return None, "", []
    if record.kind != "openvpn":
        return None, f"{record.name}: only an OpenVPN lane runs as a process", []
    if record.mode != "split":
        return None, (f"{record.name}: use it as the main server instead -- a "
                      "full lane would take the whole default route"), []
    text = (str(record.profile.get("conf", ""))
            if isinstance(record.profile, dict) else "")
    if not text:
        return None, f"{record.name}: it has no stored profile", []
    profile = ovpn.parse(text, name=record.name)
    if not profile.remotes:
        return None, f"{record.name}: it names no server", []

    binary = find_runnable_binary()
    if binary is None:
        # Either there is no openvpn at all, or the one that is there belongs
        # to someone else and the reason names it.
        refusal = binary_refusal()
        return None, (f"{record.name}: {refusal}" if refusal else
                      f"{record.name}: OpenVPN is not installed "
                      "(looked for it in the system sbin directories); "
                      "install OpenVPN to use this lane"), []

    # Every remote resolved on its own: one address written over all of them
    # would dial the first server at the second's port.
    addresses = _resolve_remotes(record, profile)
    # The addresses to dial, without repeats and in the file's own order.
    live = list(dict.fromkeys(address for address in addresses if address))
    if not live:
        return None, f"{record.name}: none of its servers resolved", []
    server_ip = live[0]

    # With no range planned there is nothing to run it over yet: it comes up,
    # stores what the server pushed and asks for a reconnect, rather than
    # routing nothing.
    ranges = list(routes)
    asked = list(record.wants) or list(record.learned)
    notes: list[str] = []
    lane = OvpnLane(uid=record.uid, name=record.name,
                    tag=f"lane-{record.uid}", server_ip=server_ip,
                    server_ips=live, remote_ips=list(addresses),
                    profile=profile, record=record,
                    username=record.username, password=record.password,
                    needs_reconnect=not ranges)
    if not ranges:
        lane.why = "the ranges the server pushes will be used on the next connect"
    elif len(ranges) < len(asked):
        # Partly refused: the lane runs with what is left, and the note says
        # what the plan said about the rest.
        notes.extend(p.text for p in (problems or []) if p.text)
    lane.routes = ranges
    lane.device = device or _pick_device(lane, binary)
    if not lane.device:
        return None, (f"{record.name}: OpenVPN has no free network adapter. "
                      "Add one with OpenVPN's own installer."), notes
    lane.device_node = lane.device if IS_WIN else ""
    lane.learned = list(record.learned)
    lane._choose_paths()
    lane._config = _config_of(lane)
    remember(lane)
    return lane, "", notes


def _config_of(lane: OvpnLane) -> str:
    """The config text: our builder over a COPY of the profile, each remote's
    own address in place of its host name, and the planner's routes as its
    only routes.

    The copy is what keeps the stored profile intact: the lane may run again
    from the same record, and a second run would then write one address over
    the host names the first one replaced.
    """
    profile = lane.profile
    if profile is None:
        raise ValueError("this lane has no profile")
    worked = copy.deepcopy(profile)
    # Each remote takes the address that resolved for it, in the file's own
    # order, and keeps its own port and protocol. A remote with no address is
    # gone: the config must dial addresses only.
    kept = []
    for remote, address in zip(worked.remotes, lane.remote_ips, strict=True):
        if not address:
            continue  # a remote that did not resolve is not dialled at all
        remote.host = address
        kept.append(remote)
    worked.remotes = kept
    return ovpn.build_config(
        worked, dev=lane.device, dev_node=lane.device_node,
        auth_file=str(lane.auth_path) if lane.auth_path else "")


def _resolve_remotes(record: store_mod.LaneRecord,
                     profile: ovpn.OvpnProfile) -> list[str]:
    """One address per remote, in the file's own order, "" for a remote whose
    host will not resolve.

    The record's own address stands for the whole profile when it has one: it
    is what the user saved for this lane. Otherwise each host is resolved on
    its own and a dead one comes back empty, so a second server that is gone
    does not take a working first one with it, and the survivors keep their
    own places in the list.
    """
    if record.server_ip:
        return [record.server_ip] * len(profile.remotes)
    addresses: list[str] = []
    for remote in profile.remotes:
        host = remote.host
        if not host:
            addresses.append("")
            continue
        try:
            ipaddress.ip_address(host)
        except ValueError:
            try:
                host = xraywg_resolve(host)
            except OSError:
                addresses.append("")
                continue
        addresses.append(host)
    return addresses


def xraywg_resolve(host: str) -> str:
    """The resolver xraywg uses for an endpoint, so both lanes answer a name
    the same way."""
    from . import xraywg

    return xraywg._default_resolve(host)


def _pick_device(lane: OvpnLane, binary: str = "") -> str:
    """A device name this machine does not use yet, and never the one the lane
    already has.

    On Windows it is not a name we make up: `dev tun` names the family and
    `dev-node` names the adapter, so the adapter openvpn listed is what comes
    back. Every adapter in use, or none to be had, gives "".
    """
    taken = set(_machine().interfaces())
    if IS_WIN:
        # The lane has no device yet, so its own name is not "in use" here.
        lane.device = ""
        return windows_adapter(binary, taken) or ""
    index = 0
    while True:
        name = device_name(index, taken=lambda n: n in taken or n == lane.device)
        if name not in taken:
            return name
        index += 1


# --- the registry and status ------------------------------------------------
_lanes: dict[str, OvpnLane] = {}


def remember(lane: OvpnLane) -> None:
    """Put a prepared lane where `status(uid)` can find it."""
    _lanes[lane.uid] = lane


def forget(uid: str) -> None:
    _lanes.pop(uid, None)


def statuses() -> tuple[tuple[str, str, str], ...]:
    """(uid, state, reason) of every lane, to see that something changed."""
    found = [status(uid) for uid in list(_lanes)]
    return tuple((item.uid, item.state, item.reason) for item in found)


def status(uid: str, *, connected: bool | None = None) -> Status:
    """What the UI shows for one lane.

    `connected` is for a WireGuard lane, which has no process: it is up while
    the connection that carries it is up, and idle otherwise. An OpenVPN lane
    reports its own state; `needs-reconnect` is what a first run with pushed
    ranges says, in place of `up`.
    """
    lane = _lanes.get(uid)
    if lane is None:
        if connected:
            return Status(uid=uid, state=UP)
        return Status(uid=uid, state=IDLE)
    if lane.needs_reconnect and lane.state == UP:
        return Status(uid=uid, state=NEEDS_RECONNECT, reason=lane.why)
    return Status(uid=uid, state=lane.state, seconds=lane.wait_seconds,
                  reason=lane.reason)
