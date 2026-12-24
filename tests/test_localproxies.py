"""Local proxy on a port: one loopback port per server, SOCKS5 and HTTP together."""
from __future__ import annotations

import copy
import json
import os
import socket
from pathlib import Path

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from xrayui import paths
from xrayui.core import (
    connection,
    exits,
    localproxies,
    render,
    routing,
    settings,
    siteroutes,
    xraycheck,
)
from xrayui.core import forwards as forwards_mod
from xrayui.core.profiles import Profile

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"
GOLDEN = Path(__file__).resolve().parent / "fixtures" / "golden_main.json"

MAIN = Profile(uid="main", protocol="vless", address="m.example", port=443,
               id="11111111-1111-1111-1111-111111111111", network="tcp", security="tls",
               sni="m.example")
DE = Profile(uid="de1", protocol="vless", address="de.example", port=443,
             id="22222222-2222-2222-2222-222222222222", network="tcp", security="reality",
             sni="www.example.com", pbk="Z84J2IelR9ch3k8VtlVhhs5ycBUlXA7wHBWcBrjqnAw",
             sid="ab")
# A plaintext server on a public address: the newer core refuses it.
PLAIN = Profile(uid="pl1", protocol="vless", address="pl.example", port=443,
                id="33333333-3333-3333-3333-333333333333", network="tcp", security="none")
MASQUE = Profile(uid="mq1", protocol="masque", address="mq.example", port=443,
                 network="masque", security="tls", username="u", id="p",
                 masque_http_version="h2")
PROFILES = {p.uid: p for p in (MAIN, DE, PLAIN, MASQUE)}

SSH = {"port": 2222, "target": "10.8.0.5:22", "via": "proxy", "network": "tcp",
       "enabled": True}


def _core() -> dict:
    return copy.deepcopy(settings.DEFAULTS["core"])


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _port_free(monkeypatch):
    monkeypatch.setattr(exits, "port_is_free", lambda port: True)


def _prepare(items, taken=None):
    return localproxies.prepare(items, PROFILES.get, taken)


def _render(profile=MAIN, items=(), core=None, forwards=(), exits_cfg=None, **kw):
    """(the rendered config, every warning the user would see, in order).

    Two sources, joined the way the app joins them: prepare()'s per-item
    warnings and render's logger, which is where a dropped extra is reported.
    *forwards* are the saved forward items, whose ports a local proxy must not
    take.
    """
    kept_forwards, _fwd_warnings = forwards_mod.prepare(list(forwards), core or _core(),
                                                        exits_cfg)
    taken = localproxies.taken_ports(core or _core(), exits_cfg,
                                     [f.port for f in kept_forwards])
    proxies, dropped = _prepare(items, taken)
    r = settings.DEFAULTS["routing"]
    logged: list[str] = list(dropped)  # prepare's warnings come first
    real = render.logger.warning
    render.logger.warning = lambda fmt, *a, **k: logged.append(fmt % a if a else fmt)
    try:
        text = render.build_text(
            profile=profile, iface_alias="eth0", template_path=TEMPLATE,
            routing_rules=routing.build_rules(r),
            domain_strategy=routing.domain_strategy_for(r),
            stats=True, dns_cfg=settings.DEFAULTS["dns"], server_ip="203.0.113.7",
            core_cfg=core or _core(), local_proxies=proxies,
            forwards=kept_forwards, exits_cfg=exits_cfg, **kw)
    finally:
        render.logger.warning = real
    return json.loads(text), logged, logged  # (config, warnings, warnings)


def _no_shared_inbound(out: dict) -> None:
    """Xray opened two inbounds on one
    127.0.0.1 port and the system shared connections between them, so the same
    port answered through two different servers."""
    seen: dict[tuple, str] = {}
    for inbound in out["inbounds"]:
        key = (inbound.get("listen"), inbound.get("port"))
        assert key not in seen, f"{key} is used by {seen[key]} and {inbound['tag']}"
        seen[key] = inbound["tag"]


# -- off means untouched ---------------------------------------------------------
def test_off_by_default():
    assert settings.DEFAULTS["local_proxies"] == []
    assert _prepare([]) == ([], [])


