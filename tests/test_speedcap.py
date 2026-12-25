"""Per-connection speed limit: the measurement, the budget and the verdict.

The two servers here are the two shapes the module has to tell apart: one
that gives every connection its own rate, and one whose connections share a
single total rate. Both are plain http.server on 127.0.0.1, so nothing here
touches the network, DNS or a running tunnel, and the short `seconds` keep
the whole file fast on a busy machine.
"""
from __future__ import annotations

import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from xrayui.core import speedcap

# The servers below write in pieces smaller than the reader's 64 KiB chunk,
# so one read is one piece and the numbers stay readable.
CHUNK = 16 * 1024
# The shared-rate server writes in pieces this small and re-reads its share
# after each one: a whole file in one burst would hide the sharing.
PIECE = 4 * 1024


def _direct_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class _Server:
    """A local http.server with a handler the test decides.

    `rate` is bytes per second for the connection that asked; `shared` is
    bytes per second for all connections together, when the server caps the
    total instead of each connection.
    """

    def __init__(self, *, rate: float | None = None, shared: float | None = None,
                 body: bytes = b"a", status: int = 200, requests: list | None = None):
        self.rate = rate
        self.shared = shared
        self.body = body
        self.status = status
        self.requests = requests if requests is not None else []
        self.open = 0  # connections being served right now
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):  # noqa: N802 -- BaseHTTPRequestHandler's own naming
                outer.requests.append(self.path)
                if outer.status != 200:
                    self.send_response(outer.status)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                size = PIECE if outer.shared is not None else CHUNK
                with outer.lock:
                    outer.open += 1
                try:
                    sent = 0
                    while sent < len(outer.body):
                        piece = outer.body[sent:sent + size]
                        self.wfile.write(piece)
                        self.wfile.flush()
                        sent += len(piece)
                        pace = self._pace(outer)
                        if pace:
                            time.sleep(len(piece) / pace)
                finally:
                    with outer.lock:
                        outer.open -= 1

            def log_message(self, *args):
                pass

            def _pace(self, server):
                """Bytes per second this connection may use right now."""
                if server.rate is not None:
                    return server.rate
                if server.shared is None:
                    return 0.0
                # A shared cap split over the connections open now, so a
                # connection that leaves gives its share to the others.
                with server.lock:
                    sharing = max(1, server.open)
                return server.shared / sharing

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/file"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def _budget(total: int = speedcap.MAX_BYTES) -> speedcap.Budget:
    return speedcap.Budget(total)


# -- pick_url ----------------------------------------------------------------
def test_pick_url_skips_a_dead_one_and_a_too_small_one():
    big = _Server(body=b"a" * (2 * speedcap.PROBE_BYTES))
    small = _Server(body=b"a" * (speedcap.PROBE_BYTES - 1))
    busy = _Server(status=429)
    urls = ("http://127.0.0.1:1/dead", busy.url, small.url, big.url)
    try:
        opener = _direct_opener()
        original = speedcap.URLS
        speedcap.URLS = urls
        try:
            assert speedcap.pick_url(opener=opener, timeout=2.0) == big.url
        finally:
            speedcap.URLS = original
    finally:
        big.close()
        small.close()
        busy.close()


def test_pick_url_is_none_when_nothing_answers():
    original = speedcap.URLS
    speedcap.URLS = ("http://127.0.0.1:1/dead", "http://127.0.0.1:2/also-dead")
    try:
        assert speedcap.pick_url(opener=_direct_opener(), timeout=1.0) is None
    finally:
        speedcap.URLS = original


def test_pick_url_never_raises_on_a_broken_opener():
    class Broken:
        def open(self, url, timeout=None):
            raise OSError("no route")

    original = speedcap.URLS
    speedcap.URLS = ("http://127.0.0.1:1/one",)
    try:
        assert speedcap.pick_url(opener=Broken(), timeout=1.0) is None
    finally:
        speedcap.URLS = original


