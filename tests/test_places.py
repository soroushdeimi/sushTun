"""core/places.py: the fingerprint, the place lookup and the safety rule.

Pure functions over plain dicts, so no fake command and no settings file is
needed. The one system read (`current()`) is covered in test_places_machine.
"""
from __future__ import annotations

import copy

from xrayui.core import places

HOME = places.Network("wifi", "Home", "AA:BB:CC:DD:EE:FF", "en0")
WORK = places.Network("wired", "", "11:22:33:44:55:66", "en5")
CAFE = places.Network("wifi", "Cafe", "DE:AD:BE:EF:00:01", "en0")


def _settings(**over):
    from xrayui.core.settings import DEFAULTS

    out = copy.deepcopy(DEFAULTS)
    out.update(over)
    return out


# -- fingerprint -------------------------------------------------------------
def test_the_same_network_always_gives_the_same_fingerprint():
    assert places.fingerprint(HOME) == places.fingerprint(
        places.Network("wifi", "Home", "AA:BB:CC:DD:EE:FF", "en0"))


def test_a_gateway_mac_only_network_has_a_fingerprint_too():
    # A phone hotspot with no name still identifies itself by its MAC.
    assert places.fingerprint(places.Network("wifi", "", "AA:BB:CC:DD:EE:FF", "en0"))


def test_two_networks_with_the_same_mac_differ_by_their_name():
    one = places.Network("wifi", "Home", "AA:BB:CC:DD:EE:FF", "en0")
    two = places.Network("wifi", "Office", "AA:BB:CC:DD:EE:FF", "en0")
    assert places.fingerprint(one) != places.fingerprint(two)


def test_a_mac_is_accepted_in_any_shape_and_a_bad_one_is_unknown():
    # Same router, three spellings: one fingerprint.
    assert (places.fingerprint(places.Network("wired", "", "aa:bb:cc:dd:ee:ff", "e"))
            == places.fingerprint(places.Network("wired", "", "AA-BB-CC-DD-EE-FF", "e"))
            == places.fingerprint(places.Network("wired", "", "AABB.CCDD.EEFF", "e")))
    for bad in ("", "no-entry", "AA:BB", "1234567890123", None):
        assert places.fingerprint(places.Network("wifi", "x", bad, "en0")) is None


def test_fingerprint_is_short_hex_and_never_contains_the_mac():
    fp = places.fingerprint(HOME)
    assert fp and len(fp) == 16 and all(c in "0123456789abcdef" for c in fp)
    assert "aa:bb:cc" not in fp and "Home" not in fp


def test_no_network_and_a_missing_mac_are_no_fingerprint():
    assert places.fingerprint(None) is None
    assert places.fingerprint(places.Network("wifi", "Home", "", "en0")) is None


# -- match -------------------------------------------------------------------
def test_match_finds_the_place_that_knows_the_network():
    items = [{"id": "1", "name": "Home", "networks": [places.fingerprint(HOME)]},
             {"id": "2", "name": "Cafe", "networks": [places.fingerprint(CAFE)]}]
    found = places.match(items, places.fingerprint(HOME))
    assert found is not None and found["name"] == "Home"


def test_match_survives_a_hand_edited_file():
    items = ["Home", None, 7, {"name": "no networks"},
             {"id": "1", "name": "Cafe", "networks": ["deadbeef"]}]
    assert places.match(items, places.fingerprint(CAFE)) is None
    assert places.match(items, None) is None
    assert places.match("not a list", "x") is None
    assert places.match(None, "x") is None


# -- the safety rule ---------------------------------------------------------
def test_a_place_cannot_turn_a_protection_off():
    settings = _settings(killswitch={"enabled": True},
                         firewall={"enabled": True, "allow_lan": True,
                                   "capture_system": False, "ai_lock": False})
    # A stranger's router that claims to be home, with both switches off.
    place = {"id": "1", "name": "Stranger", "kind": "public",
             "networks": ["x"], "profile_uid": "",
             "auto_connect": False, "killswitch": False, "firewall": False}
    out = places.effective(settings, place)
    assert out["killswitch"]["enabled"] is True
    assert out["firewall"]["enabled"] is True
    assert out["firewall"]["allow_lan"] is True


def test_a_place_can_only_add_protection():
    settings = _settings(killswitch={"enabled": False},
                         firewall={"enabled": False, "allow_lan": True})
    place = {"id": "1", "name": "Cafe", "kind": "public", "networks": ["x"],
             "profile_uid": "", "auto_connect": True,
             "killswitch": True, "firewall": True}
    out = places.effective(settings, place)
    assert out["killswitch"]["enabled"] is True
    assert out["firewall"]["enabled"] is True
    assert out["firewall"]["allow_lan"] is True  # the user's own key kept
    assert out["startup"]["auto_connect"] is True


