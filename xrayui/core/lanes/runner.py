"""The thread that keeps the OpenVPN lanes running.

Each lane is a process of its own (see ovpnrun): it makes its own device, so
nothing here can run it inside Xray. This module owns the clock beside them --
one daemon thread, one turn every half second -- so a server that is slow,
down or restarting never touches the main connection: the lanes are started
after "Connected." and stopped on their own thread.

`LaneRunner` is handed four things it cannot do itself: `add_route` and
`remove_route` for the host route of each lane's server address, `log` for one
line per state change, and `save_learned` when a lane learned what the server
pushes. Everything else -- the files, the process, the retry ladder -- is the
lane's own.

Qt-free, like the rest of core/: no widget is touched here.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from . import ovpnrun

Log = Callable[[str], None]
AddRoute = Callable[[str], None]
RemoveRoute = Callable[[str], None]
SaveLearned = Callable[[str, list[str]], None]
# What drops a lane from the registry when this runner stops it, so
# `ovpnrun.status(uid)` answers for a lane that is gone.
Forget = Callable[[str], None]

# How long one turn waits when a lane has nothing to say: short enough that a
# lane comes up as soon as it says it is up, long enough that an idle runner
# costs nothing.
POLL_SECONDS = 0.5
# The whole of a stop, for every lane together.
STOP_SECONDS = 4.0
# How many times one lane's own exception is said before it is quiet: a lane
# broken for ever must not fill the log with the same sentence.
SAID_TIMES = 3
# The states a lane is logged in: one line per change, never one per turn.
_REPORTED = (ovpnrun.UP, ovpnrun.NEEDS_RECONNECT, ovpnrun.FAILED,
             ovpnrun.RETRYING)


@dataclass
class _Entry:
    """One lane under this runner, and the routes it added."""

    lane: ovpnrun.OvpnLane
    # Every server address a route was added for: the ones already pinned by
    # the main server or an exit are the runner's to leave alone.
    pinned: list[str]

    @property
    def name(self) -> str:
        return self.lane.name or self.lane.uid


class LaneRunner:
    """Starts, watches and stops the OpenVPN lanes.

    `lanes` are the lanes of one connect, `add_route`/`remove_route` the host
    route of one server address (the functions the main server's route is
    pinned with), `log` one line per state change and `save_learned(uid,
    ranges)` once when a lane learned new ranges. `already_pinned` are the
    addresses another pin already owns: a route for those is not added and not
    removed, because it is not ours. `forget(uid)` drops a stopped lane from the
    registry, so `ovpnrun.status(uid)` says the lane is gone instead of
    answering for a process that is not there.
    """

    def __init__(self, lanes: Iterable[ovpnrun.OvpnLane],
                 add_route: AddRoute,
                 remove_route: RemoveRoute,
                 log: Log,
                 save_learned: SaveLearned | None = None,
                 already_pinned: Iterable[str] = (),
                 forget: Forget | None = None) -> None:
        self._add_route = add_route
        self._remove_route = remove_route
        self._log = log
        self._save_learned = save_learned
        self._already_pinned = set(already_pinned)
        self._forget = forget
        self._entries: list[_Entry] = [_Entry(lane=lane, pinned=[])
                                       for lane in lanes]
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        # The state each lane was last reported in, so one line goes out per
        # change and never per turn.
        self._reported: dict[str, str] = {}
        # What a lane learned and the file has not been written for yet.
        self._pending: dict[str, list[str]] = {}
        # uid -> the ranges stored for it, so the same push is not stored
        # twice on every turn.
        self._learned: dict[str, tuple[str, ...]] = {}
        # uid -> the moment its current retry wait ends.
        self._deadlines: dict[str, float] = {}
        # uid -> how many times its own exception has been said, so a lane
        # that is broken for ever says it a few times and then is quiet.
        self._broken: dict[str, int] = {}
        self._running = False

    # -- the thread ----------------------------------------------------------
    def start(self) -> None:
        """Prepare every lane and start the watching thread. Returns at once:
        a slow or dead OpenVPN server must not delay the connect. A lane that
        will not be written or started is a line in the log and the ladder's
        problem, and the others start all the same."""
        with self._lock:
            if self._running:
                return
            self._stop.clear()
            self._running = True
            for entry in self._entries:
                self._pin(entry)
                self._write(entry)
            self._thread = threading.Thread(target=self._run,
                                            name="lanes", daemon=True)
            self._thread.start()
            for entry in self._entries:
                self._start_lane(entry)

    def _write(self, entry: _Entry) -> None:
        """One lane's files, on its own: a disk that is full for one lane is
        not full for the others."""
        try:
            entry.lane.write()
        except Exception as exc:
            self._log(f"WARNING: {entry.name}: {exc}")

    def stop(self) -> None:
        """End every process, join the thread and remove only the routes this
        runner added. Safe twice, and safe before `start()`."""
        with self._lock:
            self._stop.set()
            self._wake.set()
            thread = self._thread
            self._thread = None
            started = self._running
            self._running = False
        if thread is not None and thread.is_alive():
            thread.join(timeout=STOP_SECONDS)
        if started:
            # Every lane at once, so one that ignores SIGTERM does not hold up
            # the ones that answer it. The whole of it stays under four seconds.
            self._end_processes()
        self._drop_routes()
        self._flush_learned()
        for entry in self._entries:
            # The lane is not running any more, so `status(uid)` must stop
            # answering for it.
            if self._forget is not None:
                try:
                    self._forget(entry.lane.uid)
                except Exception:
                    pass  # a registry that will not forget is not a failure

    def replug(self) -> None:
        """The uplink changed: every route goes and comes back, and the lanes
        start again on the new gateway."""
        with self._lock:
            if not self._running:
                return
            self._drop_routes()
            for entry in self._entries:
                self._pin(entry)
                self._write(entry)
            # Every process at once, as in stop(): one that ignores SIGTERM
            # must not hold up the ones that answer it.
            self._end_processes()
            self._deadlines.clear()
            for entry in self._entries:
                self._start_lane(entry)
            self._wake.set()

    # -- one lane ------------------------------------------------------------
    def _pin(self, entry: _Entry) -> None:
        """The host route of every server address that is not already pinned.
        An address the main server or an exit owns is left alone, so its route
        is never added and never removed here."""
        for address in entry.lane.server_ips:
            if address in self._already_pinned or address in entry.pinned:
                continue
            try:
                self._add_route(address)
            except Exception as exc:  # one dead server must not stop the others
                self._log(f"WARNING: {entry.name}: {exc}")
                continue
            entry.pinned.append(address)

    def _drop_routes(self) -> None:
        for entry in self._entries:
            for address in entry.pinned:
                try:
                    self._remove_route(address)
                except Exception as exc:
                    self._log(f"WARNING: {entry.name}: {exc}")
            entry.pinned = []

    def _start_lane(self, entry: _Entry) -> None:
        """Start one lane, under the lock, unless a stop has begun: a lane
        started after that would outlive it. A lane that will not start is a
        line in the log and the ladder's problem, never the runner's."""
        with self._lock:
            if not self._running:
                return
            try:
                entry.lane.start()
            except Exception as exc:
                self._log(f"WARNING: {entry.name}: {exc}")
                entry.lane.state = ovpnrun.RETRYING
                entry.lane.wait_seconds = ovpnrun.RETRY_WAITS[0]

    def _end_processes(self) -> None:
        """Every process at once, so a lane that ignores SIGTERM costs the
        others nothing: `stop()` on a lane is SIGTERM, grace, then SIGKILL."""
        if not self._entries:
            return
        with ThreadPoolExecutor(max_workers=len(self._entries)) as pool:
            list(pool.map(lambda entry: entry.lane.stop(), self._entries))

    # -- the loop ------------------------------------------------------------
    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                self._turn()
                self._wake.wait(POLL_SECONDS)
                self._wake.clear()
        finally:
            self._flush_learned()

    def _turn(self) -> None:
        """One turn: read what every lane said, restart the ones whose wait is
        over, and log the state changes. An exception of one lane is a line in
        the log and never the end of the thread."""
        for entry in self._entries:
            try:
                # One lane's turn under the lock, so a `replug()` that stops
                # the same lane cannot run between its pump and its reap.
                # `replug()` waits for this turn and it never waits for
                # anything else, so this cannot block.
                with self._lock:
                    self._turn_lane(entry)
            except Exception as exc:
                # A few times, then quiet: the same sentence every turn is
                # not a log.
                self._broken[entry.lane.uid] = (
                    self._broken.get(entry.lane.uid, 0) + 1)
                if self._broken[entry.lane.uid] <= SAID_TIMES:
                    self._log(f"WARNING: {entry.name}: {exc}")
        self._flush_learned()

    def _turn_lane(self, entry: _Entry) -> None:
        lane = entry.lane
        lane.pump()
        if (lane.needs_reconnect and lane.state == ovpnrun.UP and lane.learned
                and self._learned.get(lane.uid) != tuple(lane.learned)):
            # What the server pushed is stored once per set of ranges: the
            # next connect plans with it, and this one routes nothing.
            self._learned[lane.uid] = tuple(lane.learned)
            self._pending[lane.uid] = list(lane.learned)
        lane.reap()
        self._report(entry)
        if lane.state != ovpnrun.RETRYING or lane.wait_seconds is None:
            # Not on the ladder: whatever wait was scheduled is over or gone
            # with the state, and a new one starts from its own first turn.
            self._deadlines.pop(lane.uid, None)
            return
        # The ladder decides when the lane comes back: 2, 5, 15, 30, then 60 s
        # for ever. The wait is measured from the turn that found it, and it
        # does not move again.
        deadline = self._deadlines.get(lane.uid)
        if deadline is None:
            deadline = time.monotonic() + lane.wait_seconds
            self._deadlines[lane.uid] = deadline
        if time.monotonic() < deadline:
            return
        self._deadlines.pop(lane.uid, None)
        # The lock is already held by _turn: restart() under it, so a replug
        # cannot start the same lane twice.
        if not self._running:
            return  # a stop has begun: nothing starts after it
        lane.restart()
        self._report(entry)

    def _report(self, entry: _Entry) -> None:
        """One line per state change, and never the output tail: the tail is
        the UI's, this is the log of what happened."""
        lane = entry.lane
        # A lane that only asked for a reconnect is up with a note: one line,
        # in its own words, and nothing said again for the same state.
        state = ovpnrun.NEEDS_RECONNECT if (lane.needs_reconnect
                                            and lane.state == ovpnrun.UP) \
            else lane.state
        if state not in _REPORTED:
            return
        if self._reported.get(lane.uid) == state:
            return
        self._reported[lane.uid] = state
        if state == ovpnrun.UP:
            self._log(f"{entry.name}: connected")
        elif state == ovpnrun.NEEDS_RECONNECT:
            self._log(f"{entry.name}: {lane.why}")
        else:
            self._log(f"WARNING: {entry.name}: {lane.reason or state}")

    def _flush_learned(self) -> None:
        """Write what the lanes learned, once each, and only once."""
        pending = self._pending
        self._pending = {}
        for uid, ranges in pending.items():
            try:
                if self._save_learned is not None:
                    self._save_learned(uid, ranges)
            except Exception as exc:
                self._log(f"WARNING: the learned ranges of {uid} were not "
                          f"saved: {exc}")