# -- measure -----------------------------------------------------------------
def test_a_server_that_gives_every_connection_its_own_rate():
    server = _Server(rate=250_000, body=b"a" * (64 * CHUNK))
    try:
        one = speedcap.measure(server.url, 1, 0.5, budget=_budget(),
                               cancel=threading.Event(), opener=_direct_opener())
        step = speedcap.measure(server.url, 4, 0.5, budget=_budget(),
                                cancel=threading.Event(), opener=_direct_opener())
        # 4 connections x 2 Mbit/s is 8 at most. A busy machine only gets
        # slower, so the lower bound is against one connection on it.
        assert step.mbps < 10.0
        assert step.mbps > one.mbps * 2
        assert step.failed == 0
        assert step.connections == 4
        assert step.bytes > 0
    finally:
        server.close()


def test_a_server_whose_connections_share_one_total_rate():
    server = _Server(shared=250_000, body=b"a" * (64 * CHUNK))
    try:
        one = speedcap.measure(server.url, 1, 0.5, budget=_budget(),
                               cancel=threading.Event(), opener=_direct_opener())
        many = speedcap.measure(server.url, 4, 0.5, budget=_budget(),
                                cancel=threading.Event(), opener=_direct_opener())
        # The total cannot grow with the connections: 2 Mbit/s, where four
        # with a rate of their own would reach 8.
        assert 0 < one.mbps < 3.0
        assert 0 < many.mbps < 3.0
    finally:
        server.close()


def test_a_thread_whose_file_ended_asks_for_another_one():
    # A file of one chunk: the server ends it, and the thread must start a
    # new request instead of ending the measurement.
    requests: list = []
    server = _Server(rate=250_000, body=b"a" * CHUNK, requests=requests)
    try:
        step = speedcap.measure(server.url, 2, 0.5, budget=_budget(),
                                cancel=threading.Event(), opener=_direct_opener())
        assert len(requests) > 2  # more requests than threads: files ended
        assert step.bytes > CHUNK * 2
        assert step.failed == 0
    finally:
        server.close()


def test_a_server_that_answers_429_counts_as_failed():
    server = _Server(status=429)
    try:
        step = speedcap.measure(server.url, 4, 0.2, budget=_budget(),
                                cancel=threading.Event(), opener=_direct_opener())
        assert step.failed == 4
        assert step.bytes == 0
        assert step.mbps == 0.0
    finally:
        server.close()


def test_the_budget_is_respected_within_one_chunk_per_connection():
    # 3 chunks of 64 KiB: with 4 connections the run may overshoot by at
    # most one read per connection, never a whole step's worth.
    budget = _budget(3 * speedcap.CHUNK)
    server = _Server(rate=250_000, body=b"a" * (64 * CHUNK))
    try:
        step = speedcap.measure(server.url, 4, 5.0, budget=budget,
                                cancel=threading.Event(), opener=_direct_opener())
        assert step.bytes <= 3 * speedcap.CHUNK + 4 * speedcap.CHUNK
        assert budget.used == step.bytes
        assert budget.room() >= -4 * speedcap.CHUNK
    finally:
        server.close()


def test_an_empty_budget_reads_nothing():
    server = _Server(rate=250_000, body=b"a" * (4 * CHUNK))
    try:
        step = speedcap.measure(server.url, 4, 0.5, budget=_budget(0),
                                cancel=threading.Event(), opener=_direct_opener())
        assert step.bytes == 0
        assert step.failed == 4
    finally:
        server.close()


def test_cancel_in_the_middle_returns_quickly_and_leaves_no_thread():
    server = _Server(rate=250_000, body=b"a" * (64 * CHUNK))
    cancel = threading.Event()
    before = threading.active_count()
    try:
        started = time.monotonic()
        timer = threading.Timer(0.3, cancel.set)
        timer.start()
        step = speedcap.measure(server.url, 4, 30.0, budget=_budget(),
                                cancel=cancel, opener=_direct_opener())
        elapsed = time.monotonic() - started
        timer.join()
        assert elapsed < 5.0  # the 30 s window was cut short
        assert step.bytes < 64 * CHUNK * 4  # it did not read the whole file
        deadline = time.monotonic() + 2.0
        while threading.active_count() > before and time.monotonic() < deadline:
            time.sleep(0.02)
        assert threading.active_count() <= before
    finally:
        server.close()


