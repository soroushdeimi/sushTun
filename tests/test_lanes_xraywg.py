"""The WireGuard lane inside Xray: one outbound and one routing rule.

No new interface, no driver, no `wg` tool -- Xray already has a WireGuard
outbound and our TUN already receives the traffic. So a lane is an extra
outbound plus a rule that sends its ranges to it.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from xrayui.core import connection, render, routing
from xrayui.core.lanes import assemble, machine, store, wgconf, xraywg
from xrayui.core.profiles import Profile

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"

PRIV = base64.b64encode(bytes(range(32))).decode()
PUB = base64.b64encode(bytes(range(32, 64))).decode()
PSK = base64.b64encode(bytes(range(64, 96))).decode()

CONF = f"""[Interface]
PrivateKey = {PRIV}
Address = 10.13.0.2/32
DNS = 1.1.1.1
MTU = 1420

[Peer]
PublicKey = {PUB}
PresharedKey = {PSK}
Endpoint = 203.0.113.10:51820
AllowedIPs = 10.10.0.0/16
PersistentKeepalive = 25
"""

TWO_PEERS = f"""[Interface]
PrivateKey = {PRIV}
Address = 10.13.0.2/32

[Peer]
PublicKey = {PUB}
Endpoint = 203.0.113.10:51820
AllowedIPs = 10.10.0.0/16
PersistentKeepalive = 25

