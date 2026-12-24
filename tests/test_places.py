"""core/places.py: the fingerprint, the place lookup, the safety rule and the
one system read.

The pure part needs no fake command and no settings file. `current()` runs
the real commands of each OS over canned text, one fake per platform, so the
parsers are checked without a network.
"""
from __future__ import annotations

import copy
import subprocess
import sys
import time
import types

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


# -- current(): the system read, one fake per OS -----------------------------
def _fake_run(monkeypatch, answers):
    """proc.run answered from *answers*: a dict of command-prefix -> stdout,
    or a callable for anything else. Every command is recorded."""
    from xrayui.core import proc

    calls: list[list[str]] = []

    def run(args, **_k):
        calls.append(list(args))
        for prefix, text in answers.items():
            if list(args)[:len(prefix)] == list(prefix):
                return types.SimpleNamespace(returncode=0, stdout=text, stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(proc, "run", run)
    return calls


def _fake_snapshot(monkeypatch, ifaces):
    from xrayui.core import netview

    monkeypatch.setattr(netview, "snapshot", lambda: netview.Snapshot(
        ifaces=ifaces, routes=[], default_iface="", warnings=[], errors=[]))
    return netview


def test_macos_reads_the_gateway_name_and_its_mac(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "darwin")
    # `arp -an` is empty here and `arp -n <address>` answers for the one entry.
    _fake_run(monkeypatch, {
        ("arp", "-an"): "",
        ("arp", "-n"): "192.168.1.1 (192.168.1.1) at aa:bb:cc:dd:ee:ff on en0\n",
        ("ipconfig", "getsummary"): "  BSSID : <redacted>\n  SSID : Home\n",
    })
    monkeypatch.setattr(places, "_mac_detect",
                        lambda: types.SimpleNamespace(alias="en0", ipv4="192.168.1.113",
                                                      gateway="192.168.1.1", index=None))
    _fake_snapshot(monkeypatch, [places.netview_iface("en0", "Wi-Fi", "wifi")])
    net = places.current()
    assert net == places.Network("wifi", "Home", "aa:bb:cc:dd:ee:ff", "en0")
    assert places.fingerprint(net)


def test_macos_a_hidden_wifi_name_is_an_empty_string_not_a_failure(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "darwin")
    _fake_run(monkeypatch, {
        ("arp", "-an"): "? (192.168.1.1) at aa:bb:cc:dd:ee:ff on en0 ifscope [ethernet]\n",
        ("ipconfig", "getsummary"): "  BSSID : <redacted>\n  SSID :\n",
    })
    monkeypatch.setattr(places, "_mac_detect",
                        lambda: types.SimpleNamespace(alias="en0", ipv4="", gateway="192.168.1.1",
                                                      index=None))
    _fake_snapshot(monkeypatch, [places.netview_iface("en0", "Wi-Fi", "wifi")])
    net = places.current()
    assert net.kind == "wifi" and net.ssid == "" and net.gateway_mac
    # Still a place: the MAC alone identifies the network.
    assert places.fingerprint(net)


def test_a_missing_entry_and_a_missing_tool_are_no_network(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "darwin")
    _fake_run(monkeypatch, {("arp", "-an"): "", ("arp", "-n"): "… -- no entry\n"})
    monkeypatch.setattr(places, "_mac_detect",
                        lambda: types.SimpleNamespace(alias="en0", ipv4="", gateway="192.168.1.1",
                                                      index=None))
    _fake_snapshot(monkeypatch, [])
    assert places._mac_neighbor_mac("192.168.1.1") == ""

    # A command that raises (a missing tool) is the same as an empty answer.
    def boom(_args, **_k):
        raise FileNotFoundError("arp")

    monkeypatch.setattr(places.proc, "run", boom)
    assert places._text(["arp", "-an"]) == ""


def test_no_interface_at_all_is_no_network(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "darwin")
    _fake_run(monkeypatch, {})
    monkeypatch.setattr(places, "_mac_detect", lambda: None)
    assert places.current() is None


def test_windows_uses_one_powershell_call_for_the_mac_and_the_name(monkeypatch):

    from xrayui.core import places, proc

    monkeypatch.setattr(sys, "platform", "win32")
    scripts: list[str] = []

    def powershell(script, **_k):
        scripts.append(script)
        if "Get-NetAdapter" in script:
            return types.SimpleNamespace(
                returncode=0,
                stdout="Wi-Fi|Intel(R) Wi-Fi 6 AX201 160MHz\nEthernet|Realtek GbE\n",
                stderr="")
        return types.SimpleNamespace(returncode=0, stdout="aa:bb:cc:dd:ee:ff|Home|Wi-Fi\n",
                                     stderr="")

    monkeypatch.setattr(proc, "powershell", powershell)
    from xrayui.core import network

    monkeypatch.setattr(network, "detect_interface",
                        lambda: types.SimpleNamespace(alias="Wi-Fi", ipv4="192.168.1.5",
                                                      gateway="192.168.1.1", index=12))
    net = places.current()
    assert net == places.Network("wifi", "Home", "aa:bb:cc:dd:ee:ff", "Wi-Fi")
    # One call for the neighbor + profile, one for the adapter kinds.
    assert len(scripts) == 2
    assert "Get-NetNeighbor" in scripts[0] and "Get-NetConnectionProfile" in scripts[0]


def test_linux_reads_ip_neigh_and_the_wifi_name(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "linux")
    calls = _fake_run(monkeypatch, {
        ("ip", "neigh"): "192.168.1.1 dev wlp2s0 lladdr aa:bb:cc:dd:ee:ff REACHABLE\n",
        ("iwgetid",): "Home\n",
    })
    monkeypatch.setattr(places, "_linux_detect",
                        lambda: types.SimpleNamespace(alias="wlp2s0", ipv4="192.168.1.50",
                                                      gateway="192.168.1.1", index=None))
    _fake_snapshot(monkeypatch, [places.netview_iface("wlp2s0", "wlp2s0", "wifi")])
    net = places.current()
    assert net == places.Network("wifi", "Home", "aa:bb:cc:dd:ee:ff", "wlp2s0")
    # The Wi-Fi name comes from iwgetid; `ip neigh` reads the gateway's MAC.
    assert [c[:2] for c in calls] == [["iwgetid", "-r"], ["ip", "neigh"]]


def test_a_wired_machine_has_no_wifi_name(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "linux")
    _fake_run(monkeypatch, {("ip", "neigh"): "192.168.1.1 dev enp0s31f6 "
                                             "lladdr aa:bb:cc:dd:ee:ff REACHABLE\n"})
    monkeypatch.setattr(places, "_linux_detect",
                        lambda: types.SimpleNamespace(alias="enp0s31f6", ipv4="192.168.1.5",
                                                      gateway="192.168.1.1", index=None))
    _fake_snapshot(monkeypatch, [places.netview_iface("enp0s31f6", "enp0s31f6", "ethernet")])
    net = places.current()
    assert net.kind == "wired" and net.ssid == ""


def test_a_network_the_system_will_not_answer_for_is_none(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "linux")

    def boom(_args, **_k):
        raise subprocess.TimeoutExpired(["ip", "neigh"], 2.0)

    monkeypatch.setattr(places.proc, "run", boom)
    monkeypatch.setattr(places, "_linux_detect",
                        lambda: types.SimpleNamespace(alias="wlp2s0", ipv4="", gateway="1.1.1.1",
                                                      index=None))
    _fake_snapshot(monkeypatch, [])
    # The neighbour table times out, but the read still answers what it has.
    net = places.current()
    assert net.iface == "wlp2s0" and net.gateway_mac == ""
    assert places.fingerprint(net) is None


def test_current_is_under_two_seconds_with_a_wedged_helper(monkeypatch):

    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "darwin")

    def slow(_args, **_k):
        raise subprocess.TimeoutExpired(["arp", "-an"], 99.0)

    monkeypatch.setattr(places.proc, "run", slow)
    monkeypatch.setattr(places, "_mac_detect",
                        lambda: types.SimpleNamespace(alias="en0", ipv4="", gateway="1.1.1.1",
                                                      index=None))
    _fake_snapshot(monkeypatch, [])
    started = time.perf_counter()
    places.current()
    assert time.perf_counter() - started < places._TIMEOUT_S * 4