def test_off_renders_main_branch_golden_configs_byte_for_byte():
    from tests.test_golden_main import _profiles, _variants
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["configs"]
    for pname, profile in _profiles().items():
        for vname, v in _variants().items():
            text = render.build_text(
                profile=profile, iface_alias="eth0", template_path=TEMPLATE,
                routing_rules=routing.build_rules(v["routing"]),
                domain_strategy=routing.domain_strategy_for(v["routing"]),
                stats=v["stats"], include_tun=v["include_tun"], log_level="warning",
                dns_cfg=v["dns"], tun_mtu=1420, server_ip="203.0.113.7",
                core_cfg=v["core"], local_proxies=[])
            assert text == golden[f"{pname}/{vname}"], f"{pname}/{vname}"


# -- prepare ---------------------------------------------------------------------
def test_one_port_one_server_per_item():
    proxies, warnings = _prepare([{"port": 10820, "profile_uid": "de1"}])
    assert warnings == []
    assert [(p.port, p.profile.uid) for p in proxies] == [(10820, "de1")]


@pytest.mark.parametrize("item,reason", [
    ("not a dict", "not a local proxy"),
    ({"port": 80, "profile_uid": "de1"}, "between 1024 and 65535"),
    ({"port": "10820", "profile_uid": "de1"}, "between 1024 and 65535"),
    ({"port": True, "profile_uid": "de1"}, "between 1024 and 65535"),
    ({"port": 65536, "profile_uid": "de1"}, "between 1024 and 65535"),
    ({"port": 10820}, "choose the server this port belongs to"),
    ({"port": 10820, "profile_uid": "gone"}, "no longer exists"),
])
def test_a_bad_item_drops_itself_only(item, reason):
    proxies, warnings = _prepare([{"port": 10821, "profile_uid": "de1"}, item,
                                  {"port": 10822, "profile_uid": "pl1"}])
    assert [p.port for p in proxies] == [10821, 10822]
    assert len(warnings) == 1 and reason in warnings[0]


def test_a_busy_port_drops_only_that_item(monkeypatch):
    monkeypatch.undo()  # the real bind test
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        taken = busy.getsockname()[1]
        monkeypatch.setattr(exits, "port_is_free",
                            lambda port: port != taken)
        proxies, warnings = _prepare([{"port": taken, "profile_uid": "de1"},
                                      {"port": taken + 1, "profile_uid": "de1"}])
    assert [p.port for p in proxies] == [taken + 1]
    assert f"port {taken} is in use" in warnings[0]


def test_a_deleted_server_drops_only_that_item():
    proxies, warnings = _prepare([{"port": 10820, "profile_uid": "gone"},
                                  {"port": 10821, "profile_uid": "de1"}])
    assert [p.profile.uid for p in proxies] == ["de1"]
    assert "no longer exists" in warnings[0]


def test_the_ports_already_spoken_for_are_collided_with_both_ways():
    core = _core()
    core["socks_port"] = 10821
    taken = localproxies.taken_ports(core, {"enabled": True, "port": 10822},
                                     [10823])
    assert {53, 10085, 10821, 10822, 10823} <= taken
    proxies, warnings = _prepare([{"port": 10821, "profile_uid": "de1"},
                                  {"port": 10822, "profile_uid": "de1"},
                                  {"port": 10823, "profile_uid": "de1"},
                                  {"port": 10824, "profile_uid": "de1"}], taken)
    assert [p.port for p in proxies] == [10824]
    assert len(warnings) == 3


def test_two_proxies_on_one_port_drop_the_later_one():
    proxies, warnings = _prepare([{"port": 10820, "profile_uid": "de1"},
                                  {"port": 10820, "profile_uid": "pl1"}])
    assert [p.port for p in proxies] == [10820]
    assert "already used by sushTun" in warnings[0]


def test_first_free_port_starts_at_the_first_one():
    assert localproxies.first_free_port(set()) == localproxies.FIRST_PORT
    assert localproxies.first_free_port({10820, 10821}) == 10822


def test_the_urls_are_loopback_only():
    assert localproxies.socks_url(10820) == "socks5://127.0.0.1:10820"
    assert localproxies.http_url(10820) == "http://127.0.0.1:10820"


# -- apply / render ---------------------------------------------------------------
def test_the_inbound_is_loopback_and_speaks_both():
    out, _dropped, logged = _render(items=[{"port": 10820, "profile_uid": "de1"}])
    inbound = next(i for i in out["inbounds"] if i["tag"] == "local-proxy-10820")
    assert logged == []
    assert inbound["listen"] == "127.0.0.1" and inbound["port"] == 10820
    # One inbound, both protocols: a SOCKS inbound hands anything that is not
    # SOCKS4/5 to Xray's own built-in HTTP proxy.
    assert inbound["protocol"] == "socks"
    assert inbound["settings"] == {"auth": "noauth", "udp": True}
    assert sum(1 for i in out["inbounds"] if i.get("port") == 10820) == 1