[Peer]
PublicKey = {base64.b64encode(bytes(range(96, 128))).decode()}
Endpoint = 203.0.113.11:51821
AllowedIPs = 192.168.50.0/24
"""


def record(**kw):
    kw.setdefault("kind", "wireguard")
    kw.setdefault("name", "Office")
    kw.setdefault("file", "/tmp/office.conf")
    kw.setdefault("wants", ["10.10.0.0/16"])
    kw.setdefault("server_ip", "203.0.113.10")
    return store.LaneRecord(**kw)


def conf_of(text, name=""):
    """A record whose stored profile is the parsed form of `text`."""
    return store.LaneRecord(profile={"conf": text, "name": name})


def profile_of(text, **kw):
    rec = record(**kw)
    rec.profile = {"conf": text}
    return rec


def profile():
    return Profile(protocol="vless", address="a.example", port=443,
                   id="11111111-1111-1111-1111-111111111111")


def render_text(lanes, routing_rules=None, iface="eth0", **kw):
    # include_tun=False by default: the tun inbound names the device
    # "xray0", which macOS refuses as an interface, and xraycheck runs the
    # real binary. The lane's own outbound is what these tests are about.
    kw.setdefault("include_tun", False)
    return render.build_text(profile(), iface, template_path=TEMPLATE,
                             routing_rules=(routing.build_rules({})
                                            if routing_rules is None
                                            else routing_rules),
                             domain_strategy="IPIfNonMatch",
                             lanes=lanes, **kw)


def cfg_of(text):
    return json.loads(text)


def outbounds(text):
    return {o["tag"]: o for o in cfg_of(text)["outbounds"]}


def rules(text):
    return cfg_of(text)["routing"]["rules"]


def prepare(records, lan=(), foreign=(), server_ips=(), resolve=None):
    """The WireGuard lanes of these records, built the way the connection
    builds them: one planner call for every lane of both kinds, in assemble."""
    out = assemble.assemble(list(records), machine.MachineInput(list(lan),
                                                                list(foreign)),
                            list(server_ips), resolve)
    return out.wg, out.warnings


# --- prepare ---------------------------------------------------------------
def test_prepare_builds_one_lane_from_an_enabled_record():
    # 10.0.0.0/8 is the LAN, and the record does not ask for it, so the lane
    # is refused; with no LAN subnets it runs. Nothing is wrong with it, so
    # there is no warning -- the DNS note is on the lane, not the log.
    lane, warnings = prepare([profile_of(CONF)])
    assert len(lane) == 1
    assert warnings == []
    assert lane[0].tag == f"lane-{lane[0].uid}"


def test_an_inactive_record_is_skipped():
    lane, warnings = prepare([profile_of(CONF, enabled=False)])
    assert lane == []
    assert warnings == []


def test_an_empty_record_list_gives_no_lanes():
    assert prepare([]) == ([], [])


def test_a_lane_needs_a_peer_endpoint():
    lane, warnings = prepare([profile_of("[Interface]\n")])
    assert lane == []
    assert warnings


def test_a_full_lane_is_refused():
    lane, warnings = prepare([profile_of(CONF, mode="full")])
    assert lane == []
    assert any("main server" in w for w in warnings)


def test_a_dns_line_is_ignored_with_a_note_on_the_record():
    lane, warnings = prepare([profile_of(CONF)])
    assert lane
    # Not a warning on every connect: a note on the record, for the UI.
    assert not any("DNS" in w for w in warnings)
    assert any("DNS" in note for note in lane[0].notes)


def test_a_bad_endpoint_drops_the_lane():
    conf = CONF.replace("Endpoint = 203.0.113.10:51820", "Endpoint = nope::1")
    lane, warnings = prepare([profile_of(conf)],
                                    resolve=lambda _h: (_ for _ in ()).throw(OSError))
    assert lane == []
    assert any("resolve" in w.lower() for w in warnings)


def test_a_literal_endpoint_never_calls_the_resolver():
    # 203.0.113.10 is written in the .conf, so the resolver is not asked.
    calls: list[str] = []
    lane, _w = prepare([profile_of(CONF)], resolve=lambda h: calls.append(h) or "1.2.3.4")
    assert calls == []
    assert lane[0].endpoints == {0: "203.0.113.10"}


def test_a_name_endpoint_goes_through_the_resolver():
    conf = CONF.replace("Endpoint = 203.0.113.10:51820",
                        "Endpoint = wg.example:51820")
    lane, _w = prepare([profile_of(conf)],
                              resolve=lambda _h: "203.0.113.99")
    assert lane[0].endpoints == {0: "203.0.113.99"}


def test_prepare_never_raises():
    lane, warnings = prepare([record(file="/nope.conf")])
    assert lane == []
    assert isinstance(warnings, list)


def test_a_problem_concerning_the_lane_runs_without_that_prefix():
    # 10.10.0.0/16 is on the LAN and the lane did not ask for it.
    lane, warnings = prepare([profile_of(CONF, wants=["10.10.0.0/16"],
                                                allow_lan=False)],
                                    lan=["10.0.0.0/8"])
    assert lane == []
    assert warnings


def test_a_lane_that_asks_for_the_lan_keeps_it():
    lane, warnings = prepare([profile_of(CONF, wants=["10.10.0.0/16"],
                                                allow_lan=True)],
                                    lan=["10.0.0.0/8"])
    assert len(lane) == 1
    assert lane[0].routes == ["10.10.0.0/16"]
    # The only warning is the DNS note: the .conf has a DNS line.
    assert all("DNS" in w for w in warnings)


# --- apply ------------------------------------------------------------------
def test_apply_adds_one_outbound_and_one_rule():
    lanes, _w = prepare([profile_of(CONF)])
    text = render_text(lanes)
    tag = lanes[0].tag
    assert tag in outbounds(text)
    assert any(r.get("outboundTag") == tag for r in rules(text))


def test_the_outbound_is_wireguard_with_every_peer():
    lanes, _w = prepare([profile_of(TWO_PEERS)])
    text = render_text(lanes)
    out = outbounds(text)[lanes[0].tag]
    assert out["protocol"] == "wireguard"
    settings = out["settings"]
    assert settings["noKernelTun"] is True
    assert len(settings["peers"]) == 2
    assert settings["peers"][0]["allowedIPs"] == ["10.10.0.0/16"]
    assert settings["peers"][1]["allowedIPs"] == ["192.168.50.0/24"]
    # TWO_PEERS has no preshared key; CONF does.
    assert "preSharedKey" not in settings["peers"][0]


def test_the_outbound_is_bound_to_the_uplink():
    # The placeholder is substituted by render._apply_iface_alias, so the
    # rendered config carries the live interface alias.
    lanes, _w = prepare([profile_of(CONF)])
    out = outbounds(render_text(lanes))[lanes[0].tag]
    assert out["streamSettings"]["sockopt"]["interface"] == "eth0"
    # And before substitution it is the placeholder every other direct-
    # dialling outbound uses.
    raw = xraywg.outbound("lane-x", wgconf.parse(CONF), {0: "203.0.113.10"})
    assert raw["streamSettings"]["sockopt"]["interface"] == "__IFACE__"


def test_the_rule_matches_on_ip():
    lanes, _w = prepare([profile_of(CONF)])
    text = render_text(lanes)
    rule = next(r for r in rules(text) if r.get("outboundTag") == lanes[0].tag)
    assert rule["ip"] == ["10.10.0.0/16"]
    assert rule["type"] == "field"


def test_no_lanes_leaves_the_config_byte_identical():
    plain = render.build_text(profile(), "eth0", template_path=TEMPLATE,
                              routing_rules=routing.build_rules({}),
                              domain_strategy="IPIfNonMatch",
                              include_tun=False)
    assert render_text([]) == plain


def test_the_golden_files_still_match():
    # An inactive or empty lane list must not change one byte.
    from test_golden_main import cases
    golden = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "golden_main.json")
        .read_text(encoding="utf-8"))["configs"]
    for name, text in cases().items():
        assert text == golden[name], f"{name} differs"


# --- rule order -------------------------------------------------------------
def test_the_lane_rule_comes_before_the_users():
    lanes, _w = prepare([profile_of(CONF)])
    user = {"type": "field", "ip": ["geoip:private"], "outboundTag": "direct"}
    text = render_text(lanes, routing_rules=[user])
    order = [r.get("outboundTag") for r in rules(text) if r.get("outboundTag")]
    assert order.index(lanes[0].tag) < order.index("direct")


def test_the_lane_rule_comes_after_the_dns_rules():
    lanes, _w = prepare([profile_of(CONF)])
    text = render_text(lanes)
    order = [r.get("outboundTag") for r in rules(text)]
    assert order.index(lanes[0].tag) > order.index("dns-out")


def test_longer_prefixes_come_first_between_two_lanes():
    first = profile_of(CONF, name="A", uid="aaa", wants=["10.0.0.0/8"])
    second = profile_of(CONF, name="B", uid="bbb", wants=["10.1.0.0/16"])
    lanes, _w = prepare([first, second])
    text = render_text(lanes)
    tags = [r["outboundTag"] for r in rules(text)
            if "ip" in r and r["outboundTag"].startswith("lane-")]
    assert tags == [lanes[1].tag, lanes[0].tag]


# --- keys and secrets -------------------------------------------------------
def test_the_keys_stay_out_of_every_warning():
    lane, warnings = prepare([profile_of(CONF)])
    for warning in warnings:
        assert PRIV not in warning
        assert PSK not in warning
        assert PUB not in warning


def test_the_keys_never_appear_in_the_repr():
    lane, _w = prepare([profile_of(CONF)])
    assert PRIV not in repr(lane[0])
    assert PSK not in repr(lane[0])


def test_the_keys_never_appear_in_an_exception_text():
    # A .conf with no peer at all: the one thing that must raise.
    with pytest.raises(ValueError) as exc:
        xraywg.outbound({"tag": "lane-x"}, wgconf.parse("[Interface]\n"), "lane-x")
    assert PRIV not in str(exc.value)
    assert PSK not in str(exc.value)


def test_the_outbound_is_tagged_and_built():
    conf = wgconf.parse(CONF)
    out = xraywg.outbound("lane-x", conf, {0: "203.0.113.10"})
    assert out["tag"] == "lane-x"
    assert out["protocol"] == "wireguard"


# --- the rendered config is valid ------------------------------------------
def _skip_if_no_binary():
    from xrayui import paths

    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")


def test_the_rendered_config_passes_xray_test(tmp_path, monkeypatch):
    _skip_if_no_binary()
    from xrayui.core import xraycheck

    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    lanes, _w = prepare([profile_of(CONF)])
    # "utun9": macOS only accepts a utunN interface name, and the real binary
    # is what checks it.
    text = render_text(lanes, iface="utun9")
    assert xraycheck.check_config(text) is None


def test_the_lane_never_decides_which_core_runs(tmp_path, monkeypatch):
    _skip_if_no_binary()
    from xrayui.core import xraycheck, xraycore

    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    lanes, _w = prepare([profile_of(CONF)])
    text = render_text(lanes, iface="utun9")
    path = tmp_path / "c.json"
    path.write_text(text, encoding="utf-8")
    # The same core the config without lanes would use: the lane adds an
    # outbound, it does not choose.
    without = render_text([], iface="utun9")
    path.write_text(without, encoding="utf-8")
    plain_core = xraycore.binary_for_file(path)
    path.write_text(text, encoding="utf-8")
    assert xraycore.binary_for_file(path) == plain_core
    assert xraycheck.check_config(text) is None


# --- the connection hook ----------------------------------------------------
def _connection(monkeypatch, records, lan=(), foreign=()):
    from xrayui.core import connection
    from xrayui.core.lanes import ovpnrun

    monkeypatch.setattr(connection.store_mod.LaneStore, "list",
                        lambda self: list(records))
    # An OpenVPN lane needs a binary and a machine; neither is touched here.
    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: "/usr/sbin/openvpn")
    monkeypatch.setattr(ovpnrun, "_MACHINE", FakeMachine())
    monkeypatch.setattr(connection.machine_mod, "lanes_input",
                        lambda: machine.MachineInput(list(lan), list(foreign)))
    conn = connection.Connection.__new__(connection.Connection)
    logged: list[str] = []
    conn._log = logged.append
    return conn, logged


def test_connection_builds_lanes_and_passes_them(monkeypatch):
    rec = profile_of(CONF)
    conn, _logged = _connection(monkeypatch, [rec])
    lanes = conn._lanes({}, None)
    assert len(lanes.wg) == 1
    assert lanes.wg[0].routes == ["10.10.0.0/16"]


def test_connection_swallows_a_bad_lane_store(monkeypatch):
    from xrayui.core import connection

    def boom(self):
        raise OSError("no file")

    monkeypatch.setattr(connection.store_mod.LaneStore, "list", boom)
    conn = connection.Connection.__new__(connection.Connection)
    logged: list[str] = []
    conn._log = logged.append
    assert conn._lanes({}, None).wg == []
    assert any("WARNING" in line for line in logged)


def test_a_record_with_no_stored_profile_drops_its_lane(monkeypatch):
    # The record stores the parsed profile; one with none has nothing to run.
    rec = store.LaneRecord(kind="wireguard", name="Office",
                           wants=["10.10.0.0/16"])
    conn, logged = _connection(monkeypatch, [rec])
    assert conn._lanes({}, None).wg == []
    assert any("Office" in line for line in logged)


def test_the_endpoint_is_added_to_the_firewall_and_ai_lock_ips():
    # The endpoint is resolved in prepare(); connection passes the resolved
    # addresses to the firewall and the AI lock through the same list. What
    # this checks is that prepare() keeps it on the lane, which is what the
    # firewall allow-list is built from.
    lane, _w = prepare([profile_of(CONF, server_ip="")])
    assert lane[0].endpoints == {0: "203.0.113.10"}


# --- The machine's real LAN, and another VPN's routes -----------
def test_a_lane_range_off_the_machine_lan_runs():
    # The machine is on 192.168.1.0/24; the lane wants 192.168.50.0/24, which
    # is NOT the LAN, so it runs. This is the case the feature exists for.
    lane, warnings = prepare([profile_of(CONF.replace(
        "AllowedIPs = 10.10.0.0/16", "AllowedIPs = 192.168.50.0/24"),
        wants=["192.168.50.0/24"])], lan=["192.168.1.0/24"])
    assert len(lane) == 1
    assert lane[0].routes == ["192.168.50.0/24"]
    # The .conf has a DNS line, so the one warning is the note about it.
    assert all("DNS" in w for w in warnings)


def test_a_lane_range_on_the_machine_lan_is_refused_with_a_reason():
    # The machine is on 192.168.1.0/24 and the lane wants exactly that.
    lane, warnings = prepare([profile_of(CONF.replace(
        "AllowedIPs = 10.10.0.0/16", "AllowedIPs = 192.168.1.0/24"),
        wants=["192.168.1.0/24"])], lan=["192.168.1.0/24"])
    assert lane == []
    assert any("192.168.1.0/24" in w for w in warnings)


def test_another_vpns_route_is_refused_with_its_name():
    lane, warnings = prepare(
        [profile_of(CONF.replace("AllowedIPs = 10.10.0.0/16",
                                 "AllowedIPs = 10.20.0.0/16"),
                    wants=["10.20.0.0/16"])],
        foreign=[("10.20.0.0/16", "tun0")])
    assert lane == []
    # The plan names the device that owns the route; _one reports it.
    assert any("tun0" in w for w in warnings)


def test_the_machine_input_reaches_assemble(monkeypatch):
    # connection._lanes passes what machine.lanes_input() reads.
    from xrayui.core import connection

    rec = profile_of(CONF)
    seen: dict = {}

    def fake_assemble(records, machine_input, server_ips, resolve=None):
        seen["lan"] = machine_input.lan_subnets
        seen["ips"] = server_ips
        seen["foreign"] = machine_input.foreign_routes
        return assemble.Assembled()

    monkeypatch.setattr(connection.machine_mod, "lanes_input",
                        lambda: machine.MachineInput(["192.168.1.0/24"],
                                                     [("10.20.0.0/16", "tun0")]))
    monkeypatch.setattr(assemble, "assemble", fake_assemble)
    conn, _logged = _connection(monkeypatch, [rec],
                                lan=["192.168.1.0/24"],
                                foreign=[("10.20.0.0/16", "tun0")])
    conn._lanes({}, None)
    assert seen["lan"] == ["192.168.1.0/24"]
    assert seen["foreign"] == [("10.20.0.0/16", "tun0")]


# --- Each lane from its own profile -----------------------------
OTHER = f"""[Interface]
PrivateKey = {base64.b64encode(bytes(range(96, 128))).decode()}
Address = 10.14.0.2/32

