"""routes_state.build(): every state to a MapState, the drawing order, a line
that is off keeping its place, and nothing invented (no ping, no device
count, no ranges a lane does not carry).

Every number and string here comes from running the code: the routing
settings' own rule entries, the planner's own problems, the store's own
records."""
from __future__ import annotations

import copy

from xrayui.core import netview, siteroutes
from xrayui.core.lanes import ovpnrun
from xrayui.core.lanes import store as store_mod
from xrayui.core.profiles import Profile
from xrayui.ui import routes_state
from xrayui.ui.routes_model import MapState, RouteLine

SERVER = Profile(name="Frankfurt", protocol="vless", address="de.example.com",
                 port=443, id="u", uid="srv", security="tls", sni="x.example")

CONF = """[Interface]
PrivateKey = cHJpdmF0ZWtleWV4YW1wbGUxMjM0NTY3ODkwMTI=
Address = 10.13.0.2/32

[Peer]
PublicKey = cHVibGlja2V5ZXhhbXBsZTEyMzQ1Njc4OTAxMg==
Endpoint = 203.0.113.10:51820
AllowedIPs = 10.10.0.0/16
"""


def lane(**kw) -> store_mod.LaneRecord:
    kw.setdefault("kind", "wireguard")
    kw.setdefault("name", "Office")
    kw.setdefault("wants", ["10.10.0.0/16"])
    kw.setdefault("server_ip", "203.0.113.10")
    return store_mod.LaneRecord(**kw)


def lines_of(state: MapState) -> list[RouteLine]:
    return list(state.lines)


def keys_of(state: MapState) -> list[str]:
    return [line.key for line in state.lines]


# -- the phases --------------------------------------------------------------
def test_a_first_run_is_nothing_at_all():
    state = routes_state.build(routes_state.Facts())
    assert state.phase == "first_run"
    assert isinstance(state, MapState)


def test_a_first_run_has_no_main_line_of_its_own():
    # The design's first run draws three prospective import paths and one
    # hub, not a main line: every line it would draw is a real one.
    state = routes_state.build(routes_state.Facts())
    assert all(line.role != "main" for line in lines_of(state))


def test_connected():
    state = routes_state.build(routes_state.Facts(connected=True, profile=SERVER))
    assert state.phase == "connected"
    main = next(line for line in lines_of(state) if line.role == "main")
    assert main.state == "up"
    assert main.name == "Frankfurt"


def test_connecting_is_its_own_phase():
    state = routes_state.build(routes_state.Facts(connecting=True))
    assert state.phase == "connecting"
    main = next(line for line in lines_of(state) if line.role == "main")
    assert main.state == "connecting"


def test_a_dropped_tunnel_is_broken():
    state = routes_state.build(routes_state.Facts(connected=True, dropped=True,
                                                  profile=SERVER))
    assert state.phase == "broken"
    main = next(line for line in lines_of(state) if line.role == "main")
    assert main.state == "failed"


def test_disconnected_with_a_server_is_off():
    state = routes_state.build(routes_state.Facts(profile=SERVER))
    assert state.phase == "off"
    main = next(line for line in lines_of(state) if line.role == "main")
    assert main.state == "off"


# -- no number invented ------------------------------------------------------
def test_no_ping_means_no_ping_shown():
    state = routes_state.build(routes_state.Facts(connected=True, profile=SERVER))
    main = next(line for line in lines_of(state) if line.role == "main")
    assert main.detail == ""
    assert "ms" not in main.full


def test_a_known_ping_is_shown_in_rounded_milliseconds():
    state = routes_state.build(routes_state.Facts(connected=True, profile=SERVER,
                                                  ping_ms=48.4))
    main = next(line for line in lines_of(state) if line.role == "main")
    assert main.detail == "48 ms"


def test_the_exit_country_is_carried_for_the_flag():
    state = routes_state.build(routes_state.Facts(connected=True, profile=SERVER,
                                                  country="de"))
    main = next(line for line in lines_of(state) if line.role == "main")
    assert main.country == "de"


