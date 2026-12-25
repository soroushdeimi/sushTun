"""`route_drag.plan()`: every rule of the drag, as one pure function over the
settings and the facts. Nothing here touches a widget, a process or a file --
the same rules the map paints and the receipt reports come from here."""
from __future__ import annotations

import copy

from xrayui.core import settings as app_settings
from xrayui.core.profiles import Profile
from xrayui.ui import route_drag, routes_state

FRANKFURT = Profile(uid="srv", name="Frankfurt", protocol="vless",
                    address="203.0.113.1", port=443, id="u", security="tls",
                    sni="x.example")
AMSTERDAM = Profile(uid="ams", name="Amsterdam", protocol="vless",
                    address="203.0.113.2", port=443, id="u", security="tls",
                    sni="x.example")
PROFILES = {"srv": FRANKFURT, "ams": AMSTERDAM}


def facts(**kw) -> routes_state.Facts:
    kw.setdefault("get_profile", PROFILES.get)
    kw.setdefault("routing", copy.deepcopy(app_settings.DEFAULTS["routing"]))
    kw.setdefault("strict", copy.deepcopy(app_settings.DEFAULTS["strict"]))
    return routes_state.Facts(**kw)



YOUTUBE = {"kind": "preset", "key": "youtube"}
AI = {"kind": "preset", "key": "ai"}
TYPED = {"kind": "site", "key": "example.com"}


# -- the main line: release() ------------------------------------------------
def test_the_main_line_releases_the_ticket():
    # A site on a server, dropped on main: it leaves the server and follows
    # the main server again -- core's own release(), no new item. The other
    # sites of that server keep their item.
    saved = ({"profile_uid": "srv", "domains": ["domain:youtube.com",
                                                "domain:example.com"],
              "enabled": True},)
    offer = route_drag.plan(facts(site_items=saved),
                            {"kind": "site", "key": "youtube.com"}, "main")
    assert offer.allowed is True
    assert offer.new_site_routes == [
        {"profile_uid": "srv", "domains": ["domain:example.com"],
         "enabled": True}]
    # And the sentence names the main server.
    assert offer.sentence


def test_the_main_line_says_it_is_already_here():
    # Nothing saved, so the site already follows the main server.
    offer = route_drag.plan(facts(), TYPED, "main")
    assert offer.allowed is False
    assert offer.sentence == route_drag.tr("It is already here.")


# -- a server line ------------------------------------------------------------
def test_a_server_line_assigns_to_that_server():
    saved = ({"profile_uid": "srv", "domains": ["domain:example.com"],
              "enabled": True},)
    offer = route_drag.plan(facts(site_items=saved), YOUTUBE,
                            "sites:ams")
    assert offer.allowed is True
    assert offer.new_site_routes == [
        {"profile_uid": "srv", "domains": ["domain:example.com"],
         "enabled": True},
        {"profile_uid": "ams", "domains": [], "enabled": True,
         "target": "server", "presets": ["youtube"]}]
    assert offer.sentence


def test_a_server_line_that_already_holds_it_says_so():
    saved = ({"profile_uid": "ams", "domains": [],
              "presets": ["youtube"], "enabled": True},)
    offer = route_drag.plan(facts(site_items=saved), YOUTUBE,
                            "sites:ams")
    assert offer.allowed is False
    assert offer.sentence == route_drag.tr("It is already here.")


def test_a_lane_line_takes_no_sites():
    """A WireGuard or OpenVPN line carries networks, not sites."""
    saved = ({"profile_uid": "srv", "domains": ["domain:example.com"],
              "enabled": True},)
    offer = route_drag.plan(facts(site_items=saved), YOUTUBE,
                            "lane:l1")
    assert offer.allowed is False
    assert offer.sentence == route_drag.tr("This line is only for networks.")


# -- direct and block ---------------------------------------------------------
def test_direct_and_block_assign_the_target():
    saved = ({"profile_uid": "srv", "domains": ["domain:example.com"],
              "enabled": True},)
    for key, target in (("direct", "direct"), ("block", "block")):
        offer = route_drag.plan(facts(site_items=saved),
                                YOUTUBE, key)
        assert offer.allowed is True, (key, offer.sentence)
        assert offer.new_site_routes[-1]["target"] == target
        assert offer.new_site_routes[0] == saved[0]


def test_block_is_always_a_target():
    """The Blocked target exists while picking, also when the map has no
    Blocked line of its own: the rule is there anyway."""
    offer = route_drag.plan(facts(), YOUTUBE, "block")
    assert offer.allowed is True
    assert offer.new_site_routes[-1]["target"] == "block"