[Peer]
PublicKey = {base64.b64encode(bytes(range(128, 160))).decode()}
Endpoint = 203.0.113.20:51820
AllowedIPs = 172.20.0.0/16
"""


def test_two_records_get_two_outbounds_of_their_own():
    first = profile_of(CONF, name="Office", uid="aaa",
                       wants=["10.10.0.0/16"], server_ip="203.0.113.10")
    second = profile_of(OTHER, name="Home", uid="bbb",
                        wants=["172.20.0.0/16"], server_ip="203.0.113.20")
    lanes, warnings = prepare([first, second])
    assert len(lanes) == 2
    text = render_text(lanes)
    first_out = outbounds(text)[lanes[0].tag]
    second_out = outbounds(text)[lanes[1].tag]
    # Different keys, different endpoints: one company's ranges do not go
    # through another company's tunnel.
    assert first_out["settings"]["secretKey"] != second_out["settings"]["secretKey"]
    assert first_out["settings"]["peers"][0]["endpoint"] == "203.0.113.10:51820"
    assert second_out["settings"]["peers"][0]["endpoint"] == "203.0.113.20:51820"
    assert first_out["settings"]["peers"][0]["allowedIPs"] == ["10.10.0.0/16"]
    assert second_out["settings"]["peers"][0]["allowedIPs"] == ["172.20.0.0/16"]
    assert first_out["settings"]["address"] == ["10.13.0.2/32"]
    assert second_out["settings"]["address"] == ["10.14.0.2/32"]


def test_prepare_never_reads_the_users_file():
    # The record names a file that is not there; the stored profile is what
    # runs, so the lane still works.
    rec = profile_of(CONF)
    rec.file = "/nope/gone.conf"
    lanes, warnings = prepare([rec])
    assert len(lanes) == 1
    assert all("DNS" in w for w in warnings)


# --- A peer without an endpoint is dropped ----------------------
NO_ENDPOINT = f"""[Interface]
PrivateKey = {PRIV}
Address = 10.13.0.2/32