def test_no_device_count_means_no_count_shown():
    state = routes_state.build(routes_state.Facts(hotspot_on=True))
    assert state.hotspot_on
    assert state.hotspot_detail == ""


def test_a_known_device_count_is_shown_once():
    state = routes_state.build(routes_state.Facts(hotspot_on=True,
                                                  hotspot_devices=3))
    assert state.hotspot_detail == "3 devices"


# -- what the running tunnel carries, against the store today -----------------
def test_the_snapshot_is_uid_switch_and_ranges():
    record = lane(uid="L1", name="One", wants=["10.10.0.0/16",
                                                "192.168.50.0/24"])
    other = lane(uid="L2", name="Two", wants=["10.99.0.0/16"], enabled=False)
    assert routes_state.running_lanes_of([record, other]) == (
        ("L1", True, ("10.10.0.0/16", "192.168.50.0/24")),
        ("L2", False, ("10.99.0.0/16",)),
    )


def test_nothing_connected_means_nothing_to_be_behind():
    record = lane(uid="L1")
    facts = routes_state.Facts(lanes=(record,))
    # No reference at all, and no tunnel: never a change.
    assert routes_state.lanes_differ(facts) is False
    # A reference that was taken while nothing is connected still says no:
    # there is no running tunnel for the change to apply to.
    assert routes_state.lanes_differ(
        routes_state.Facts(lanes=(record,),
                           running_lanes=routes_state.running_lanes_of(
                               [record]))) is False


def test_a_new_lane_is_a_change():
    record = lane(uid="L1")
    facts = routes_state.Facts(
        connected=True, profile=SERVER, lanes=(record, lane(uid="L2")),
        running_lanes=routes_state.running_lanes_of([record]))
    assert routes_state.lanes_differ(facts) is True


def test_a_switch_is_a_change():
    record = lane(uid="L1")
    facts = routes_state.Facts(
        connected=True, profile=SERVER, lanes=(record,),
        running_lanes=(("L1", True, ("10.10.0.0/16"),),))
    record.enabled = False
    assert routes_state.lanes_differ(facts) is True


def test_a_range_is_a_change():
    record = lane(uid="L1", wants=["10.10.0.0/16"])
    facts = routes_state.Facts(
        connected=True, profile=SERVER, lanes=(record,),
        running_lanes=(("L1", True, ("10.10.0.0/16"),),))
    record.wants = ["10.10.0.0/16", "172.16.0.0/12"]
    assert routes_state.lanes_differ(facts) is True


def test_the_same_lanes_are_no_change():
    record = lane(uid="L1", wants=["10.10.0.0/16"])
    facts = routes_state.Facts(
        connected=True, profile=SERVER, lanes=(record,),
        running_lanes=routes_state.running_lanes_of([record]))
    assert routes_state.lanes_differ(facts) is False


# -- the order ---------------------------------------------------------------
def test_blocked_comes_first_then_external_then_lanes_then_main_then_direct():
    facts = routes_state.Facts(
        connected=True, profile=SERVER,
        lanes=(lane(uid="L1", name="One"), lane(uid="L2", name="Two")),
        proxy_items=({"port": 10820, "profile_uid": "srv"},),
        routing=copy.deepcopy(_routing()),
    )
    snapshot = netview.Snapshot(
        ifaces=[], default_iface="en0", warnings=[], errors=[],
        routes=[netview.Route("0.0.0.0/0", "", "tun0", 0, "vpn")])
    state = routes_state.build(facts, snapshot)
    assert keys_of(state) == ["block", "vpn:tun0", "lane:L1", "lane:L2",
                              "main", "direct", "proxy:10820"]


def test_an_off_line_keeps_its_place():
    on = lane(uid="L1", name="One")
    off = lane(uid="L2", name="Two", enabled=False)
    facts = routes_state.Facts(connected=True, profile=SERVER, lanes=(on, off))
    keys = keys_of(routes_state.build(facts))
    assert keys.index("lane:L1") < keys.index("lane:L2")
    # The off lane is still drawn, in its own place, and reads "off".
    state = routes_state.build(routes_state.Facts(connected=False,
                                                  lanes=(on, off)))
    two = next(line for line in lines_of(state) if line.key == "lane:L2")
    assert two.state == "off"
    assert keys_of(state) == keys