def test_no_two_inbounds_ever_share_a_port():
    out, _dropped, _logged = _render(items=[{"port": 10820, "profile_uid": "de1"},
                                             {"port": 10821, "profile_uid": "pl1"}])
    _no_shared_inbound(out)


# -- Every port is passed, in both directions -------------------------------
def _ports_of(out: dict) -> list[int]:
    return [i["port"] for i in out["inbounds"] if i["tag"].startswith("local-proxy")]


def test_the_socks_port_is_not_given_to_a_local_proxy():
    core = _core()
    core["socks_port"] = 10820  # a local proxy would land here by default
    out, _dropped, logged = _render(
        items=[{"port": 10820, "profile_uid": "de1"}], core=core)
    assert _ports_of(out) == []
    assert len(logged) == 1 and "port 10820 is already used by sushTun" in logged[0]
    _no_shared_inbound(out)


def test_the_stats_port_is_not_given_to_a_local_proxy():
    # 10085 is the stats API's own inbound; a local proxy may not share it.
    out, _dropped, _logged = _render(items=[{"port": 10085, "profile_uid": "de1"}])
    assert _ports_of(out) == []
    _no_shared_inbound(out)


def test_the_dns_port_is_not_given_to_a_local_proxy():
    # 53 is below the range a local proxy may use, so it never reaches Xray.
    out, _dropped, logged = _render(items=[{"port": 53, "profile_uid": "de1"}])
    assert _ports_of(out) == []
    assert "between 1024 and 65535" in logged[0]


def test_the_multi_exit_port_is_not_given_to_a_local_proxy():
    exits_cfg = {"enabled": True, "port": 10820, "password": "pw",
                 "items": [{"user": "de", "profile_uid": "de1"}]}
    out, _dropped, logged = _render(
        items=[{"port": 10820, "profile_uid": "de1"},
               {"port": 10821, "profile_uid": "de1"}], exits_cfg=exits_cfg)
    assert [i["port"] for i in out["inbounds"]
            if i["tag"].startswith("local-proxy")] == [10821]
    assert "already used by sushTun" in logged[0]


def test_a_kept_forward_s_port_is_not_given_to_a_local_proxy():
    forward = {"port": 10820, "target": "10.8.0.5:22", "via": "proxy", "network": "tcp",
               "enabled": True}
    out, _dropped, logged = _render(
        items=[{"port": 10820, "profile_uid": "de1"},
               {"port": 10821, "profile_uid": "de1"}], forwards=[forward])
    assert [i["port"] for i in out["inbounds"]
            if i["tag"].startswith("local-proxy")] == [10821]
    assert "already used by sushTun" in logged[0]
    _no_shared_inbound(out)


def test_a_dropped_forward_s_port_is_free_for_a_local_proxy():
    # A forward whose target is unparseable is dropped, so its port is free.
    bad = {"port": 10820, "target": "no-port", "via": "proxy", "network": "tcp",
           "enabled": True}
    out, _dropped, _logged = _render(items=[{"port": 10820, "profile_uid": "de1"}],
                                     forwards=[bad])
    assert [i["port"] for i in out["inbounds"]
            if i["tag"].startswith("local-proxy")] == [10820]


def test_a_local_proxy_s_port_is_refused_by_a_forward_and_by_the_socks_port(qapp):
    """The other direction: Settings must refuse a port a local proxy holds."""
    from xrayui.ui.settings_window import _ForwardsPage, _LocalProxyPage

    core = _core()
    # A forward that would land on the local proxy's own port.
    forwards_page = _ForwardsPage([{**SSH, "port": 10820}], core,
                                  settings.DEFAULTS["exits"])
    why = forwards_page.problem(proxy_ports=[10820])
    assert why is not None and "10820" in why
    # And the SOCKS port, moved onto one a local proxy holds, is refused too.
    socks_page = _LocalProxyPage(core)
    socks_page.socks_port.setValue(10820)
    why = socks_page.problem(proxy_ports=[10820])
    assert why is not None and "10820" in why


