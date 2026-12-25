"""Is the limit on each connection, or on the line as a whole?

Measured on one network: 1 connection 4 Mbit/s, 8 -> 13-22, 16 -> 41-44,
48 -> 91. That shape means the limit is per connection: one download stays
slow while several together add up. A line with no such limit gives the same
speed on one connection as on many.

So this reads the same file through `connections` threads, each its own
request and so its own TCP connection, and compares the rate of one
connection with the rate of several. The rate is bytes * 8 / seconds / 1e6,
so Mbit/s.

Qt-free and English; the UI turns the verdict into words. Everything goes
through the system route, which while connected is the tunnel itself, and no
proxy is taken from the environment: the direct opener geo_exit builds is
the same one health.probe uses.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

# -- what to measure ---------------------------------------------------------
STEPS = (1, 4, 16)  # connections per step, in the order the steps run
STEP_S = 5.0        # how long each step reads, in seconds
MAX_BYTES = 150_000_000  # the whole run stops after this many bytes

# Candidates in order, https only: a large static file on a CDN, so the
# server keeps streaming for as long as we read instead of ending at once.
URLS = ("https://dl.google.com/go/go1.23.0.linux-amd64.tar.gz",
        "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.6.tar.xz")

# A candidate must prove itself before a step is measured on it.
PROBE_BYTES = 64 * 1024

CHUNK = 64 * 1024  # one read, in bytes

# -- verdict -----------------------------------------------------------------
UNKNOWN = "unknown"
PER_CONNECTION = "per_connection"
LINE = "line"
MIXED = "mixed"

# The rate of several connections against the rate of one: at or above the
# first number the limit is per connection, below the second the single
# connection was already using the whole line.
PER_CONNECTION_RATIO = 2.5
LINE_RATIO = 1.5

# One read may not stall longer than this; the socket timeout is what stops
# a thread that is waiting for a server that went quiet.
READ_TIMEOUT_S = 5.0
# How often the main thread looks at cancel, at the clock and at the budget.
POLL_S = 0.05


@dataclass(frozen=True)
class Step:
    """One measured step.

    `bytes` is what every connection of the step read together and `mbps`
    their total, so the two share one window of `seconds`. `failed` counts
    the threads that never received a byte: a server that answered 429, or
    one that dropped the connection before the first byte.
    """

    connections: int
    bytes: int
    seconds: float
    mbps: float
    failed: int


@dataclass(frozen=True)
class Report:
    """The whole run: one Step per completed step and the verdict on them.

    `error` is set when no candidate URL answered, so no step could run.
    """

    steps: tuple[Step, ...]
    verdict: str
    error: str = ""


class Budget:
    """The whole run's byte budget, shared by every thread of every step."""

    def __init__(self, total: int):
        self.total = total
        self.used = 0
        self._lock = threading.Lock()

    def room(self) -> int:
        """How many bytes may still be read. 0 means the run is over."""
        with self._lock:
            return self.total - self.used

    def add(self, count: int) -> None:
        with self._lock:
            self.used += count


def _default_opener():
    from . import geo_exit

    return geo_exit.build_opener(None)


def pick_url(opener=None, timeout: float = 6.0,
             cancel: threading.Event | None = None) -> str | None:
    """The first URL that answers 200 or 206 and yields at least 64 KiB.

    Never raises: a dead host, an answer that is not 200 or 206, or a body
    that ends early all just mean "not this one", and None means none of
    them worked.
    """
    handle = opener if opener is not None else _default_opener()
    for url in URLS:
        if cancel is not None and cancel.is_set():
            return None
        try:
            with handle.open(url, timeout=timeout) as resp:
                if getattr(resp, "status", None) not in (200, 206):
                    continue
                got = 0
                while got < PROBE_BYTES:
                    chunk = resp.read1(min(CHUNK, PROBE_BYTES - got))
                    if not chunk:
                        break  # the file ended before 64 KiB: too small
                    got += len(chunk)
                if got >= PROBE_BYTES:
                    return url
        except Exception:
            continue  # a bad candidate is skipped, never fatal
    return None