def test_two_lanes_of_one_role_keep_their_stored_order():
    a = lane(uid="a", name="A", wants=["10.0.0.0/8"])
    b = lane(uid="b", name="B", wants=["10.0.0.0/8"])
    c = lane(uid="c", name="C", wants=["10.0.0.0/8"])
    facts = routes_state.Facts(lanes=(a, b, c))
    assert keys_of(routes_state.build(facts))[:3] == ["lane:a", "lane:b", "lane:c"]


def test_a_state_change_never_reorders_the_lines():
    facts = routes_state.Facts(profile=SERVER,
                              lanes=(lane(uid="L1"), lane(uid="L2")))
    before = keys_of(routes_state.build(facts))
    after = keys_of(routes_state.build(
        routes_state.Facts(connected=True, profile=SERVER,
                           lanes=(lane(uid="L1"), lane(uid="L2")))))
    assert before == after


def test_a_blocked_line_is_only_drawn_while_routing_blocks():
    plain = routes_state.Facts(profile=SERVER,
                               routing=copy.deepcopy(_routing(block_ads=False)))
    assert "block" not in keys_of(routes_state.build(plain))
    blocked = routes_state.Facts(profile=SERVER,
                                 routing=copy.deepcopy(_routing(block_ads=True)))
    assert keys_of(routes_state.build(blocked))[0] == "block"


# -- what a line says --------------------------------------------------------
def test_a_lane_line_names_its_ranges_from_the_record():
    facts = routes_state.Facts(lanes=(lane(wants=["10.10.0.0/16", "192.168.1.0/24"]),))
    line = routes_state.lane_lines(facts)[0]
    assert "10.10.0.0/16" in line.caption
    assert "192.168.1.0/24" in line.caption
    assert line.detail == "WireGuard"


def test_a_lane_with_no_ranges_falls_back_to_its_own_conf():
    record = lane(name="Office")
    record.wants = []
    record.profile = {"conf": CONF}
    facts = routes_state.Facts(lanes=(record,))
    line = routes_state.lane_lines(facts)[0]
    assert "10.10.0.0/16" in line.caption


def test_a_lane_with_no_ranges_at_all_says_only_its_name():
    record = lane(name="Empty")
    record.wants = []
    record.profile = {}
    facts = routes_state.Facts(lanes=(record,))
    line = routes_state.lane_lines(facts)[0]
    assert line.caption == ""
    assert line.full == "Empty"


def test_an_openvpn_lane_is_said_to_be_openvpn():
    record = lane(kind="openvpn", name="Office")
    assert routes_state.lane_lines(routes_state.Facts(lanes=(record,)))[0].detail \
        == "OpenVPN"


def test_a_openvpn_lane_is_off_until_something_says_otherwise():
    record = lane(kind="openvpn", name="Office")
    assert routes_state.lane_state_of(
        routes_state.Facts(lanes=(record,)), record) == "off"
    assert routes_state.lane_state_of(
        routes_state.Facts(lanes=(record,), lane_states={record.uid: "up"}),
        record) == "up"


def test_an_openvpn_lane_reports_its_retrying_state():
    record = lane(kind="openvpn", name="Office")
    facts = routes_state.Facts(lanes=(record,), lane_states={record.uid: "retrying"})
    assert routes_state.lane_lines(facts)[0].state == "retrying"


def test_a_wireguard_lane_is_up_exactly_while_connected():
    record = lane(name="Office")
    assert routes_state.lane_state_of(
        routes_state.Facts(lanes=(record,)), record) == "off"
    assert routes_state.lane_state_of(
        routes_state.Facts(connected=True, lanes=(record,)), record) == "up"


def test_the_direct_line_names_what_the_routing_rules_say():
    facts = routes_state.Facts(routing=copy.deepcopy(_routing()))
    line = routes_state.direct_line(facts)
    assert line.name == "Direct"
    assert "Iranian sites" in line.caption
    assert "Your local network" in line.caption
    assert line.detail == "Your own IP"


