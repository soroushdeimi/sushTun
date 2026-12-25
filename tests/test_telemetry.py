"""Xray's live counters over one kept-open connection, against a real server."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from xrayui.core import metrics, telemetry
from xrayui.core.state import State

ANSWER = {"stats": {"inbound": {"tun": {"uplink": 5, "downlink": 70},
                                "socks": {"downlink": 30}},
                    "outbound": {"proxy": {"uplink": 4, "downlink": 90},
                                 "direct": {"uplink": 1}}},
          "observatory": {"proxy": {"alive": True, "delay": 48,
                                    "last_seen_time": 7, "last_try_time": 8},
                          "sites-b": {"last_try_time": 9}}}


@pytest.fixture
def listener():
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            server.sockets += 1

        def do_GET(self):  # noqa: N802
            body = server.body
            self.send_response(server.status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            if server.hang_up:
                self.close_connection = True

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.sockets, server.status, server.hang_up = 0, 200, False
    server.body = json.dumps(ANSWER).encode()
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def reader(listener):
    reader = telemetry.Reader(listener.server_port)
    yield reader
    reader.close()


def test_a_sample_keeps_every_outbound_apart(reader):
    sample = reader.read()
    assert sample.inbound == (5, 100)
    assert sample.outbound == {"proxy": (4, 90), "direct": (1, 0)}
    assert sample.observatory == {"proxy": (True, 48, 7, 8),
                                  "sites-b": (False, 0, 0, 9)}


def test_many_reads_share_one_socket(listener, reader):
    assert all(reader.read() for _ in range(20))
    assert listener.sockets == 1


def test_a_closed_connection_is_reopened_within_the_same_read(listener, reader):
    listener.hang_up = True
    assert reader.read() and reader.read()
    assert listener.sockets == 2


@pytest.mark.parametrize("body", [b"", b"not json", b"[1]", b"\xff\xfe",
                                  b'{"stats": [1]}', b'{"stats": {"inbound": 3}}',
                                  b'{"x": "' + b"a" * (telemetry.MAX_BYTES + 10) + b'"}'],
                         # Windows caps an environment variable, where pytest puts the id.
                         ids=["empty", "text", "list", "bytes", "bad-list", "bad-map",
                              "too-long"])
def test_garbage_never_raises_and_the_next_read_works(listener, reader, body):
    listener.body = body
    sample = reader.read()
    assert sample is None or sample.outbound == {}
    listener.body = json.dumps(ANSWER).encode()
    assert reader.read().inbound == (5, 100)


def test_the_process_is_asked_only_after_three_failures_and_then_rarely(monkeypatch):
    asked = []
    clock = [100.0]
    monkeypatch.setattr(metrics, "_STATE", {"fails": 0, "at": float("-inf")})
    monkeypatch.setattr(metrics.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(metrics, "_query_stats_process",
                        lambda port: asked.append(clock[0]))

    class Dead:
        def read(self):
            return None

    for _ in range(25):
        metrics.query_stats(reader=Dead())
        clock[0] += 1
    assert asked == [102.0, 112.0, 122.0]


def test_the_outbounds_reach_the_caller(reader):
    assert metrics.query_stats(reader=reader) == {
        "up": 5, "down": 100, "outbounds": {"proxy": (4, 90), "direct": (1, 0)},
        "observatory": {"proxy": (True, 48, 7, 8), "sites-b": (False, 0, 0, 9)}}


def test_the_smoothing_does_not_depend_on_the_interval():
    often, rarely = telemetry.Smoother(), telemetry.Smoother()
    often.update(0.0, 0.0)
    rarely.update(0.0, 0.0)
    for step in range(1, 61):
        often.update(8.0, step / 10)
    rarely.update(8.0, 6.0)
    assert often.rate == pytest.approx(rarely.rate)
    often.update(0.0, 7.0)
    assert often.rate > 0
    often.update(0.0, 8.0)
    assert often.rate == 0.0


def test_the_pace():
    pace = telemetry.next_interval
    assert (pace(True, True, 9), pace(True, False, 9)) == (1, 2)
    assert [pace(False, True, n) for n in range(6)] == [2, 4, 8, 16, 30, 30]
    assert pace(False, False, 10_000) == 30


def test_the_port_survives_a_restart_of_the_app(tmp_path, monkeypatch):
    monkeypatch.setattr("xrayui.paths.state_dir", lambda: tmp_path)
    state = State()
    assert state.metrics_port == 0
    state.save_metrics_port(4321)
    assert State().metrics_port == 4321
    (tmp_path / "metrics-port.txt").write_text("rubbish")
    assert State().metrics_port == 0
