"""The real probes, over fakes and 127.0.0.1 only."""
from __future__ import annotations

import socket
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from xrayui.core import doctor, firewall, health, leakcheck, netview, network
from xrayui.core.doctor import Context, Facts, default_probes
from xrayui.core.profiles import Profile
from xrayui.core.subscription import Subscription, Usage


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(int(self.path.strip("/") or 200))
        self.send_header("Location", "http://127.0.0.1:1/")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def web():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    yield f"127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("status, opens", [
    (200, True), (302, True), (404, True), (403, True), (500, False), (503, False),
])
def test_any_answer_below_500_opens(web, status, opens):
    assert doctor._site_opens(f"http://{web}/{status}") is opens


def test_a_tls_or_connect_failure_does_not_open(web):
    assert doctor._site_opens(f"https://{web}/") is False
    assert doctor._site_opens(f"http://127.0.0.1:{_closed_port()}/") is False


def test_the_clock_is_read_from_the_date_header(web, monkeypatch):
    monkeypatch.setattr(health, "PROBE_URLS", (f"https://{web}/204",))
    assert abs(doctor._clock_skew()) < 5
    hour_ago = formatdate(time.time() - 3600, usegmt=True)
    monkeypatch.setattr(_Handler, "date_time_string", lambda *args: hour_ago)
    assert doctor._clock_skew() == pytest.approx(3600, abs=5)


def test_a_server_is_asked_over_tcp(web):
    port = int(web.rsplit(":", 1)[1])
    up = default_probes(Context(profile=Profile(address="127.0.0.1", port=port)))
    down = default_probes(Context(profile=Profile(address="127.0.0.1",
                                                  port=_closed_port())))
    assert up["server_reachable"]() is True
    assert down["server_reachable"]() is False


@pytest.mark.parametrize("over", [
    {"protocol": "hysteria2"}, {"protocol": "wireguard"}, {"network": "quic"},
    {"network": "kcp"}, {"address": ""},
    {"protocol": "masque", "masque_http_version": "h3"},
])
def test_a_udp_server_has_no_tcp_question(over):
    profile = Profile(**{"address": "127.0.0.1", **over})
    assert "server_reachable" not in default_probes(Context(profile=profile))


def test_every_probe_fills_a_real_field_and_an_empty_context_asks_little():
    probes = default_probes(Context())
    assert set(probes) == {"default_route", "direct_internet", "tunnel_ok",
                           "dns_ok", "clock_skew_s"}
    assert set(probes) <= set(Facts.__dataclass_fields__)


def test_a_probe_that_hangs_answers_nothing(monkeypatch):
    monkeypatch.setattr(doctor, "PROBE_TIMEOUT_S", 0.05)
    probes = default_probes(Context(is_connected=lambda: time.sleep(0.5) or True))
    start = time.monotonic()
    assert probes["connected"]() is None
    assert time.monotonic() - start < 0.3


@pytest.mark.parametrize("usage, expired, used_up", [
    (Usage(), None, None),
    (Usage(total=100, download=100), None, True),
    (Usage(total=100, download=10), None, False),
    (Usage(expire=1), True, None),
    (Usage(expire=4_000_000_000), False, None),
])
def test_the_subscription_of_the_server(usage, expired, used_up):
    sub = Subscription(usage=usage, profile_uids=["a"])
    other = Subscription(usage=Usage(expire=1, total=1, upload=1), profile_uids=["b"])
    probes = default_probes(Context(profile=Profile(uid="a"),
                                    subscriptions=lambda: [other, sub]))
    assert probes["sub_expired"]() is expired
    assert probes["sub_quota_used_up"]() is used_up


def test_a_server_with_no_subscription_is_unknown():
    probes = default_probes(Context(profile=Profile(uid="z"), subscriptions=list))
    assert probes["sub_expired"]() is None


@pytest.mark.parametrize("held, switch, wall, connected, expected", [
    (True, False, False, False, True), (False, True, False, False, True),
    (False, False, True, False, True), (False, False, False, False, False),
    (True, True, True, True, False),
])
def test_the_guard_holds_only_with_no_tunnel(monkeypatch, held, switch, wall,
                                             connected, expected):
    monkeypatch.setattr(firewall, "is_active", lambda: wall)
    probes = default_probes(Context(
        is_connected=lambda: connected, guard_held=lambda: held,
        killswitch_active=lambda: switch))
    assert probes["guard_holding"]() is expected


@pytest.mark.parametrize("found, errors, expected", [
    (object(), [], True), (None, [], False), (None, ["ip failed"], None),
])
def test_the_default_route(monkeypatch, found, errors, expected):
    snap = SimpleNamespace(routes=[], ifaces=[], errors=errors)
    monkeypatch.setattr(netview, "snapshot", lambda: snap)
    monkeypatch.setattr(netview, "default_route", lambda routes, ifaces: found)
    assert default_probes(Context())["default_route"]() is expected


@pytest.mark.parametrize("alias, ip, expected", [
    ("eth0", "1.2.3.4", True), ("eth0", None, False), (None, "1.2.3.4", None),
])
def test_the_internet_is_asked_past_the_tunnel(monkeypatch, alias, ip, expected):
    used = []
    monkeypatch.setattr(network, "detect_interface", lambda: None)
    monkeypatch.setattr(leakcheck, "_run_real_ip_probe",
                        lambda name, timeout: used.append(name) or ip)
    probes = default_probes(Context(alias=lambda: alias))
    assert probes["direct_internet"]() is expected
    assert used == ([alias] if alias else [])


def test_a_resolver_that_fails_is_broken_dns(monkeypatch):
    def fail(*args):
        raise socket.gaierror("no name")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    assert default_probes(Context())["dns_ok"]() is False


def _owner(site, items=(), routing=None, get_profile=None):
    context = Context(site=site, site_routes=list(items), routing=routing or {},
                      get_profile=get_profile)
    return default_probes(context)["site_owner"]()


@pytest.mark.parametrize("site, expected", [
    ("example.com", "direct"), ("www.example.com", "direct"),
    ("notexample.com", "main"), ("ads.test", "block"), ("plain.org", "main"),
])
def test_who_owns_a_site(site, expected):
    items = [{"target": "direct", "domains": ["example.com"]},
             {"target": "block", "domains": ["off.test"], "enabled": False}]
    routing = {"mode": "mine", "sets": [{"id": "mine", "rules": [
        {"outbound": "block", "domain": ["ads.test"]},
        {"outbound": "direct", "domain": ["plain.org"], "port": "22"},
    ]}]}
    assert _owner(site, items, routing) == expected


def test_a_site_route_beats_routing_and_a_deleted_server_blocks():
    items = [{"target": "server", "profile_uid": "gone", "domains": ["a.test"]}]
    routing = {"bypass_domains": ["a.test"]}
    assert _owner("a.test", items, routing, get_profile=lambda uid: object()) == "server"
    assert _owner("a.test", items, routing, get_profile=lambda uid: None) == "block"
    assert _owner("a.test", (), routing) == "direct"


def test_check_asks_about_the_host_of_a_pasted_link(monkeypatch):
    seen = {}

    def fake(context):
        seen["site"] = context.site
        return {}

    monkeypatch.setattr(doctor, "default_probes", fake)
    facts, _ = doctor.check(Context(), "https://news.example.com/a?b=1")
    assert seen["site"] == facts.site == "news.example.com"