def test_more_than_three_names_are_summarised_with_a_count():
    # Only the direct rules: private and Iran are already on, and four more
    # domains are added, so eight names go in and five come out of three.
    routing = _routing(direct_private=False, direct_iran=False)
    routing["bypass_domains"] = ["a.example.com", "b.example.com", "c.example.com",
                                 "d.example.com"]
    line = routes_state.direct_line(routes_state.Facts(routing=routing))
    assert line.caption == "a.example.com, b.example.com, c.example.com and 1 more"
    assert len(line.full.split(" · ")) == 4


def test_a_short_list_is_shown_whole():
    routing = _routing(direct_private=False, direct_iran=False)
    routing["bypass_domains"] = ["a.example.com", "b.example.com"]
    line = routes_state.direct_line(routes_state.Facts(routing=routing))
    assert line.caption == "a.example.com, b.example.com"


def test_a_blocked_line_carries_the_block_rule():
    facts = routes_state.Facts(routing=copy.deepcopy(_routing()))
    line = routes_state.blocked_line(facts)
    assert line is not None
    assert "Ads and trackers" in line.caption


def test_a_proxy_line_shows_its_port_and_never_hides_it():
    facts = routes_state.Facts(
        connected=True, profile=SERVER,
        proxy_items=({"port": 10820, "profile_uid": "srv"},),
        get_profile=lambda uid: SERVER if uid == "srv" else None)
    line = routes_state.proxy_lines(facts)[0]
    assert line.name == "Frankfurt"
    assert "10820" in line.caption
    assert line.key == "proxy:10820"


def test_a_proxy_whose_server_is_gone_keeps_its_line():
    facts = routes_state.Facts(proxy_items=({"port": 10820, "profile_uid": "gone"},),
                               get_profile=lambda uid: None)
    line = routes_state.proxy_lines(facts)[0]
    assert line.name == "gone"
    assert "10820" in line.caption


def test_a_site_route_line_keeps_a_deleted_servers_sites():
    facts = routes_state.Facts(
        site_items=({"profile_uid": "gone", "domains": ["a.example"]},),
        get_profile=lambda uid: None)
    line = routes_state.site_lines(facts)[0]
    assert "a.example" in line.caption
    assert line.role == "proxy"


def test_a_server_item_with_only_groups_still_gets_its_line_and_its_names():
    """The badge and the line come from the groups too: a server carrying
    "YouTube" is not a server carrying nothing."""
    facts = routes_state.Facts(
        site_items=({"profile_uid": "srv", "presets": ["youtube", "telegram"],
                     "enabled": True},),
        get_profile=lambda uid: SERVER if uid == "srv" else None)
    line = routes_state.site_lines(facts)[0]
    assert line.name == "Frankfurt"
    assert "YouTube" in line.caption and "Telegram" in line.caption
    assert line.role == "proxy"
    # The badge counts the groups: two of them, one use.
    assert routes_state.server_uses([], facts.site_items)["srv"].sites == 2


def test_a_direct_or_block_item_makes_no_server_line():
    facts = routes_state.Facts(
        site_items=({"domains": ["a.example"], "target": "direct",
                     "enabled": True},
                    {"presets": ["ai"], "target": "block", "enabled": True}),
        get_profile=lambda uid: None)
    assert routes_state.site_lines(facts) == []
    assert routes_state.server_uses([], facts.site_items) == {}
    # ...and their names are the Direct and the Blocked lines' own.
    routing = _routing(block_ads=False)
    direct = routes_state.direct_line(
        routes_state.Facts(routing=copy.deepcopy(routing),
                           site_items=facts.site_items))
    assert "a.example" in direct.caption
    blocked = routes_state.blocked_line(
        routes_state.Facts(routing=copy.deepcopy(routing),
                           site_items=facts.site_items))
    assert blocked is not None and "AI sites" in blocked.caption


def test_the_persian_names_of_the_groups_go_through_tr():
    from xrayui.i18n import set_language
    set_language("fa")
    try:
        facts = routes_state.Facts(
            site_items=({"profile_uid": "srv", "presets": ["youtube"],
                         "enabled": True},),
            get_profile=lambda uid: SERVER if uid == "srv" else None)
        assert routes_state.site_lines(facts)[0].caption == "یوتیوب"
    finally:
        set_language("en")