[Peer]
PublicKey = {PUB}
Endpoint = 203.0.113.10:51820
AllowedIPs = 10.10.0.0/16

[Peer]
PublicKey = {base64.b64encode(bytes(range(96, 128))).decode()}
AllowedIPs = 192.168.50.0/24
"""


def test_a_peer_without_an_endpoint_is_dropped_with_its_ranges():
    conf = wgconf.parse(NO_ENDPOINT)
    out = xraywg.outbound("lane-x", conf, {0: "203.0.113.10"})
    assert len(out["settings"]["peers"]) == 1
    assert out["settings"]["peers"][0]["allowedIPs"] == ["10.10.0.0/16"]


def test_a_peer_without_an_endpoint_gets_a_note_on_the_record():
    rec = profile_of(NO_ENDPOINT, wants=["10.10.0.0/16", "192.168.50.0/24"])
    lanes, warnings = prepare([rec])
    assert len(lanes) == 1
    # The lane runs with the peer that has an endpoint; the other is named,
    # and the note says what is missing.
    assert any("has no endpoint" in note for note in lanes[0].notes)
    assert any("192.168.50.0/24" in note for note in lanes[0].notes)


def test_every_peer_gets_its_own_resolved_endpoint():
    two = f"""[Interface]
PrivateKey = {PRIV}
Address = 10.13.0.2/32

[Peer]
PublicKey = {PUB}
Endpoint = one.example:51820
AllowedIPs = 10.10.0.0/16