def test_a_clock_that_is_passed_in_is_the_one_the_rate_uses():
    # The clock is passed in, so the window is whatever it says: hold it
    # still for the first byte, then move it 0.5 s ahead, and the Step must
    # report a 0.5 s window and the rate that follows from it.
    server = _Server(rate=250_000, body=b"a" * (64 * CHUNK))
    now = [100.0]

    def fake_clock():
        return now[0]

    def jump():
        # Called from the reading thread once the window has started.
        now[0] = 100.5

    try:
        step = speedcap.measure(server.url, 1, 0.5, budget=_budget(),
                                cancel=threading.Event(),
                                opener=_direct_opener(), clock=fake_clock,
                                on_first_byte=jump)
        # The window ends on the fake clock, so it is exactly 0.5 s.
        assert step.seconds == pytest.approx(0.5)
        assert step.bytes > 0
        assert step.mbps == pytest.approx(step.bytes * 8 / 0.5 / 1e6)
    finally:
        server.close()


# -- verdict -----------------------------------------------------------------
def _step(connections: int, mbps: float, *, failed: int = 0, bytes_: int = 1) -> speedcap.Step:
    return speedcap.Step(connections=connections, bytes=bytes_, seconds=1.0,
                         mbps=mbps, failed=failed)


def test_verdict_borders_at_exactly_the_two_ratios():
    single = _step(1, 10.0)
    # exactly 1.5x is LINE's upper border and MIXED's lower one
    assert speedcap.verdict([single, _step(4, 15.0)]) == speedcap.MIXED
    assert speedcap.verdict([single, _step(4, 14.99)]) == speedcap.LINE
    # exactly 2.5x is PER_CONNECTION
    assert speedcap.verdict([single, _step(4, 25.0)]) == speedcap.PER_CONNECTION
    assert speedcap.verdict([single, _step(4, 24.99)]) == speedcap.MIXED


def test_verdict_takes_the_best_of_the_multi_connection_steps():
    single = _step(1, 10.0)
    assert speedcap.verdict([single, _step(4, 12.0), _step(16, 30.0)]) == \
        speedcap.PER_CONNECTION
    assert speedcap.verdict([single, _step(4, 30.0), _step(16, 12.0)]) == \
        speedcap.PER_CONNECTION


def test_verdict_is_unknown_without_a_usable_one_connection_step():
    assert speedcap.verdict([_step(4, 30.0)]) == speedcap.UNKNOWN
    assert speedcap.verdict([]) == speedcap.UNKNOWN
    # more than a quarter of the connections got nothing: not usable
    assert speedcap.verdict([_step(1, 10.0, failed=1), _step(4, 30.0)]) == \
        speedcap.UNKNOWN
    # exactly a quarter of four connections is still usable
    assert speedcap.verdict([_step(4, 10.0, failed=1), _step(16, 30.0),
                             _step(1, 10.0, failed=0)]) == speedcap.PER_CONNECTION


def test_a_zero_bytes_one_connection_step_divides_by_nothing():
    # 0 bytes means the step measured nothing, so there is no ratio and no
    # division by zero: UNKNOWN, whatever the other steps say.
    assert speedcap.verdict([_step(1, 0.0, bytes_=0), _step(4, 30.0)]) == \
        speedcap.UNKNOWN
    step = speedcap.Step(connections=1, bytes=0, seconds=0.0, mbps=0.0, failed=1)
    assert speedcap.verdict([step, _step(4, 30.0)]) == speedcap.UNKNOWN