def test_the_main_line_falls_back_to_a_name_when_no_server_is_selected():
    line = routes_state.main_line(routes_state.Facts())
    assert line.name == "Main server"
    assert line.key == "main"
    assert line.role == "main"


def test_an_external_line_names_the_device_and_its_route():
    snapshot = netview.Snapshot(
        ifaces=[], default_iface="", warnings=[], errors=[],
        routes=[netview.Route("10.9.0.0/16", "", "tun0", 0, "vpn"),
                netview.Route("10.8.0.0/16", "", "tun0", 0, "vpn")])
    lines = routes_state.external_lines(snapshot)
    assert len(lines) == 1
    assert lines[0].key == "vpn:tun0"
    assert lines[0].caption == "10.9.0.0/16"


def test_a_foreign_route_no_snapshot_gives_no_external_line():
    assert routes_state.external_lines(None) == []


# -- the planner's answers, not ours -----------------------------------------
def test_the_lane_plan_comes_from_the_planner():
    first = lane(uid="a", name="A", wants=["10.0.0.0/8"])
    second = lane(uid="b", name="B", wants=["10.0.0.0/8"], priority=5)
    plan = routes_state.lane_plan(routes_state.Facts(lanes=(first, second)))
    assert any(p.code == "shared-prefix" for p in plan.problems)
    assert [str(r) for r in plan.for_lane("b")] == ["10.0.0.0/8"]
    assert plan.for_lane("a") == []


def test_an_off_lane_claims_no_range():
    first = lane(uid="a", name="A", wants=["10.0.0.0/8"])
    second = lane(uid="b", name="B", wants=["10.0.0.0/8"], enabled=False)
    plan = routes_state.lane_plan(routes_state.Facts(lanes=(first, second)))
    assert plan.for_lane("b") == []
    assert not any(p.code == "shared-prefix" for p in plan.problems)


def test_a_foreign_route_reaches_the_planner():
    facts = routes_state.Facts(
        lanes=(lane(uid="a", wants=["10.0.0.0/8"], server_ip=""),),
        foreign_routes=(("0.0.0.0/0", "tun0"),))
    plan = routes_state.lane_plan(facts)
    assert any(p.code == "foreign-default" for p in plan.problems)


# -- the colours -------------------------------------------------------------
def test_a_lane_colour_survives_the_round_trip():
    record = lane(color="purple")
    facts = routes_state.Facts(lanes=(record,))
    assert routes_state.lane_lines(facts)[0].color == "purple"


def test_an_unknown_colour_is_dropped_on_load():
    raw = {"uid": "x", "kind": "wireguard", "name": "X", "color": "chartreuse"}
    assert store_mod.LaneRecord.from_dict(raw).color == ""


def test_a_record_without_a_colour_still_loads():
    record = store_mod.LaneRecord.from_dict({"uid": "x", "kind": "wireguard"})
    assert record is not None
    assert record.color == ""


def test_the_colour_owners_are_the_lane_names():
    first = lane(uid="a", name="Alpha", color="purple")
    second = lane(uid="b", name="Beta", color="purple")
    owners = routes_state.colour_owners(
        routes_state.Facts(lanes=(first, second)))
    assert owners == {"purple": "Alpha"}


def test_a_fixed_line_never_owns_a_colour():
    facts = routes_state.Facts(connected=True, profile=SERVER,
                               lanes=(lane(color="accent"),))
    # main is always accent and direct is always muted, and neither chose
    # one: so a lane holding "accent" owns it, and the fixed line does not
    # take it away.
    owners = routes_state.colour_owners(facts)
    assert owners == {"accent": "Office"}


def test_a_lane_that_shares_a_fixed_lines_colour_is_still_disabled_for_others():
    first = lane(uid="a", name="Alpha", color="muted")
    second = lane(uid="b", name="Beta", color="muted")
    owners = routes_state.colour_owners(
        routes_state.Facts(connected=True, profile=SERVER, lanes=(first, second)))
    assert owners == {"muted": "Alpha"}