def test_a_switched_off_local_proxy_holds_no_port():
    proxies, warnings = localproxies.prepare(
        [{"port": 10820, "profile_uid": "de1", "enabled": False},
         {"port": 10821, "profile_uid": "de1", "enabled": True}],
        PROFILES.get, localproxies.taken_ports(_core(), None))
    assert [p.port for p in proxies] == [10821]
    assert warnings == []


def test_the_rule_goes_before_every_user_rule():
    out, _dropped, _logged = _render(items=[{"port": 10820, "profile_uid": "de1"}])
    rules = out["routing"]["rules"]
    mine = [i for i, r in enumerate(rules) if r.get("inboundTag") == ["local-proxy-10820"]]
    first_user = next(i for i, r in enumerate(rules) if "inboundTag" not in r)
    assert mine and max(mine) < first_user
    rule = rules[mine[0]]
    assert rule["type"] == "field" and rule["outboundTag"] == "local-de1"


def test_the_extra_server_gets_its_own_outbound_bound_to_the_interface():
    out, _dropped, _logged = _render(items=[{"port": 10820, "profile_uid": "de1"}])
    ob = next(o for o in out["outbounds"] if o["tag"] == "local-de1")
    assert ob["streamSettings"]["sockopt"]["interface"] == "eth0"


def test_the_live_server_reuses_its_own_outbound():
    out, _dropped, logged = _render(profile=DE,
                                     items=[{"port": 10820, "profile_uid": "de1"}])
    assert logged == []
    assert [o["tag"] for o in out["outbounds"]].count("local-de1") == 0
    rule = next(r for r in out["routing"]["rules"]
                if r.get("inboundTag") == ["local-proxy-10820"])
    assert rule["outboundTag"] == "proxy"


def test_core_options_apply_to_the_extra_like_the_main_server():
    core = _core()
    core["fragment"]["enabled"] = True
    core["mux"]["enabled"] = True
    core["default_fp"] = "chrome"
    out, _dropped, _logged = _render(
        items=[{"port": 10820, "profile_uid": "de1"}], core=core)
    ob = next(o for o in out["outbounds"] if o["tag"] == "local-de1")
    # REALITY carries its fingerprint under realitySettings; mux is not
    # eligible for vless with a flow, so it is the fingerprint and the
    # fragment that must reach the extra exactly as they reach the main one.
    assert ob["streamSettings"]["realitySettings"]["fingerprint"] == "chrome"
    assert ob["streamSettings"]["finalmask"]["tcp"][0]["type"] == "fragment"


# -- the two cores -----------------------------------------------------------------
def test_an_extra_that_needs_the_legacy_core_is_dropped_with_a_reason():
    out, _dropped, warnings = _render(
        items=[{"port": 10820, "profile_uid": "pl1"},
               {"port": 10821, "profile_uid": "de1"}])
    assert [o["tag"] for o in out["outbounds"]].count("local-pl1") == 0
    assert "local-de1" in [o["tag"] for o in out["outbounds"]]
    assert len(warnings) == 1
    assert "has no encryption" in warnings[0]
    assert "newer Xray" in warnings[0]


def test_a_plaintext_main_server_keeps_the_extras_that_work_there():
    out, _dropped, logged = _render(profile=PLAIN,
                                     items=[{"port": 10820, "profile_uid": "de1"}])
    assert logged == []
    assert "local-de1" in [o["tag"] for o in out["outbounds"]]


def test_a_masque_extra_goes_when_the_older_core_runs_the_connection(tmp_path, monkeypatch):
    old_core = tmp_path / "old-xray"
    old_core.write_text("")
    monkeypatch.setattr(paths, "legacy_xray_exe", lambda: old_core)
    out, _dropped, warnings = _render(profile=PLAIN,
                                       items=[{"port": 10820, "profile_uid": "mq1"}])
    assert [o["tag"] for o in out["outbounds"]].count("local-mq1") == 0
    assert len(warnings) == 1 and "MASQUE" in warnings[0]


def test_a_masque_extra_survives_on_the_new_core():
    out, _dropped, logged = _render(items=[{"port": 10820, "profile_uid": "mq1"}])
    assert logged == []
    assert "local-mq1" in [o["tag"] for o in out["outbounds"]]


# -- the real cores ------------------------------------------------------------------
def test_xray_test_accepts_the_local_proxy_config(tmp_path, monkeypatch):
    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    out, _dropped, _logged = _render(
        items=[{"port": 10820, "profile_uid": "de1"},
               {"port": 10821, "profile_uid": "main"}], include_tun=False)
    text = json.dumps(out)
    assert '"tag": "local-proxy-10820"' in text
    assert xraycheck.check_config(text) is None