[Peer]
PublicKey = {base64.b64encode(bytes(range(96, 128))).decode()}
Endpoint = two.example:51821
AllowedIPs = 192.168.50.0/24
"""
    rec = profile_of(two, wants=["10.10.0.0/16", "192.168.50.0/24"])
    answers = {"one.example": "203.0.113.10", "two.example": "203.0.113.11"}
    lanes, _w = prepare([rec], resolve=lambda h: answers[h])
    out = xraywg.outbound(lanes[0].tag, lanes[0].conf, lanes[0].endpoints)
    endpoints = [p["endpoint"] for p in out["settings"]["peers"]]
    assert endpoints == ["203.0.113.10:51820", "203.0.113.11:51821"]


# --- An IPv6 endpoint is bracketed ------------------------------
def test_an_ipv6_endpoint_is_written_in_brackets():
    conf = wgconf.parse(CONF.replace("Endpoint = 203.0.113.10:51820",
                                     "Endpoint = 2001:db8::1:51820"))
    out = xraywg.outbound("lane-x", conf, {0: "2001:db8::1"})
    assert out["settings"]["peers"][0]["endpoint"] == "[2001:db8::1]:51820"


def test_an_ipv4_endpoint_is_not_bracketed():
    conf = wgconf.parse(CONF)
    out = xraywg.outbound("lane-x", conf, {0: "203.0.113.10"})
    assert out["settings"]["peers"][0]["endpoint"] == "203.0.113.10:51820"


def test_the_default_resolver_uses_getaddrinfo(monkeypatch):
    import socket

    seen: list[tuple] = []

    def fake_getaddrinfo(host, port, family=0, *args, **kwargs):
        seen.append((host, family))
        return [(family, socket.SOCK_STREAM, 6, "", ("203.0.113.10", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    assert xraywg._default_resolve("wg.example") == "203.0.113.10"
    # IPv4 first; IPv6 is tried only when IPv4 answers nothing, so an
    # IPv6-only host still resolves.
    assert seen[0][1] == socket.AF_INET
    assert all(family == socket.AF_INET for _host, family in seen)


def test_the_default_resolver_falls_back_to_ipv6(monkeypatch):
    import socket

    calls: list[int] = []

    def fake_getaddrinfo(host, port, family=0, *args, **kwargs):
        calls.append(family)
        if family == socket.AF_INET:
            raise OSError("no IPv4")
        return [(family, socket.SOCK_STREAM, 6, "", ("2001:db8::1", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    assert xraywg._default_resolve("wg6.example") == "2001:db8::1"
    assert calls == [socket.AF_INET, socket.AF_INET6]


# --- Warnings name their record, and never stop another ---------
def test_a_problem_of_one_record_names_that_record():
    bad = f"[Interface]\nPrivateKey = not-a-key\nAddress = 10.13.0.2/32\n\n[Peer]\n" \
          f"PublicKey = {PUB}\nEndpoint = 203.0.113.10:51820\n" \
          f"AllowedIPs = 10.10.0.0/16\n"
    rec = profile_of(bad, name="BadOne", wants=["10.10.0.0/16"])
    lanes, _warnings = prepare([rec])
    # The bad key is a problem of this record, named as such, and it is a
    # note on the record rather than a warning in the log.
    assert any("BadOne" in note for note in lanes[0].notes)


def test_one_bad_record_does_not_stop_the_others():
    good = profile_of(CONF, name="Good", uid="aaa", wants=["10.10.0.0/16"])
    bad = store.LaneRecord(kind="wireguard", name="Bad", uid="bbb",
                           wants=["10.10.0.0/16"])  # no stored profile
    lanes, warnings = prepare([bad, good])
    assert len(lanes) == 1
    assert lanes[0].name == "Good"
    assert any("Bad" in w for w in warnings)


def test_a_partly_refused_lane_notes_the_refused_part():
    # 10.10.0.0/16 runs; 192.168.1.0/24 is the machine's LAN and the lane did
    # not ask for it, so it is refused -- and the note says which one.
    rec = profile_of(CONF.replace("AllowedIPs = 10.10.0.0/16",
                                  "AllowedIPs = 10.10.0.0/16, 192.168.1.0/24"),
                     wants=["10.10.0.0/16", "192.168.1.0/24"])
    lanes, warnings = prepare([rec], lan=["192.168.1.0/24"])
    assert len(lanes) == 1
    assert lanes[0].routes == ["10.10.0.0/16"]
    assert any("192.168.1.0/24" in note for note in lanes[0].notes)
    # The lane ran, so the log carries no warning: the note is on the record.
    assert warnings == []


# --- All rules sorted together ----------------------------------
def test_all_rules_are_sorted_longest_first_together():
    # Lane A has /8 and /24; lane B has /16. Sorted together, the order is
    # /24, /16, /8 -- not "A's routes then B's".
    a = profile_of(CONF.replace("AllowedIPs = 10.10.0.0/16",
                                "AllowedIPs = 10.0.0.0/8, 10.9.0.0/24"),
                   name="A", uid="aaa",
                   wants=["10.0.0.0/8", "10.9.0.0/24"])
    b = profile_of(CONF.replace("Endpoint = 203.0.113.10:51820",
                                "Endpoint = 203.0.113.11:51820").replace(
        "AllowedIPs = 10.10.0.0/16", "AllowedIPs = 10.1.0.0/16"),
        name="B", uid="bbb", wants=["10.1.0.0/16"], server_ip="203.0.113.11")
    lanes, _w = prepare([a, b])
    text = render_text(lanes)
    prefixes = [r["ip"][0] for r in rules(text)
                if "ip" in r and r["ip"][0][0].isdigit()]
    assert prefixes == sorted(prefixes, key=lambda x: -ip_prefixlen(x))
    assert prefixes[0] == "10.9.0.0/24"


def ip_prefixlen(prefix):
    import ipaddress

    return ipaddress.ip_network(prefix, strict=False).prefixlen


# --- a lane with no outbound gets no rule --------------------------------
def test_a_wireguard_lane_with_no_outbound_gets_no_rule():
    # One lane whose profile is gone and one whose outbound would not be built:
    # both are warned about, and neither names a rule.
    good = xraywg.WgLane(uid="aaa", name="Good", tag="lane-aaa",
                         routes=["10.10.0.0/16"], conf=wgconf.parse(CONF),
                         endpoints={0: "203.0.113.10"})
    gone = xraywg.WgLane(uid="bbb", name="Gone", tag="lane-bbb",
                         routes=["10.11.0.0/16"], conf=None)
    no_peer = xraywg.WgLane(
        uid="ccc", name="NoPeer", tag="lane-ccc", routes=["10.12.0.0/16"],
        conf=wgconf.parse(f"[Interface]\nPrivateKey = {PRIV}\n"
                          "Address = 10.13.0.2/32\n"))
    cfg: dict = {}
    warnings, built = xraywg.apply(cfg, [good, gone, no_peer])
    assert warnings == ["Gone: the profile is gone",
                        "NoPeer: a WireGuard lane needs at least one peer"]
    assert built == [good]
    # The regression: the rules used to be written for every lane handed in, so
    # a lane with no outbound left a rule naming a tag that is not in the
    # config -- and Xray refuses such a config.
    xraywg.rules_of(cfg, built, [])
    tags = [rule["outboundTag"] for rule in cfg["routing"]["rules"]]
    assert tags == ["lane-aaa"]


def test_a_broken_wireguard_lane_gets_no_rule_next_to_a_good_one():
    # The same through the one call both connect paths make.
    good = xraywg.WgLane(uid="aaa", name="Good", tag="lane-aaa",
                         routes=["10.10.0.0/16"], conf=wgconf.parse(CONF),
                         endpoints={0: "203.0.113.10"})
    gone = xraywg.WgLane(uid="bbb", name="Gone", tag="lane-bbb",
                         routes=["10.11.0.0/16"], conf=None)
    cfg: dict = {}
    warnings = xraywg.apply_all(cfg, [good, gone])
    assert warnings == ["Gone: the profile is gone"]
    assert list(outbounds(json.dumps(cfg))) == ["lane-aaa"]
    tags = [rule["outboundTag"] for rule in cfg["routing"]["rules"]]
    assert tags == ["lane-aaa"]


# --- One docstring, resolved addresses --------------------------
def test_outbound_has_one_docstring():
    assert xraywg.outbound.__doc__ is not None
    assert xraywg.outbound.__doc__.count('"""') == 0
    assert "noKernelTun" in xraywg.outbound.__doc__