def test_colour_of_key_reads_the_line_today():
    facts = routes_state.Facts(lanes=(lane(color="warn"),))
    assert routes_state.colour_of_key(facts, None, "lane:" + facts.lanes[0].uid) \
        == "warn"


# -- the routing settings, as the real defaults ------------------------------
def _routing(**kw) -> dict:
    from xrayui.core import settings as app_settings

    out = copy.deepcopy(app_settings.DEFAULTS["routing"])
    out.update(kw)
    return out


def test_the_default_routing_gives_the_designs_own_words():
    # The design's map says "Iranian sites and banks" on the direct line and
    # "Ads and trackers" on the blocked one. Those come from the default
    # routing rules, so the wording is the rules' own, not invented here.
    facts = routes_state.Facts(routing=copy.deepcopy(_routing()))
    direct = routes_state.direct_line(facts)
    blocked = routes_state.blocked_line(facts)
    assert "Iranian sites" in direct.caption
    assert blocked is not None and "Ads and trackers" in blocked.caption


def test_a_line_with_no_ranges_at_all_is_never_blank_named():
    state = routes_state.build(routes_state.Facts())
    for line in lines_of(state):
        assert line.name, line
        assert line.full, line


def _ovpn(state, reason="", **kw):
    record = lane(kind="openvpn", profile={}, **kw)
    return routes_state.Facts(
        connected=True, lanes=(record,),
        running_lanes=routes_state.running_lanes_of([record]),
        lane_states={record.uid: state}, lane_reasons={record.uid: reason})


def _lane_line(facts):
    return next(line for line in routes_state.build(facts).lines if line.role == "lane")


def test_a_lane_that_learned_its_ranges_asks_for_a_reconnect():
    facts = _ovpn(ovpnrun.NEEDS_RECONNECT, wants=[], learned=["10.99.0.0/16"])
    line = _lane_line(facts)
    assert line.state == "off"  # nothing goes through it on this run
    assert line.note == "The server sent its ranges. Reconnect to use them."
    # Even when the snapshot was taken after the lane had learned them.
    assert routes_state.lanes_differ(facts)


def test_a_server_that_sends_no_ranges_does_not_ask_for_a_reconnect():
    facts = _ovpn(ovpnrun.NEEDS_RECONNECT, wants=[], learned=[])
    assert _lane_line(facts).note == "The server sent no ranges. Add the ones you need."
    assert not routes_state.lanes_differ(facts)


def test_a_refused_password_is_said_on_the_line():
    line = _lane_line(_ovpn("failed", "the server refused the username or the password",
                            wants=["10.99.0.0/16"]))
    assert (line.state, line.note) == (
        "failed", "The server refused the username or the password.")


def test_every_reason_core_gives_has_its_sentence():
    # The keys are core's own words: a changed word would lose the sentence.
    source = open(ovpnrun.__file__, encoding="utf-8").read()
    for reason in routes_state.LANE_NOTES:
        assert f'"{reason}"' in source


def test_a_lane_that_never_started_points_at_the_log():
    facts = _ovpn(ovpnrun.IDLE, wants=["10.99.0.0/16"])
    assert _lane_line(facts).note == "It did not start. The Activity page says why."
    # One added after the connect was never asked to start.
    facts.running_lanes = ()
    assert _lane_line(facts).note == ""


def test_no_lane_is_up_without_the_main_tunnel():
    facts = _ovpn("up", wants=["10.99.0.0/16"])
    assert _lane_line(facts).state == "up"
    facts.dropped = True
    line = _lane_line(facts)
    assert (line.state, line.note) == ("off", "")


# -- one line's speed --------------------------------------------------------
def test_the_main_line_is_read_from_the_proxy_outbound():
    facts = routes_state.Facts(connected=True, profile=SERVER)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"proxy": 12.5})
    assert got == {"main": 12.5, "direct": None}


def test_the_direct_line_is_read_from_the_direct_outbound():
    facts = routes_state.Facts(connected=True, profile=SERVER)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"direct": 3.0})
    assert got["direct"] == 3.0
    assert got["main"] is None


