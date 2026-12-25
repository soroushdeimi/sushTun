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

import pytest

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


def test_the_wifi_name_never_changes_the_fingerprint():
    # macOS hands the name over sometimes and hides it ("<redacted>") other
    # times: the same home must keep one fingerprint either way.
    named = places.Network("wifi", "Home", "AA:BB:CC:DD:EE:FF", "en0")
    hidden = places.Network("wifi", places._REDACTED, "AA:BB:CC:DD:EE:FF", "en0")
    other = places.Network("wifi", "Office", "AA:BB:CC:DD:EE:FF", "en0")
    assert places.fingerprint(named) == places.fingerprint(hidden)
    assert places.fingerprint(named) == places.fingerprint(other)


def test_a_mac_is_read_whatever_shape_the_system_prints_it_in():
    # macOS prints groups without the leading zero, Windows uses dashes.
    expected = places.fingerprint(places.Network("wired", "", "aa:bb:cc:00:ee:ff", "e"))
    for shape in ("aa:bb:cc:00:ee:ff", "AA:BB:CC:00:EE:FF", "AA-BB-CC-00-EE-FF",
                  "aabbcc00eeff"):
        assert places.fingerprint(places.Network("wired", "", shape, "e")) == expected, shape
    # macOS' own short form: six groups, most of them one digit.
    assert places._normalise_mac("0:1c:42:0:0:8") == "00:1c:42:00:00:08"
    assert places.fingerprint(places.Network("wired", "", "0:1c:42:0:0:8", "e")) == \
        places.fingerprint(places.Network("wired", "", "00:1c:42:00:00:08", "e"))
    for bad in ("", "no-entry", "AA:BB", "1234567890123", "zz:bb:cc:dd:ee:ff", None):
        assert places.fingerprint(places.Network("wifi", "x", bad, "en0")) is None


def test_a_single_digit_group_is_padded_not_dropped():
    # macOS prints "0:1c:42:0:0:8": six groups, five of them one digit.
    assert places._normalise_mac("0:1c:42:0:0:8") == "00:1c:42:00:00:08"
    assert places._normalise_mac("1:2:3:4:5:6") == "01:02:03:04:05:06"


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


def test_a_network_leaves_the_place_that_held_it_and_the_place_stays():
    fp = places.fingerprint(HOME)
    items = places.remember([], fp, "Home", "home")
    items = places.remember(items, places.fingerprint(CAFE), "Cafe", "public")
    again = places.remember(items, fp, "Home 2", "home")
    assert [i["name"] for i in again] == ["Home", "Cafe", "Home 2"]
    assert again[0]["networks"] == []          # left without any network
    assert again[2]["networks"] == [fp]        # and the new place has it
    # A place with no network keeps its name, its server and its switches.
    assert again[0]["auto_connect"] is False


def test_a_place_holding_other_networks_keeps_them_and_their_switches():
    items = [{"id": "1", "name": "Both", "kind": "home",
              "networks": [places.fingerprint(HOME), places.fingerprint(CAFE)],
              "profile_uid": "de1", "auto_connect": True, "killswitch": True,
              "firewall": False}]
    out = places.remember(items, places.fingerprint(HOME), "Home", "home")
    assert [i["name"] for i in out] == ["Both", "Home"]
    kept = out[0]
    # Only the one network left the old place; its switches and server stay.
    assert kept["networks"] == [places.fingerprint(CAFE)]
    assert kept["auto_connect"] is True and kept["killswitch"] is True
    assert kept["profile_uid"] == "de1"


def test_a_network_joins_the_place_it_is_told_to():
    items = [{"id": "1", "name": "Home", "kind": "home",
              "networks": [places.fingerprint(HOME)], "profile_uid": "",
              "auto_connect": False, "killswitch": False, "firewall": False}]
    out = places.remember(items, places.fingerprint(CAFE), "Cafe", "public",
                          place_id="1")
    assert len(out) == 1
    assert out[0]["name"] == "Home" and out[0]["kind"] == "home"
    assert set(out[0]["networks"]) == {places.fingerprint(HOME), places.fingerprint(CAFE)}
    assert out[0]["auto_connect"] is False  # nothing else in it changed


def test_joining_a_place_twice_does_not_duplicate_the_network():
    items = [{"id": "1", "name": "Home", "kind": "home",
              "networks": [places.fingerprint(HOME)], "profile_uid": "",
              "auto_connect": False, "killswitch": False, "firewall": False}]
    once = places.remember(items, places.fingerprint(CAFE), "Cafe", "public",
                           place_id="1")
    twice = places.remember(once, places.fingerprint(CAFE), "Cafe", "public",
                            place_id="1")
    assert twice[0]["networks"].count(places.fingerprint(CAFE)) == 1