def measure(url: str, connections: int, seconds: float, *, budget: Budget,
            cancel: threading.Event, opener=None, clock=time.monotonic,
            on_first_byte=None) -> Step:
    """Read through `connections` connections for `seconds` and rate them.

    Every thread has its own request and so its own TCP connection, and
    reads CHUNK at a time until the time is up, the shared budget is used,
    or `cancel` is set. A thread whose file ends starts another request, so
    a small file does not end the measurement.

    The clock for the rate starts when the first byte of any thread arrives,
    so TLS set-up is not counted as slow transfer. Every thread is joined
    before this returns and nothing is left running. `on_first_byte`, when
    given, is called from that thread once the start of the window is taken.
    """
    handle = opener if opener is not None else _default_opener()
    stop = threading.Event()
    lock = threading.Lock()
    counts = [0] * connections
    started: list[float] = []

    def worker(index: int) -> None:
        conn = None
        try:
            while not stop.is_set() and budget.room() > 0:
                if conn is None:
                    conn = handle.open(url, timeout=READ_TIMEOUT_S)
                chunk = conn.read1(min(CHUNK, budget.room()))
                if not chunk:
                    conn.close()  # the file ended: ask for another one
                    conn = None
                    continue
                now = clock()
                with lock:
                    counts[index] += len(chunk)
                    budget.add(len(chunk))
                    if not started:
                        started.append(now)
                        announce = True
                    else:
                        announce = False
                if announce and on_first_byte is not None:
                    on_first_byte()
        except Exception:
            pass  # one broken connection is this thread's loss, not the run's
        finally:
            if conn is not None:
                conn.close()

    threads = [threading.Thread(target=worker, args=(i,), daemon=True)
               for i in range(connections)]
    for thread in threads:
        thread.start()
    # Wait for the first byte before starting the clock: a thread still in
    # its TLS handshake must not make the transfer look slow.
    while not started and not cancel.is_set() and budget.room() > 0:
        if not any(thread.is_alive() for thread in threads):
            break
        cancel.wait(POLL_S)
    if started:
        end = started[0] + seconds
        while not cancel.is_set() and clock() < end and budget.room() > 0:
            cancel.wait(POLL_S)
    stop.set()
    for thread in threads:
        # A stuck read ends on its own at READ_TIMEOUT_S; the join waits for
        # it, and the daemon flag covers a socket that ignores its timeout.
        thread.join(READ_TIMEOUT_S + POLL_S)

    total = sum(counts)
    elapsed = clock() - started[0] if started else 0.0
    return Step(connections=connections, bytes=total, seconds=elapsed,
                mbps=total * 8 / elapsed / 1e6 if elapsed > 0 else 0.0,
                failed=sum(1 for count in counts if count == 0))


def run(on_step, cancel: threading.Event, *, opener=None) -> Report:
    """Pick a URL, then measure every step in STEPS, reporting each as it lands.

    Stops early when `cancel` is set or the budget is used, and calls
    `on_step` once per completed step.
    """
    handle = opener if opener is not None else _default_opener()
    url = pick_url(opener=handle, cancel=cancel)
    if url is None:
        return Report((), UNKNOWN, "no candidate URL answered")
    left = MAX_BYTES
    steps: list[Step] = []
    for index, connections in enumerate(STEPS):
        if cancel.is_set() or left <= 0:
            break
        # An even share of what is left, so a fast first step cannot use it all.
        budget = Budget(left // (len(STEPS) - index))
        step = measure(url, connections, STEP_S, budget=budget, cancel=cancel,
                       opener=handle)
        left -= budget.used
        steps.append(step)
        on_step(step)
    return Report(tuple(steps), verdict(steps))


def verdict(steps) -> str:
    """What the steps say about the limit. Pure: no I/O, no clock.

    One of UNKNOWN, PER_CONNECTION, LINE or MIXED. PER_CONNECTION means
    "each connection is slow, several together are faster"; what limits the
    speed, and where that limit sits, is not known from this measurement.
    """
    usable = [step for step in steps if _usable(step)]
    single = next((step for step in usable if step.connections == 1), None)
    if single is None or len(usable) < 2:
        return UNKNOWN
    rates = [step.mbps for step in usable if step.connections > 1]
    if not rates:
        return UNKNOWN
    ratio = max(rates) / single.mbps if single.mbps > 0 else 0.0
    if ratio >= PER_CONNECTION_RATIO:
        return PER_CONNECTION
    if ratio < LINE_RATIO:
        return LINE
    return MIXED


def _usable(step: Step) -> bool:
    """A step that measured something, with at most a quarter of its
    connections getting nothing at all."""
    return step.bytes > 0 and step.failed * 4 <= step.connections