# -- the network lines --------------------------------------------------------
def test_the_network_lines_are_only_for_networks():
    offer = route_drag.plan(facts(), YOUTUBE, "vpn:tun0")
    assert offer.allowed is False
    assert offer.sentence == route_drag.tr("This line is only for networks.")


def test_an_unknown_line_is_not_allowed():
    offer = route_drag.plan(facts(), YOUTUBE, "something")
    assert offer.allowed is False


# -- the blocked list ---------------------------------------------------------
def test_a_site_in_the_blocked_list_stays_blocked():
    """A custom rule set whose block rule names the site: every line says
    so, and nothing is written."""
    routing = {"mode": "mset", "sets": [{"id": "mset", "name": "m", "rules": [
        {"remarks": "b", "enabled": True, "outbound": "block",
         "domain": ["youtube.com"]}]}]}
    offer = route_drag.plan(facts(routing=routing),
                            YOUTUBE, "sites:ams")
    assert offer.allowed is False
    assert offer.sentence == route_drag.tr(
        "It is in your blocked list. Remove it there first.")


def test_one_blocked_ad_host_does_not_close_the_whole_group():
    routing = {"mode": "mset", "sets": [{"id": "mset", "name": "m", "rules": [
        {"remarks": "b", "enabled": True, "outbound": "block",
         "domain": ["ads.youtube.com"]}]}]}
    assert route_drag.plan(facts(routing=routing), YOUTUBE, "sites:ams").allowed


# -- strict mode --------------------------------------------------------------
def test_strict_mode_keeps_the_ai_group_on_the_main_server():
    strict = {"enabled": True, "ai_protect": True, "no_direct": False,
              "domains": []}
    saved = ({"profile_uid": "srv", "domains": ["domain:example.com"],
              "enabled": True},)
    for key in ("direct", "block", "sites:ams"):
        offer = route_drag.plan(facts(site_items=saved, strict=strict),
                                AI, key)
        assert offer.allowed is False and offer.new_site_routes is None
        assert offer.sentence == route_drag.tr(
            "Strict mode keeps these on your main server.")


def test_strict_mode_keeps_a_protected_typed_site():
    strict = {"enabled": True, "ai_protect": False, "no_direct": False,
              "domains": ["chatgpt.com"]}
    offer = route_drag.plan(
        facts(strict=strict,
              site_items=({"profile_uid": "srv",
                           "domains": ["domain:example.com"],
                           "enabled": True},)),
        {"kind": "site", "key": "chatgpt.com"}, "sites:ams")
    assert offer.allowed is False
    assert offer.sentence == route_drag.tr(
        "Strict mode keeps these on your main server.")


def test_strict_mode_off_leaves_the_group_alone():
    saved = ({"profile_uid": "srv", "domains": ["domain:example.com"],
              "enabled": True},)
    offer = route_drag.plan(facts(site_items=saved), AI,
                            "sites:ams")
    assert offer.allowed is True
    assert offer.new_site_routes[-1]["presets"] == ["ai"]


# -- the extra targets --------------------------------------------------------
def test_another_server_is_always_a_target():
    offer = route_drag.plan(facts(), YOUTUBE, "another")
    assert offer.allowed is True
    assert offer.sentence == route_drag.tr("Choose another of your servers.")


# -- the saved list is core's own ---------------------------------------------
def test_the_new_list_keeps_the_other_entries_and_their_order():
    saved = (
        {"profile_uid": "srv", "domains": ["domain:example.com"],
         "enabled": True},
        {"profile_uid": "ams", "domains": ["domain:other.com"],
         "enabled": True},
    )
    offer = route_drag.plan(facts(site_items=saved), YOUTUBE,
                            "sites:srv")
    assert offer.new_site_routes is not None
    # The other server keeps its own item, in its own place.
    assert offer.new_site_routes[1] == saved[1]
    # And the ticket joined the Frankfurt item's own domains/presets.
    joined = offer.new_site_routes[0]
    assert joined["profile_uid"] == "srv"
    assert "youtube" in joined.get("presets", [])


def test_the_sentences_name_the_ticket_and_the_server():
    saved = ({"profile_uid": "srv", "domains": ["domain:example.com"],
              "enabled": True},)
    offer = route_drag.plan(facts(site_items=saved), YOUTUBE,
                            "sites:ams")
    assert "YouTube" in offer.sentence and "Amsterdam" in offer.sentence