def test_remember_tolerates_a_hand_edited_file():
    # Non-dict items are skipped, not raised on, and a place with no
    # "networks" key at all is not matched by substring.
    items = ["Home", None, 7, {"id": "1", "name": "Odd", "networks": "abc"},
             {"id": "2", "name": "Odd2"}]
    out = places.remember(items, places.fingerprint(HOME), "Home", "home")
    assert [i["name"] for i in out if isinstance(i, dict)] == ["Odd", "Odd2", "Home"]
    assert places.match(items, "abc") is None
    assert places.match([{"networks": ["abc"]}], "abc") is not None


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


def test_decide_applies_a_known_network_connected_or_not():
    settings = _settings(places=[{"id": "1", "name": "Home", "kind": "home",
                                  "networks": [places.fingerprint(HOME)]}])
    fp = places.fingerprint(HOME)
    assert places.decide(None, fp, settings, connected=True) == "apply"
    # The main case: a cafe must connect by itself, so nothing is connected.
    assert places.decide(None, fp, settings, connected=False) == "apply"
    # The network it is already on is not a change.
    assert places.decide(fp, fp, settings, connected=True) == "none"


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
class _RecordedCalls(list):
    """The commands a fake ran, plus every stdin they were handed: a test can
    then prove one scutil call carried the whole read."""

    def __init__(self) -> None:
        super().__init__()
        self.stdin: list[str] = []


def _fake_run(monkeypatch, answers):
    """proc.run answered from *answers*: a dict of command -> stdout, whose
    key is either the whole command ("scutil") or a list of its first tokens
    (["arp", "-an"]); or a callable (args, kwargs) -> stdout. Every command
    and every stdin is recorded."""
    from xrayui.core import proc

    ran = _RecordedCalls()

    def run(args, **kwargs):
        ran.append(list(args))
        ran.stdin.append(kwargs.get("stdin") or "")
        if callable(answers):
            text = answers(list(args), kwargs)
        else:
            text = ""
            for key, value in answers.items():
                if isinstance(key, str):
                    if list(args) == [key]:
                        text = value
                        break
                elif list(args)[:len(key)] == list(key):
                    text = value
                    break
        return types.SimpleNamespace(returncode=0, stdout=text or "", stderr="")

    monkeypatch.setattr(proc, "run", run)
    return ran


def _iface(name: str, label: str, kind: str):
    """A netview.Iface for the fake snapshot: the only thing the read needs
    one of, to tell a Wi-Fi card from a cable."""
    from xrayui.core.netview import Iface

    return Iface(name=name, label=label, kind=kind, up=True, ipv4="", ipv6="",
                 mtu=0, dns=[], is_ours=False)


def _fake_snapshot(monkeypatch, ifaces):
    from xrayui.core import netview

    monkeypatch.setattr(netview, "snapshot", lambda: netview.Snapshot(
        ifaces=ifaces, routes=[], default_iface="", warnings=[], errors=[]))
    return netview


SCUTIL_TWO_SERVICES = """  subKey [0] = State:/Network/Service/TUN/IPv4
  subKey [1] = State:/Network/Service/EN0/IPv4
<dictionary> {
  Addresses : <array> {
    0 : 10.96.0.3
  }
  InterfaceName : utun4
  Router : 10.96.0.3
}
<dictionary> {
  ARPResolvedHardwareAddress : 1c:61:b4:93:11:f9
  ARPResolvedIPAddress : 192.168.1.1
  Addresses : <array> {
    0 : 192.168.1.113
  }
  InterfaceName : en0
  Router : 192.168.1.1
}
"""


def test_macos_reads_the_gateway_mac_from_scutil_in_one_call(monkeypatch):
    """The neighbour table is hidden from a program without the Local Network
    permission, so the service dictionary is the answer -- and every `show`
    goes in the SAME scutil call as the `list`."""
    from xrayui.core import places

    monkeypatch.setattr(places, "IS_MAC", True)
    monkeypatch.setattr(sys, "platform", "darwin")
    ran = _fake_run(monkeypatch, {"scutil": SCUTIL_TWO_SERVICES})
    monkeypatch.setattr(places, "_mac_detect",
                        lambda: types.SimpleNamespace(alias="en0", ipv4="192.168.1.113",
                                                      gateway="192.168.1.1", index=None))
    _fake_snapshot(monkeypatch, [_iface("en0", "Wi-Fi", "wifi")])
    net = places.current()
    assert net.gateway_mac == "1c:61:b4:93:11:f9"
    assert places.fingerprint(net)
    # The `list` names the services, and every `show` goes in the SAME
    # script as the other -- one process for the whole read, not one per
    # service.
    scutil = [s for args, s in zip(ran, ran.stdin, strict=False) if args == ["scutil"]]
    assert len(scutil) == 2, scutil
    assert scutil[0] == "list State:/Network/Service/.*/IPv4\n"
    assert scutil[1].splitlines()[0] == "list State:/Network/Service/.*/IPv4"
    assert scutil[1].count("show State:/Network/Service/") == 2


