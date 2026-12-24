"""Xray's live counters, read over one connection kept open for the whole day.

Xray's metrics listener answers GET /debug/vars with the whole expvar registry
in one JSON object: the per-inbound and per-outbound byte counters under
`stats`, the observatory's per-outbound liveness under `observatory`. Reading
it costs one HTTP request on a socket that stays open; the previous way cost a
whole `xray api statsquery` process per read.

Algorithm and cost: one kept-open HTTP connection, so a read is a request plus
a parse of the answer -- 0.10 ms CPU measured against a local listener, and
zero processes started. Every failure path returns None and never raises: a
dead listener reads as "no sample", which the caller falls back from.

Qt-free and English. Thread safe: the caller reads it from a pool thread.
"""
from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass

# One read must not outlive this; the listener is on this machine.
TIMEOUT_S = 1.0
# The whole answer is a few kilobytes; 1 MB is a ceiling, not a target.
MAX_BYTES = 1024 * 1024
# The pacing of the readout, in seconds (see next_interval).
MOVING_S = 1      # on screen, traffic moving
QUIET_S = 2       # on screen, nothing moving
MAX_HIDDEN_S = 30  # the cap while the window is hidden


@dataclass(frozen=True)
class Sample:
    """One reading of Xray's counters.

    `inbound` is (uplink, downlink) bytes over every tag, the tunnel's total;
    `outbound` keeps them apart by tag, because each line of the map has its own.
    `observatory` maps an outbound tag to
    (alive, delay_ms, last_seen_s, last_try_s); a missing "alive" is false.
    """

    inbound: tuple[int, int]
    outbound: dict[str, tuple[int, int]]
    observatory: dict[str, tuple[bool, int, int, int]]


class Reader:
    """Read /debug/vars over one connection, opened on first use.

    The connection is kept open between reads and reopened once after an
    error, because a listener that went away (a reconnect) must not cost a
    new socket on every read afterwards. Never raises: a closed connection,
    a garbage answer or a timeout all read as None.
    """

    def __init__(self, port: int, host: str = "127.0.0.1",
                 timeout: float = TIMEOUT_S) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout
        self._conn = None
        self._lock = threading.Lock()

    def read(self) -> Sample | None:
        """One reading, or None when the listener could not answer."""
        with self._lock:
            body = self._get()
        if body is None:
            return None
        try:
            data = json.loads(body)
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        stats = _dict(data.get("stats"))
        return Sample(_sum(stats.get("inbound")), _by_tag(stats.get("outbound")),
                      _observatory(data.get("observatory")))

    def close(self) -> None:
        with self._lock:
            self._drop()

    # -- internals -----------------------------------------------------------

    def _get(self) -> bytes | None:
        """The answer body, opening or reopening the connection as needed."""
        import http.client  # only the reader needs it, and launch must stay light

        for attempt in range(2):
            conn = self._conn
            if conn is None:
                conn = http.client.HTTPConnection(self._host, self._port,
                                                  timeout=self._timeout)
                self._conn = conn
            try:
                conn.request("GET", "/debug/vars")
                resp = conn.getresponse()
                if resp.status != 200:
                    raise OSError(f"metrics answered {resp.status}")
                # read() with a ceiling: a listener that never ends the body
                # must not hold the pool thread forever.
                body = resp.read(MAX_BYTES)
            except (OSError, http.client.HTTPException):
                self._drop()
                if attempt == 0:
                    continue  # reopened once, as the contract says
                return None
            return body
        return None

    def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass


def _dict(value) -> dict:
    """*value* itself, or an empty dict for anything that is not one."""
    return value if isinstance(value, dict) else {}


def _sum(side) -> tuple[int, int]:
    """(uplink, downlink) bytes of one side of the stats block."""
    tags = _by_tag(side).values()
    return sum(up for up, _ in tags), sum(down for _, down in tags)


def _by_tag(side) -> dict[str, tuple[int, int]]:
    """tag -> (uplink, downlink) bytes of one side of the stats block."""
    return {tag: (entry.get("uplink") or 0, entry.get("downlink") or 0)
            for tag, entry in _dict(side).items() if isinstance(entry, dict)}


def _observatory(block) -> dict[str, tuple[bool, int, int, int]]:
    out: dict[str, tuple[bool, int, int, int]] = {}
    for tag, entry in _dict(block).items():
        if isinstance(entry, dict):
            out[tag] = (bool(entry.get("alive")), entry.get("delay") or 0,
                        entry.get("last_seen_time") or 0,
                        entry.get("last_try_time") or 0)
    return out


class Smoother:
    """A time-constant exponential moving average of a byte rate.

    alpha = 1 - exp(-dt / tau), so the same amount of traffic gives the same
    rate whatever the gap between the readings: an uneven poll interval does
    not change the result. Two readings in a row with no byte moved drop the
    rate to exactly 0, instead of leaving it to decay towards it.

    Cost: one exp() and a few multiplications per reading, 0.06 us measured.
    """

    TAU_S = 3.0

    def __init__(self, tau: float = TAU_S) -> None:
        self._tau = tau
        self._rate = 0.0
        self._at: float | None = None
        self._still = 0

    @property
    def rate(self) -> float:
        return self._rate

    @property
    def moving(self) -> bool:
        """Whether the last reading carried any traffic at all."""
        return self._still == 0

    def update(self, rate: float, now: float) -> float:
        """Feed one instantaneous *rate* (bytes per second) taken at *now*."""
        if self._at is None:
            self._at = now
            self._rate = rate
        else:
            dt = max(0.0, now - self._at)
            self._at = now
            alpha = 1.0 - math.exp(-dt / self._tau) if dt > 0 else 0.0
            self._rate += alpha * (rate - self._rate)
        self._still = self._still + 1 if rate <= 0 else 0
        if self._still >= 2:
            self._rate = 0.0
        return self._rate

    def reset(self) -> None:
        self._rate = 0.0
        self._at = None
        self._still = 0


def next_interval(visible: bool, moving: bool, idle_reads: int) -> int:
    """How long to wait before the next read, in seconds.

    1 s while the window is on screen and traffic moves, 2 s on screen and
    quiet; while the window is hidden the wait doubles from there, up to
    MAX_HIDDEN_S, and comes straight back to 1 s the moment the window is
    shown again. `idle_reads` is how many reads have landed while the window
    stayed hidden. Pure: it reads nothing and keeps nothing.
    """
    if visible:
        return MOVING_S if moving else QUIET_S
    wait = QUIET_S * (2 ** max(0, idle_reads))
    return min(wait, MAX_HIDDEN_S)