def test_connection_logs_the_warnings_and_keeps_going(monkeypatch):
    monkeypatch.setattr(connection.ProfileStore, "get",
                        lambda self, uid: PROFILES.get(uid))
    steps: list[str] = []
    conn = connection.Connection(on_step=steps.append)
    assert conn._local_proxies({"local_proxies": [{"port": 10820}]}) == []
    assert steps and steps[0].startswith("WARNING: Local proxy skipped")


# -- The connect path passes every port -------------------------------------
def test_the_connect_path_passes_every_port_it_must_not_collide_with(monkeypatch):
    """`_local_proxies` used to call prepare() with no `taken`, so a local
    proxy on the SOCKS port rendered two inbounds on 127.0.0.1:10808 and the
    system shared connections between them."""
    monkeypatch.setattr(connection.ProfileStore, "get",
                        lambda self, uid: PROFILES.get(uid))
    seen: dict = {}
    real = localproxies.prepare

    def spy(items, get_profile, taken=None):
        seen["taken"] = taken
        return real(items, get_profile, taken)

    monkeypatch.setattr(localproxies, "prepare", spy)
    cfgs = {"core": {"socks_port": 10821},
            "exits": {"enabled": True, "port": 10822, "password": "pw",
                      "items": [{"user": "de", "profile_uid": "de1"}]},
            "local_proxies": [{"port": 10820, "profile_uid": "de1", "enabled": True}]}
    conn = connection.Connection(on_step=lambda _m: None)
    # The forwards the config really keeps are what their ports come from; the
    # SOCKS port moved onto 10821, so 10808 is free and not in the set.
    kept_forwards, _warnings = forwards_mod.prepare([dict(SSH)], cfgs["core"],
                                                    cfgs["exits"])
    kept = conn._local_proxies(cfgs, kept_forwards)
    assert [p.port for p in kept] == [10820]
    assert {10085, 53, 10821, 10822, 2222} <= seen["taken"]
    assert 10808 not in seen["taken"]


# -- A port taken between the check and the start ----------------------------
class _FakeXray:
    def __init__(self, deaths=1):
        self.starts: list = []
        self._deaths = deaths
        self._alive = False

    def start(self, cfg):
        self.starts.append(cfg)
        self._alive = len(self.starts) > self._deaths

    def is_running(self):
        return self._alive


def _conn(monkeypatch, tmp_path, last_line, deaths=1):
    monkeypatch.setattr(connection, "_last_log_line", lambda: last_line)
    monkeypatch.setattr(connection.time, "sleep", lambda _s: None)
    conn = connection.Connection(on_step=lambda _m: None)
    conn.xray = _FakeXray(deaths=deaths)
    return conn


def test_a_local_proxy_port_taken_late_starts_without_it_but_with_the_sites(
        monkeypatch, tmp_path):
    conn = _conn(monkeypatch, tmp_path,
                 "failed to listen TCP on 10820 > bind: address already in use")
    starts: list = []
    monkeypatch.setattr(conn, "_start_xray",
                        lambda cfg, _ip: starts.append(cfg))
    built: list = []

    def build(exits, forwards, proxies=(), routes=()):
        built.append((exits, forwards, proxies, routes))
        return f"cfg-{len(built)}"

    route = siteroutes.SiteRoute(DE, ["domain:a.example"])
    conn._retry_without_extras(build, [], [], "203.0.113.10",
                               proxies=[localproxies.LocalProxy(10820, DE)],
                               routes=[route])
    # One rebuild, without the local proxy; the site routes need no port of
    # their own, so they survive it.
    assert starts == ["cfg-1"]
    assert len(built) == 1
    assert built[0][2] == () and built[0][3] == [route]


def test_a_healthy_start_with_only_local_proxies_is_not_touched(monkeypatch, tmp_path):
    conn = _conn(monkeypatch, tmp_path, "")
    conn.xray = _FakeXray(deaths=0)
    conn.xray.start("cfg-0")
    built: list = []
    conn._retry_without_extras(lambda e, f, p=(), r=(): built.append((p, r)) or "cfg",
                               [], [], "203.0.113.10",
                               proxies=[localproxies.LocalProxy(10820, DE)])
    assert built == [] and conn.xray.starts == ["cfg-0"]