def test_macos_scutil_is_first_and_arp_is_the_second_choice(monkeypatch):
    from xrayui.core import places

    monkeypatch.setattr(places, "IS_MAC", True)
    monkeypatch.setattr(sys, "platform", "darwin")
    ran = _fake_run(monkeypatch, lambda args, _k: (
        SCUTIL_TWO_SERVICES if args == ["scutil"] else
        "192.168.1.1 (192.168.1.1) at aa:bb:cc:dd:ee:ff on en0\n"
        if args[:2] == ["arp", "-n"] else ""))
    monkeypatch.setattr(places, "_mac_detect",
                        lambda: types.SimpleNamespace(alias="en0", ipv4="", gateway="192.168.1.1",
                                                      index=None))
    _fake_snapshot(monkeypatch, [_iface("en0", "Wi-Fi", "wifi")])
    # scutil answers it, so `arp` is never reached.
    assert places._mac_neighbor_mac("192.168.1.1", "en0") == "1c:61:b4:93:11:f9"
    assert not [args for args in ran if args[:2] == ["arp", "-n"]]

    # scutil has no such line: `arp` answers instead.
    monkeypatch.setattr(places, "_scutil_keys", lambda: [])
    assert places._mac_neighbor_mac("192.168.1.1", "en0") == "aa:bb:cc:dd:ee:ff"


def test_a_service_that_is_not_the_physical_interface_is_not_the_gateway(monkeypatch):
    from xrayui.core import places

    monkeypatch.setattr(sys, "platform", "darwin")
    # The utun block comes first and names a different address; the en0 one
    # is the gateway. Another interface's block must never answer for it.
    _fake_run(monkeypatch, {"scutil": SCUTIL_TWO_SERVICES})
    assert places._scutil_mac("192.168.1.1", "en0") == "1c:61:b4:93:11:f9"
    assert places._scutil_mac("192.168.1.1", "en5") == ""   # no such interface
    assert places._scutil_mac("10.96.0.3", "utun4") == ""   # no ARP line there
    assert places._scutil_mac("10.0.0.1", "en0") == ""      # another gateway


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
    _fake_snapshot(monkeypatch, [_iface("en0", "Wi-Fi", "wifi")])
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
    _fake_snapshot(monkeypatch, [_iface("en0", "Wi-Fi", "wifi")])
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
    _fake_snapshot(monkeypatch, [_iface("wlp2s0", "wlp2s0", "wifi")])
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
    _fake_snapshot(monkeypatch, [_iface("enp0s31f6", "enp0s31f6", "ethernet")])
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


# -- the real machine, macOS only -------------------------------------------
@pytest.mark.skipif(sys.platform != "darwin", reason="the real macOS network")
def test_a_real_mac_has_a_gateway_mac_and_a_fingerprint():
    """No fake at all: on a Mac with a default gateway on Wi-Fi or cable,
    current() finds the gateway's MAC and fingerprint() recognises it. The
    MAC itself is never printed -- only that it is there."""
    from xrayui.core import places

    net = places.current()
    assert net is not None and net.iface
    assert net.kind in ("wifi", "wired", "other")
    if places.IS_MAC:
        # A machine with a route out has a gateway, and scutil knows its MAC
        # without the Local Network permission.
        assert net.gateway_mac, "no gateway MAC on a Mac with a default route"
        assert places.fingerprint(net)
        # And the same network always gives the same fingerprint.
        assert places.fingerprint(places.current()) == places.fingerprint(net)


# -- the settings shape -------------------------------------------------------
def test_places_are_in_the_defaults_and_an_untouched_install_is_unchanged():
    from xrayui.core import settings

    assert settings.DEFAULTS["places"] == []
    assert settings.DEFAULTS["places_enabled"] is False
    # Both survive a load of a file that holds nothing else.
    loaded = settings._merge_and_clean({"language": "fa"})
    assert loaded["places"] == [] and loaded["places_enabled"] is False


def test_a_saved_places_list_is_kept_whole_by_the_loader():
    from xrayui.core import settings

    saved = {"places": [{"id": "1", "name": "Home", "kind": "home",
                         "networks": ["fp"], "profile_uid": "",
                         "auto_connect": True, "killswitch": False,
                         "firewall": False}],
             "places_enabled": True}
    loaded = settings._merge_and_clean(saved)
    assert loaded["places"] == saved["places"]      # a list, replaced wholesale
    assert loaded["places_enabled"] is True