def test_effective_leaves_the_input_alone():
    settings = _settings(killswitch={"enabled": False}, firewall={"enabled": False})
    before = copy.deepcopy(settings)
    place = {"kind": "public", "killswitch": True, "firewall": True,
             "auto_connect": True, "profile_uid": "de1"}
    places.effective(settings, place)
    assert settings == before


def test_effective_with_no_place_is_the_user_settings_unchanged():
    settings = _settings(killswitch={"enabled": True})
    before = copy.deepcopy(settings)
    assert places.effective(settings, None) == before
    assert places.effective(settings, "not a dict") == before


# -- defaults ----------------------------------------------------------------
def test_only_a_public_place_starts_with_protection():
    assert places.defaults("home") == {"auto_connect": False, "killswitch": False,
                                       "firewall": False}
    assert places.defaults("work") == {"auto_connect": False, "killswitch": False,
                                       "firewall": False}
    assert places.defaults("public") == {"auto_connect": True, "killswitch": True,
                                         "firewall": False}


# -- remember / forget -------------------------------------------------------
def test_remember_adds_a_place_and_forget_removes_one():
    items = places.remember([], places.fingerprint(HOME), "Home", "home")
    assert len(items) == 1
    assert items[0]["name"] == "Home" and items[0]["kind"] == "home"
    assert items[0]["networks"] == [places.fingerprint(HOME)]
    both = places.remember(items, places.fingerprint(CAFE), "Cafe", "public")
    assert [i["name"] for i in both] == ["Home", "Cafe"]
    kept = places.forget(both, both[1]["id"])
    assert [i["name"] for i in kept] == ["Home"]


def test_a_network_belongs_to_one_place_only():
    items = places.remember([], places.fingerprint(HOME), "Home", "home")
    items = places.remember(items, places.fingerprint(CAFE), "Cafe", "public")
    again = places.remember(items, places.fingerprint(HOME), "Home 2", "home")
    assert [i["name"] for i in again] == ["Cafe", "Home 2"]
    assert len(again) == 2


def test_remember_and_forget_return_new_lists():
    items = places.remember([], places.fingerprint(HOME), "Home", "home")
    before = copy.deepcopy(items)
    places.remember(items, places.fingerprint(CAFE), "Cafe", "public")
    places.forget(items, "1")
    assert items == before


def test_remember_without_a_fingerprint_still_returns_a_list():
    # A hotspot with no MAC: nothing can be remembered, and nothing breaks.
    assert places.remember([], None, "Nowhere", "home") == []


def test_forget_something_that_is_not_there_keeps_the_list():
    items = places.remember([], places.fingerprint(HOME), "Home", "home")
    assert places.forget(items, "99") == items


# -- decide ------------------------------------------------------------------
def test_decide_asks_once_and_then_stays_quiet():
    settings = _settings()
    fp = places.fingerprint(CAFE)
    assert places.decide(None, fp, settings, connected=False) == "ask"
    settings["places_skipped"] = places.mark_skipped([], fp)
    assert places.decide(fp, fp, settings, connected=False) == "none"


def test_decide_applies_a_known_network_while_connected():
    settings = _settings(places=[{"id": "1", "name": "Home", "kind": "home",
                                  "networks": [places.fingerprint(HOME)]}])
    fp = places.fingerprint(HOME)
    assert places.decide(None, fp, settings, connected=True) == "apply"
    assert places.decide(fp, fp, settings, connected=True) == "none"
    # Known but nothing is connected: nothing to apply yet.
    assert places.decide(None, fp, settings, connected=False) == "none"


def test_decide_is_quiet_without_a_network_or_a_change():
    settings = _settings()
    assert places.decide(None, None, settings, connected=True) == "none"
    assert places.decide("x", "x", settings, connected=True) == "none"


def test_mark_skipped_keeps_at_most_fifty_and_puts_the_newest_first():
    old = [f"{i:016x}" for i in range(60)]
    out = places.mark_skipped(old, "ffff")
    assert len(out) == places._MAX_SKIPPED == 50
    assert out[0] == "ffff" and out[1] == old[0]
    assert places.mark_skipped([], None) == []


def test_mark_skipped_does_not_grow_a_duplicate():
    out = places.mark_skipped(["a", "b"], "b")
    assert out == ["b", "a"]