def test_machine_server_ips_are_resolved_addresses(monkeypatch):
    from xrayui.core import connection

    server = Profile(protocol="vless", address="a.example", port=443,
                     id="11111111-1111-1111-1111-111111111111")
    monkeypatch.setattr(connection, "_resolve",
                        lambda host: "203.0.113.7")
    ips = connection._machine_server_ips({}, server)
    assert ips == ["203.0.113.7"]
    assert all(not ip.startswith("a.") for ip in ips)


# --- The endpoint is allowed by the firewall and the AI lock ----
def _lanes_of(monkeypatch, rec):
    """The connection's lanes, both kinds together: the list the render gets,
    which is also the list the firewall and the AI lock are built from."""
    conn, _logged = _connection(monkeypatch, [rec])
    assembled = conn._lanes({}, None)
    return conn, [*assembled.wg, *assembled.ovpn]


def test_the_endpoint_is_in_the_firewall_allow_list(monkeypatch):
    rec = profile_of(CONF)
    conn, lanes = _lanes_of(monkeypatch, rec)
    ips = conn._firewall_server_ips("203.0.113.7", [], {}, lanes=lanes)
    # The lane's endpoint is dialled straight out the physical NIC, so the
    # firewall must allow it or the lane is dead.
    assert "203.0.113.10" in ips


def test_the_endpoint_is_in_the_ai_lock_list(monkeypatch):
    rec = profile_of(CONF)
    conn, lanes = _lanes_of(monkeypatch, rec)
    seen: list[list[str]] = []
    monkeypatch.setattr(connection.ai_lock, "tunnel_up",
                        lambda tun, ips: seen.append(list(ips)))
    conn._ai_lock_up("xray0", "203.0.113.7", [], {}, lanes=lanes)
    assert "203.0.113.10" in seen[0]


def test_the_endpoint_survives_a_guarded_reconnect(monkeypatch):
    # A guarded reconnect re-installs the firewall from the same list, so the
    # endpoint must still be in it on the second pass.
    rec = profile_of(CONF)
    conn, lanes = _lanes_of(monkeypatch, rec)
    first = conn._firewall_server_ips("203.0.113.7", [], {}, lanes=lanes)
    second = conn._firewall_server_ips("203.0.113.7", [], {}, lanes=lanes)
    assert first == second
    assert "203.0.113.10" in second


def test_no_lanes_leaves_the_allow_list_alone(monkeypatch):
    rec = profile_of(CONF)
    conn, _logged = _connection(monkeypatch, [rec])
    ips = conn._firewall_server_ips("203.0.113.7", [], {}, lanes=None)
    assert ips == ["203.0.113.7"]


# --- The lanes stay in when the config is rebuilt ---------------
class _DeadXray:
    """Dies on the first start (a port was taken), lives after the rebuild."""

    def __init__(self, deaths=1):
        self.starts: list = []
        self._deaths = deaths
        self._alive = False

    def start(self, cfg):
        self.starts.append(cfg)
        self._alive = len(self.starts) > self._deaths

    def is_running(self):
        return self._alive