def test_the_blocked_line_is_never_read():
    """Its bytes end at the block: no outbound carries them, so it shows
    nothing rather than the tunnel's number."""
    facts = routes_state.Facts(connected=True, profile=SERVER,
                               routing=copy.deepcopy(_routing()))
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"proxy": 12.5, "direct": 3.0})
    assert got["block"] is None


def test_a_site_line_is_read_from_its_own_outbound():
    facts = routes_state.Facts(
        connected=True, profile=SERVER,
        site_items=({"profile_uid": "srv", "domains": ["a.example"]},),
        get_profile=lambda uid: SERVER if uid == "srv" else None)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"sites-srv": 7.0})
    assert got["sites:srv"] == 7.0
    assert got["main"] is None


def test_a_local_proxy_line_is_read_from_its_own_outbound():
    facts = routes_state.Facts(
        connected=True, profile=SERVER,
        proxy_items=({"port": 10820, "profile_uid": "srv"},),
        get_profile=lambda uid: SERVER if uid == "srv" else None)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"local-srv": 5.0})
    assert got["proxy:10820"] == 5.0


def test_a_lane_line_is_read_from_its_own_tag():
    record = lane(uid="L1", name="Office")
    facts = routes_state.Facts(connected=True, profile=SERVER, lanes=(record,))
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"lane-L1": 2.0})
    assert got["lane:L1"] == 2.0


def test_a_lane_with_no_tag_of_its_own_shows_nothing():
    """The window says which lanes carry an outbound of their own: one it
    left out is not measured, rather than guessed at."""
    record = lane(uid="L1", name="Office")
    facts = routes_state.Facts(connected=True, profile=SERVER, lanes=(record,),
                               lane_tags={"L1": ""})
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"lane-L1": 2.0})
    assert got["lane:L1"] is None


def test_a_lane_the_window_named_a_tag_for_is_read_from_it():
    record = lane(uid="L1", name="Office")
    facts = routes_state.Facts(connected=True, profile=SERVER, lanes=(record,),
                               lane_tags={"L1": "lane-changed"})
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"lane-changed": 4.0, "lane-L1": 9.0})
    assert got["lane:L1"] == 4.0


def test_a_foreign_vpn_line_is_never_read():
    snapshot = netview.Snapshot(
        ifaces=[], default_iface="en0", warnings=[], errors=[],
        routes=[netview.Route("10.9.0.0/16", "", "tun0", 0, "vpn")])
    facts = routes_state.Facts(connected=True, profile=SERVER)
    got = routes_state.line_rates(facts, routes_state.build(facts, snapshot).lines,
                                  {"proxy": 12.5})
    assert got["vpn:tun0"] is None


def test_a_line_whose_server_is_gone_shows_nothing():
    facts = routes_state.Facts(
        connected=True, profile=SERVER,
        site_items=({"profile_uid": "gone", "domains": ["a.example"]},),
        proxy_items=({"port": 10820, "profile_uid": "gone"},),
        get_profile=lambda uid: None)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"sites-gone": 7.0, "local-gone": 5.0,
                                   "proxy": 12.5})
    assert got["sites:gone"] is None
    assert got["proxy:10820"] is None


def test_a_tag_two_lines_name_goes_to_the_line_that_owns_it():
    """One server carries both a site route and a local proxy, so its two
    outbounds (`sites-<uid>` and `local-<uid>`) are the two tags the config
    built for it: both are read on their own line, and the main line -- whose
    traffic leaves through the running server's `proxy` outbound -- keeps its
    own number and never reads one of them twice."""
    facts = routes_state.Facts(
        connected=True, profile=SERVER,
        site_items=({"profile_uid": "srv", "domains": ["a.example"]},),
        proxy_items=({"port": 10820, "profile_uid": "srv"},),
        get_profile=lambda uid: SERVER if uid == "srv" else None)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"proxy": 12.5, "sites-srv": 7.0,
                                   "local-srv": 5.0})
    assert got == {"main": 12.5, "direct": None, "proxy:10820": 5.0,
                   "sites:srv": 7.0}