# -- run ---------------------------------------------------------------------
def test_run_reports_every_step_and_verdicts_the_result():
    server = _Server(rate=250_000, body=b"a" * (64 * CHUNK))
    seen: list[speedcap.Step] = []
    original = (speedcap.URLS, speedcap.STEP_S)
    speedcap.URLS = (server.url,)
    speedcap.STEP_S = 0.3  # the same run, short enough for the whole file
    try:
        report = speedcap.run(seen.append, threading.Event(),
                              opener=_direct_opener())
        assert [step.connections for step in seen] == list(speedcap.STEPS)
        assert len(report.steps) == len(speedcap.STEPS)
        assert report.error == ""
        # 2 Mbit/s per connection and 250 kB/s per connection here, so the
        # 16-connection step is far over 2.5 times the one-connection step.
        assert report.verdict == speedcap.PER_CONNECTION
    finally:
        speedcap.URLS, speedcap.STEP_S = original
        server.close()


def test_run_stops_when_no_url_answers():
    original = speedcap.URLS
    speedcap.URLS = ("http://127.0.0.1:1/dead",)
    seen: list[speedcap.Step] = []
    try:
        report = speedcap.run(seen.append, threading.Event(),
                              opener=_direct_opener())
        assert report.steps == ()
        assert report.verdict == speedcap.UNKNOWN
        assert report.error
        assert seen == []
    finally:
        speedcap.URLS = original


def test_run_stops_early_on_cancel():
    server = _Server(rate=250_000, body=b"a" * (64 * CHUNK))
    cancel = threading.Event()
    seen: list[speedcap.Step] = []

    class CancelAfterFirstStep:
        """An opener that sets cancel once the first step is under way."""

        def __init__(self, inner):
            self.inner = inner
            self.opened = 0

        def open(self, url, timeout=None):
            self.opened += 1
            if self.opened > 2:
                cancel.set()
            return self.inner.open(url, timeout=timeout)

    original = (speedcap.URLS, speedcap.STEP_S)
    speedcap.URLS = (server.url,)
    speedcap.STEP_S = 0.3
    try:
        report = speedcap.run(seen.append, cancel,
                              opener=CancelAfterFirstStep(_direct_opener()))
        assert 0 < len(report.steps) < len(speedcap.STEPS)
        assert len(seen) == len(report.steps)
    finally:
        speedcap.URLS, speedcap.STEP_S = original
        server.close()


def test_a_fast_first_step_leaves_data_for_the_others():
    server = _Server(rate=250_000, body=b"a" * (64 * CHUNK))
    seen: list[speedcap.Step] = []
    original = (speedcap.URLS, speedcap.STEP_S, speedcap.MAX_BYTES)
    speedcap.URLS = (server.url,)
    speedcap.STEP_S = 5.0
    speedcap.MAX_BYTES = 9 * speedcap.CHUNK
    try:
        report = speedcap.run(seen.append, threading.Event(),
                              opener=_direct_opener())
        assert [step.connections for step in report.steps] == list(speedcap.STEPS)
        # Over its share by one chunk per connection at most.
        left = 9 * speedcap.CHUNK
        for parts, step in zip((3, 2, 1), report.steps, strict=True):
            assert 0 < step.bytes <= left // parts + step.connections * speedcap.CHUNK
            left -= step.bytes
    finally:
        speedcap.URLS, speedcap.STEP_S, speedcap.MAX_BYTES = original
        server.close()


def test_the_module_defaults_are_the_measured_ones():
    assert speedcap.STEPS == (1, 4, 16)
    assert speedcap.STEP_S == 5.0
    assert speedcap.MAX_BYTES == 150_000_000
    assert speedcap.URLS == (
        "https://dl.google.com/go/go1.23.0.linux-amd64.tar.gz",
        "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.6.tar.xz")
    assert all(url.startswith("https://") for url in speedcap.URLS)


def test_a_cancelled_search_opens_no_address():
    class Opener:
        def open(self, *_args, **_kwargs):
            raise AssertionError("opened after cancel")

    cancel = threading.Event()
    cancel.set()
    assert speedcap.pick_url(opener=Opener(), cancel=cancel) is None