def test_the_lanes_stay_in_when_the_extras_are_dropped(monkeypatch):
    # The retry rebuilds the config without the multi-exit port, the port
    # forwards and the local proxies. The lanes are not among them: they need
    # no port, so the rebuilt config still carries them.
    rec = profile_of(CONF)
    conn, _logged = _connection(monkeypatch, [rec])
    lanes = conn._lanes({}, None).wg
    assert len(lanes) == 1
    built: list = []

    def build(exits, forwards, proxies=(), routes=()):
        built.append((exits, forwards, proxies, routes))
        return render_text(lanes, exits=exits, forwards=forwards,
                           local_proxies=proxies, site_routes=routes)

    xray = _DeadXray()
    xray.start("cfg-0")  # the first start already happened, and it died
    conn.xray = xray
    monkeypatch.setattr(connection, "_last_log_line",
                        lambda: "bind: address already in use")
    monkeypatch.setattr(connection.time, "sleep", lambda _s: None)
    conn._retry_without_extras(build, [], [], "203.0.113.7",
                               proxies=[object()], routes=[])
    # One rebuild, and it carries the lane's outbound and its rule.
    assert len(xray.starts) == 2
    text = xray.starts[-1]
    assert lanes[0].tag in outbounds(text)
    prefixes = [rule["ip"][0] for rule in rules(text)
                if "ip" in rule and rule["ip"][0][0].isdigit()]
    assert "10.10.0.0/16" in prefixes


def test_the_lanes_stay_in_when_the_retry_does_not_happen(monkeypatch):
    # Nothing to drop: the retry returns at once and the first config stands.
    rec = profile_of(CONF)
    conn, _logged = _connection(monkeypatch, [rec])
    lanes = conn._lanes({}, None).wg
    assert len(lanes) == 1
    built: list = []

    def build(exits, forwards, proxies=(), routes=()):
        built.append((exits, forwards, proxies, routes))
        return render_text(lanes)

    xray = _DeadXray(deaths=0)
    xray.start("cfg-0")
    conn.xray = xray
    conn._retry_without_extras(build, [], [], "203.0.113.7",
                               proxies=[object()], routes=[])
    assert built == []
    assert xray.starts == ["cfg-0"]
    assert lanes[0].tag in outbounds(render_text(lanes))


def test_the_lanes_are_passed_to_render_by_both_connects():
    import inspect

    from xrayui.core import connection

    source = inspect.getsource(connection.Connection._connect_generic)
    assert "lanes=lanes" in source
    source = inspect.getsource(connection.Connection._connect_macos)
    assert "lanes=lanes" in source


# --- A missing endpoint says so, not "did not resolve" ----------
def test_a_peer_with_no_endpoint_says_it_has_no_endpoint():
    rec = profile_of(NO_ENDPOINT, wants=["10.10.0.0/16", "192.168.50.0/24"])
    lanes, _warnings = prepare([rec])
    # The lane runs with the peer that has an endpoint; the other is named,
    # and the words say what is missing rather than "did not resolve".
    assert len(lanes) == 1
    notes = " ".join(lanes[0].notes)
    assert "has no endpoint" in notes
    assert "did not resolve" not in notes


def test_a_lane_whose_only_peer_has_no_endpoint_says_so():
    only = f"""[Interface]
PrivateKey = {PRIV}
Address = 10.13.0.2/32

[Peer]
PublicKey = {PUB}
AllowedIPs = 10.10.0.0/16
"""
    rec = profile_of(only, wants=["10.10.0.0/16"])
    lanes, warnings = prepare([rec])
    assert lanes == []
    assert any("has no endpoint" in w for w in warnings)
    assert not any("did not resolve" in w for w in warnings)


def test_a_name_that_really_does_not_resolve_still_says_so():
    conf = CONF.replace("Endpoint = 203.0.113.10:51820",
                        "Endpoint = gone.example:51820")
    rec = profile_of(conf, wants=["10.10.0.0/16"])
    lanes, warnings = prepare(
        [rec], resolve=lambda _h: (_ for _ in ()).throw(OSError))
    assert lanes == []
    assert any("did not resolve" in w for w in warnings)


# --- The DNS note goes to the record, not the log ---------------
def test_the_dns_note_is_a_record_note_not_a_warning():
    rec = profile_of(CONF, wants=["10.10.0.0/16"])
    lanes, warnings = prepare([rec])
    assert len(lanes) == 1
    # A DNS line in the .conf is not a warning on every connect.
    assert not any("DNS" in w for w in warnings)
    # It is on the lane, for the UI to show.
    assert any("DNS" in note for note in lanes[0].notes)


def test_a_record_with_no_dns_line_has_no_note():
    no_dns = CONF.replace("DNS = 1.1.1.1\n", "")
    rec = profile_of(no_dns, wants=["10.10.0.0/16"])
    lanes, warnings = prepare([rec])
    assert len(lanes) == 1
    assert lanes[0].notes == []
    assert warnings == []


def test_the_dns_note_never_appears_in_the_connection_log(monkeypatch):

    rec = profile_of(CONF)
    conn, logged = _connection(monkeypatch, [rec])
    conn._lanes({}, None)
    assert not any("DNS" in line for line in logged)


# --- OpenVPN in the Xray config ---------------------------------------------
OVPN = """client
dev tun
remote vpntun.example 1194 udp
auth-user-pass
"""


def ovpn_record(**kw):
    kw.setdefault("kind", "openvpn")
    kw.setdefault("name", "Tunnel")
    kw.setdefault("server_ip", "203.0.113.20")
    kw.setdefault("profile", {"conf": OVPN})
    return store.LaneRecord(**kw)


class FakeMachine:
    """The machine ovpnrun asks about the device, so no test needs one."""

    def interfaces(self):
        return ["lo0", "utun0"]

    def set_rp_filter(self, device):
        pass


def ovpn_lanes(monkeypatch, records, lan=()):
    """The OpenVPN lanes of these records, prepared the way assemble builds
    them: the binary and the machine are faked, nothing is started."""
    from xrayui.core.lanes import ovpnrun

    monkeypatch.setattr(ovpnrun, "find_runnable_binary",
                        lambda: "/usr/sbin/openvpn")
    monkeypatch.setattr(ovpnrun, "_MACHINE", FakeMachine())
    out = assemble.assemble(list(records), machine.MachineInput(list(lan), []), [])
    return out.ovpn