def test_a_tag_no_line_owns_goes_to_the_first_line_that_names_it():
    facts = routes_state.Facts(connected=True, profile=SERVER)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines,
                                  {"proxy": 12.5})
    assert got["main"] == 12.5


def test_a_line_with_no_reading_of_its_own_shows_nothing():
    """Xray reported no speed for that outbound: unknown, not zero."""
    facts = routes_state.Facts(connected=True, profile=SERVER)
    got = routes_state.line_rates(facts, routes_state.build(facts).lines, {})
    assert got == {"main": None, "direct": None}


def test_the_speed_of_every_line_of_one_map_is_answered():
    record = lane(uid="L1", name="Office")
    facts = routes_state.Facts(
        connected=True, profile=SERVER, lanes=(record,),
        routing=copy.deepcopy(_routing()),
        site_items=({"profile_uid": "srv", "domains": ["a.example"]},),
        proxy_items=({"port": 10820, "profile_uid": "srv"},),
        get_profile=lambda uid: SERVER if uid == "srv" else None)
    lines = routes_state.build(facts).lines
    got = routes_state.line_rates(facts, lines,
                                  {"proxy": 12.5, "direct": 3.0,
                                   "lane-L1": 2.0, "sites-srv": 7.0,
                                   "local-srv": 5.0})
    assert got == {"main": 12.5, "direct": 3.0, "block": None,
                   "lane:L1": 2.0, "proxy:10820": 5.0, "sites:srv": 7.0}
    assert set(got) == {line.key for line in lines}


# -- the automatic line -------------------------------------------------------


def auto_item(**kw) -> dict:
    return {"profile_uid": "", "domains": ["domain:example.com"], "enabled": True,
            "target": "auto", **kw}


def auto_of(facts):
    return next((line for line in lines_of(routes_state.build(facts))
                 if line.key == "auto"), None)


def test_the_automatic_line_needs_two_candidates_or_a_saved_item():
    server = Profile(uid="a", name="A", protocol="vless", address="203.0.113.1", port=443)
    assert auto_of(routes_state.Facts(profile=server, auto_count=1)) is None
    assert auto_of(routes_state.Facts(profile=server, auto_count=2)) is not None
    saved = auto_of(routes_state.Facts(profile=server, site_items=(auto_item(),)))
    assert saved.caption == "example.com"
    assert saved.color not in set(routes_state.FIXED_COLORS.values()) | set(routes_state.COLORS)


def test_the_automatic_line_says_what_it_is_on():
    off = auto_of(routes_state.Facts(auto_count=2, site_items=()))
    assert off is None  # a first run draws nothing
    server = Profile(uid="a", name="A", protocol="vless", address="203.0.113.1", port=443)
    off = auto_of(routes_state.Facts(profile=server, auto_count=2))
    assert off.caption == "Always the best server"
    assert off.detail == "Picks when you connect"
    on = auto_of(routes_state.Facts(profile=server, auto_count=2, connected=True,
                                    auto_server="Frankfurt"))
    assert on.detail == "Now on Frankfurt" and on.state == "up"


def test_an_automatic_item_makes_no_server_line_and_no_badge():
    state = routes_state.build(routes_state.Facts(site_items=(auto_item(),)))
    assert [k for k in keys_of(state) if k.startswith("sites:")] == []
    assert routes_state.server_uses([], [auto_item()]) == {}


def test_the_automatic_speed_is_what_no_other_line_owns():
    server = Profile(uid="b", name="B", protocol="vless", address="203.0.113.2", port=443)
    own = siteroutes.outbound_tag(server)
    facts = routes_state.Facts(
        connected=True, auto_tags=("proxy", own, "sites-c"),
        site_items=(auto_item(), {"profile_uid": "b", "domains": ["domain:x.org"]}),
        get_profile={"b": server}.get)
    lines = routes_state.build(facts).lines
    rates = routes_state.line_rates(facts, lines, {"proxy": 1.0, own: 2.0, "sites-c": 4.0})
    assert rates["main"] == 1.0
    assert rates["sites:b"] == 2.0
    assert rates["auto"] == 4.0