def test_an_openvpn_lane_gets_a_freedom_outbound_bound_to_its_device(monkeypatch):
    # The lane's device is made by openvpn, so the outbound is a plain freedom
    # one pinned to it: no wireguard settings and no tunnel of its own.
    lanes = ovpn_lanes(monkeypatch, [ovpn_record(wants=["10.77.0.0/16"])])
    assert len(lanes) == 1
    outbound = outbounds(render_text(lanes))[lanes[0].tag]
    assert outbound == {
        "tag": lanes[0].tag,
        "protocol": "freedom",
        "settings": {"finalRules": [{"action": "allow"}]},
        "streamSettings": {"sockopt": {"interface": lanes[0].device}},
    }
    assert "secretKey" not in outbound["settings"]
    # The device is the one openvpn runs on, so the two cannot disagree: the
    # same name the lane's own config says `dev`, and not the uplink the
    # __IFACE__ placeholder becomes.
    assert outbound["streamSettings"]["sockopt"]["interface"] == lanes[0].device
    assert f"dev {lanes[0].device}\n" in lanes[0].config
    assert "eth0" not in json.dumps(outbound)


def test_an_openvpn_lane_gets_a_rule_for_its_range(monkeypatch):
    lanes = ovpn_lanes(monkeypatch, [ovpn_record(wants=["10.77.0.0/16"])])
    mine = [rule for rule in rules(render_text(lanes))
            if rule.get("outboundTag") == lanes[0].tag]
    assert mine == [{"type": "field", "ip": ["10.77.0.0/16"],
                     "outboundTag": lanes[0].tag}]


def test_an_openvpn_lane_with_no_range_gets_no_outbound_and_no_rule():
    # Nothing planned for it: the lane comes up, stores what the server pushes
    # and asks for a reconnect, so there is no range to send and no outbound to
    # name a rule with.
    from xrayui.core.lanes import ovpnrun

    lane = ovpnrun.OvpnLane(uid="bbb", name="Tunnel", tag="lane-bbb",
                            device="stl0", server_ips=["203.0.113.20"],
                            server_ip="203.0.113.20")
    assert lane.routes == []
    text = render_text([lane])
    assert lane.tag not in outbounds(text)
    assert not [rule for rule in rules(text)
                if rule.get("outboundTag") == lane.tag]


def test_the_rendered_config_of_both_kinds_passes_the_real_xray(monkeypatch, tmp_path):
    # The helper is the bundled binary, so one rendered config of both kinds is
    # checked by Xray itself: a freedom outbound pinned to a device that
    # openvpn makes, and its rule, must be something the core accepts.
    from xrayui import paths
    from xrayui.core import xraycheck

    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    wire = profile_of(CONF, wants=["10.9.0.0/24"], uid="aaa")
    tunnel = ovpn_record(wants=["10.77.0.0/16"], uid="bbb")
    text = render_text([*ovpn_lanes(monkeypatch, [tunnel]),
                        *prepare([wire])[0]])
    assert xraycheck.check_config(text) is None


def test_the_two_kinds_rules_are_sorted_together(monkeypatch):
    # A WireGuard lane holds 10.9.0.0/24 and an OpenVPN lane 10.77.0.0/16: one
    # sort, longest prefix first, whatever the order of the records.
    wire = profile_of(CONF.replace("AllowedIPs = 10.10.0.0/16",
                                   "AllowedIPs = 10.9.0.0/24"),
                      wants=["10.9.0.0/24"], uid="aaa")
    tunnel = ovpn_record(wants=["10.77.0.0/16"], uid="bbb")
    both = [*ovpn_lanes(monkeypatch, [tunnel]),
            *prepare([wire])[0]]
    prefixes = [rule["ip"][0] for rule in rules(render_text(both))
                if "ip" in rule and rule["ip"][0][0].isdigit()]
    assert prefixes == sorted(prefixes, key=lambda x: -ip_prefixlen(x))
    assert prefixes[0] == "10.9.0.0/24"


# --- the connection side -----------------------------------------------------
def test_the_openvpn_server_address_is_in_the_allow_list(monkeypatch):
    rec = ovpn_record(wants=["10.77.0.0/16"])
    conn, lanes = _lanes_of(monkeypatch, rec)
    ips = conn._firewall_server_ips("203.0.113.7", [], {}, lanes=lanes)
    assert "203.0.113.20" in ips
    seen: list[list[str]] = []
    monkeypatch.setattr(connection.ai_lock, "tunnel_up",
                        lambda tun, ips: seen.append(list(ips)))
    conn._ai_lock_up("xray0", "203.0.113.7", [], {}, lanes=lanes)
    assert "203.0.113.20" in seen[0]


def test_both_kinds_reach_the_render(monkeypatch):
    wire = profile_of(CONF)
    tunnel = ovpn_record(wants=["10.77.0.0/16"])
    conn, _logged = _connection(monkeypatch, [wire, tunnel])
    assembled = conn._lanes({}, None)
    assert [lane.tag for lane in assembled.wg] == ["lane-" + wire.uid]
    assert [lane.tag for lane in assembled.ovpn] == ["lane-" + tunnel.uid]
    built: list[list] = []
    monkeypatch.setattr(connection.render, "build_text",
                        lambda *a, **k: built.append(k.get("lanes"))
                        or "{}")
    render.build(profile(), "eth0", template_path=TEMPLATE,
                 include_tun=False, lanes=[*assembled.wg, *assembled.ovpn])
    assert len(built[0]) == 2
