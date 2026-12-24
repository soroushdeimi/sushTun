"""Hotspot protection: the checks, the whole ruleset text, install and devices.

The ruleset is compared in full against the text nft must be given, because a
ruleset that merely "contains" the right line can still be in the wrong order
-- and here the order is the point: a blocked device has to be dropped before
the DHCP and DNS accepts, or it never is. The whole table is also loaded and
run in an isolated network (nftables 1.0.6), which is what found the two
lines the first build got wrong.

The real nft is not on this machine, so these tests do not check the syntax itself.
"""
from __future__ import annotations

import types

import pytest

from xrayui.core import hotspot_guard as guard

AP = "sushap0"
AP_SUBNET = "10.42.0.0/24"
HOME = ["192.0.2.0/24"]

# Every test builds on this: protection on, keep guests out of the home network.
BASE = {"enabled": True, "block_lan": True, "ranges": [], "ports": [],
        "domains": [], "devices": []}

# dnsmasq's lease file, as NetworkManager writes it for a shared connection:
# one line per lease, `<expiry> <mac> <ip> <hostname|*> <client-id|*>`, and one
# `duid` line per client that never gave a name.
LEASES = ("1700003600 aa:bb:cc:dd:ee:ff 10.42.0.7 phone 01:aa:bb:cc:dd:ee:ff\n"
          "1700003600 11:22:33:44:55:66 10.42.0.9 * 01:11:22:33:44:55:66\n"
          "1700000000 aa:bb:cc:dd:ee:ff\n")


def cfg(**over):
    return {**BASE, **over}


def _record(monkeypatch, *, has_nft=True, load_rc=0, load_err=""):
    """A fake proc.run: every argv is recorded, `nft -f -` gets the script."""
    ran: list[list[str]] = []
    loaded: list[str] = []

    def run(args, **kwargs):
        ran.append(list(args))
        rc, out, err = 0, "", ""
        if args[:2] == ["nft", "-f"]:
            rc = load_rc
            err = load_err
            loaded.append(kwargs.get("stdin") or "")
        return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)

    monkeypatch.setattr(guard.proc, "run", run)
    monkeypatch.setattr(guard.shutil, "which",
                        lambda name: "/usr/sbin/nft" if name == "nft" and has_nft else None)
    return ran, loaded


# -- problem(cfg): why it cannot be saved ------------------------------------
def test_a_good_setting_has_no_problem():
    assert guard.problem(cfg(ranges=["192.0.2.0/24"], ports=["25", "6881-6889/udp"],
                             domains=["example.com"],
                             devices=[{"mac": "aa:bb:cc:dd:ee:ff", "name": "Phone"}],
                             block_lan=False)) is None


@pytest.mark.parametrize("text,reason", [
    ("nonsense", "not an address range"),
    ("0.0.0.0/0", "the whole internet"),
    (AP_SUBNET, "the hotspot's own network"),
    ("10.42.0.0/16", "the hotspot's own network"),
])
def test_a_bad_range_names_the_line_and_the_reason(text, reason):
    why = guard.problem(cfg(ranges=[text]), AP_SUBNET)
    assert text in why and reason in why


@pytest.mark.parametrize("text,reason", [
    ("abc", "not a port"),
    ("70000", "between 1 and 65535"),
    ("443/icmp", "not a port"),
    ("9-2", "the wrong way around"),
])
def test_a_bad_port_names_the_line_and_the_reason(text, reason):
    why = guard.problem(cfg(ports=[text]))
    assert text in why and reason in why


@pytest.mark.parametrize("text,reason", [
    ("1.2.3.4", "an address, not a site name"),
    ("localhost", "not a site name"),
    ("two words", "not a site name"),
    ("ex ample.com", "not a site name"),
    ("ex#ample.com", "not a site name"),
    ("ex/ample.com", "not a site name"),
    ("ex\nample.com", "not a site name"),
])
def test_a_bad_site_names_the_line_and_the_reason(text, reason):
    why = guard.problem(cfg(domains=[text]))
    assert text in why and reason in why


def test_a_site_name_with_a_hyphen_or_a_digit_is_fine():
    assert guard.problem(cfg(domains=["my-site-2.example.com"])) is None


def test_a_persian_site_name_is_written_as_punycode():
    """The file dnsmasq reads is root-owned ASCII: an IDN has to be encoded."""
    assert guard.site_names(cfg(domains=["مثال.ir"])) == ["xn--mgbh0fb.ir"]


def test_a_device_without_a_mac_address_is_named():
    why = guard.problem(cfg(devices=[{"mac": "nope", "name": "Phone"}]))
    assert "nope" in why and "MAC address" in why


def test_a_device_that_is_not_a_dict_is_named():
    why = guard.problem(cfg(devices=["aa:bb:cc:dd:ee:ff"]))
    assert "aa:bb:cc:dd:ee:ff" in why


def test_problem_is_none_without_a_gateway_to_check_against():
    assert guard.problem(cfg(ranges=[AP_SUBNET])) is None


def test_a_setting_with_nothing_in_it_is_allowed():
    """On with every list empty is a valid, if useless, protection."""
    assert guard.problem(cfg(block_lan=False)) is None


# -- cleaned(cfg) -------------------------------------------------------------
def test_cleaned_deduplicates_and_normalises_and_keeps_the_order():
    got = guard.cleaned(cfg(
        ranges=["192.0.2.0/24", "192.0.2.0/24", "10.0.0.0/8", " 192.0.2.0/24 "],
        ports=["25", "25", " 443/udp "],
        domains=["Example.com", "example.com.", "EXAMPLE.COM"],
        devices=[{"mac": "AA:BB:CC:DD:EE:FF", "name": "a"},
                 {"mac": "aa:bb:cc:dd:ee:ff", "name": "b"},
                 {"mac": "11:22:33:44:55:66", "name": "c"}]))
    assert got["ranges"] == ["192.0.2.0/24", "10.0.0.0/8"]
    assert got["ports"] == ["25", "443/udp"]
    assert got["domains"] == ["example.com"]
    assert [d["mac"] for d in got["devices"]] == ["aa:bb:cc:dd:ee:ff", "11:22:33:44:55:66"]
    assert got["devices"][0]["name"] == "a"  # the first name of a MAC wins
    # The switches are untouched: cleaning is not a judgement about them.
    assert got["block_lan"] is True and got["enabled"] is True


def test_cleaned_drops_a_line_the_checks_refuse():
    got = guard.cleaned(cfg(ranges=["192.0.2.0/24", "nonsense"]))
    assert got["ranges"] == ["192.0.2.0/24"]


def test_a_bare_address_becomes_a_host_range():
    assert guard.cleaned(cfg(ranges=["192.0.2.5"]))["ranges"] == ["192.0.2.5/32"]


def test_lines_are_stripped_and_empty_ones_dropped():
    assert guard.lines({"ranges": [" 192.0.2.0/24 ", "", "  "]}, "ranges") == ["192.0.2.0/24"]
    assert guard.lines({"ranges": 7}, "ranges") == []


def test_a_page_text_box_reads_through_the_same_parser():
    """The page holds one text box per list; the setting holds a list."""
    assert guard.lines({"v": " 25 \n\n6881-6889/udp \n"}, "v") == ["25", "6881-6889/udp"]
    assert guard.lines({"v": ""}, "v") == []


# -- the ruleset --------------------------------------------------------------
def test_the_full_ruleset_with_every_kind_of_block():
    script = guard.build_script(
        cfg(ranges=["192.0.2.0/24", "2001:db8::/32"], ports=["25", "6881-6889/udp"],
            devices=[{"mac": "aa:bb:cc:dd:ee:ff", "name": "Phone"}]),
        AP, AP_SUBNET, HOME)
    assert script == """\
table inet sushtun_hotspot {
\tset lan4 { type ipv4_addr; flags interval; auto-merge; elements = { 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16, 100.64.0.0/10, 10.42.0.0/24, 192.0.2.0/24 } }
\tset lan6 { type ipv6_addr; flags interval; auto-merge; elements = { fc00::/7, fe80::/10 } }
\tset user4 { type ipv4_addr; flags interval; auto-merge; elements = { 192.0.2.0/24 } }
\tset user6 { type ipv6_addr; flags interval; auto-merge; elements = { 2001:db8::/32 } }
\tset macs { type ether_addr; elements = { aa:bb:cc:dd:ee:ff } }
\tset tports { type inet_service; flags interval; auto-merge; elements = { 25 } }
\tset uports { type inet_service; flags interval; auto-merge; elements = { 25, 6881-6889 } }
\tchain forward {
\t\ttype filter hook forward priority -5; policy accept;
\t\tiifname != "sushap0" return
\t\tether saddr @macs drop
\t\tip daddr @user4 drop
\t\tip daddr @lan4 drop
\t\tip6 daddr @lan6 drop
\t\tip6 daddr @user6 drop
\t\ttcp dport @tports drop
\t\tudp dport @uports drop
\t}
\tchain input {
\t\ttype filter hook input priority -5; policy accept;
\t\tiifname != "sushap0" return
\t\tether saddr @macs drop
\t\tudp dport { 67, 547 } accept
\t\tmeta l4proto { tcp, udp } th dport 53 accept
\t\ticmpv6 type { nd-router-solicit, nd-neighbor-solicit, nd-neighbor-advert } accept
\t\tct state established,related accept
\t\tdrop
\t}
}
"""


def test_the_user4_set_appears_only_when_a_range_was_blocked():
    script = guard.build_script(cfg(ranges=["192.0.2.0/24"]), AP)
    assert "set user4 {" in script and "ip daddr @user4 drop" in script
    # Only the two sets block_lan needs: nothing else is written.
    assert guard.build_script(cfg(), AP).count("\tset ") == 2


def test_a_set_is_written_only_when_it_has_elements():
    """An empty `elements = { }` is a syntax error in nftables 1.0.6."""
    script = guard.build_script(cfg(), AP, AP_SUBNET, HOME)
    assert "set macs" not in script and "ether saddr @macs" not in script
    assert "set tports" not in script and "tcp dport @tports" not in script
    assert "set uports" not in script and "udp dport @uports" not in script


def test_block_lan_only():
    script = guard.build_script(cfg(), AP, AP_SUBNET, HOME)
    assert script == """\
table inet sushtun_hotspot {
\tset lan4 { type ipv4_addr; flags interval; auto-merge; elements = { 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16, 100.64.0.0/10, 10.42.0.0/24, 192.0.2.0/24 } }
\tset lan6 { type ipv6_addr; flags interval; auto-merge; elements = { fc00::/7, fe80::/10 } }
\tchain forward {
\t\ttype filter hook forward priority -5; policy accept;
\t\tiifname != "sushap0" return
\t\tip daddr @lan4 drop
\t\tip6 daddr @lan6 drop
\t}
\tchain input {
\t\ttype filter hook input priority -5; policy accept;
\t\tiifname != "sushap0" return
\t\tudp dport { 67, 547 } accept
\t\tmeta l4proto { tcp, udp } th dport 53 accept
\t\ticmpv6 type { nd-router-solicit, nd-neighbor-solicit, nd-neighbor-advert } accept
\t\tct state established,related accept
\t\tdrop
\t}
}
"""


def test_only_a_blocked_device():
    """Without block_lan, INPUT keeps its accepts and drops nothing: only the
    device and the ports are blocked."""
    script = guard.build_script(
        cfg(block_lan=False, devices=[{"mac": "aa:bb:cc:dd:ee:ff", "name": "Phone"}]), AP)
    assert script == """\
table inet sushtun_hotspot {
\tset macs { type ether_addr; elements = { aa:bb:cc:dd:ee:ff } }
\tchain forward {
\t\ttype filter hook forward priority -5; policy accept;
\t\tiifname != "sushap0" return
\t\tether saddr @macs drop
\t}
\tchain input {
\t\ttype filter hook input priority -5; policy accept;
\t\tiifname != "sushap0" return
\t\tether saddr @macs drop
\t\tudp dport { 67, 547 } accept
\t\tmeta l4proto { tcp, udp } th dport 53 accept
\t\ticmpv6 type { nd-router-solicit, nd-neighbor-solicit, nd-neighbor-advert } accept
\t\tct state established,related accept
\t}
}
"""


def test_without_block_lan_a_blocked_port_is_still_dropped_on_input():
    script = guard.build_script(cfg(block_lan=False, ports=["25"]), AP)
    inbound = script.split("chain input {")[1]
    assert "tcp dport @tports drop" in inbound.split("\t}")[0]
    assert "\t\tdrop\n" not in inbound.split("\t}")[0]


def test_a_blocked_device_is_dropped_before_dhcp_and_dns():
    """The order is the whole point: an accept first and the device is back."""
    script = guard.build_script(
        cfg(ranges=["192.0.2.0/24"], devices=[{"mac": "aa:bb:cc:dd:ee:ff", "name": "p"}]), AP)
    lines = [ln.strip() for ln in script.split("chain forward {")[1].splitlines()
             if ln.strip()]
    assert lines.index("ether saddr @macs drop") == 2  # right after the interface check
    assert lines.index("ether saddr @macs drop") < lines.index("ip daddr @user4 drop")


def test_the_device_drop_comes_first_in_input_too():
    """A blocked device must not be let back in by the DHCP and DNS accepts."""
    script = guard.build_script(
        cfg(devices=[{"mac": "aa:bb:cc:dd:ee:ff", "name": "p"}]), AP)
    inbound = [ln.strip() for ln in script.split("chain input {")[1].splitlines()
               if ln.strip()]
    assert inbound.index("ether saddr @macs drop") == 2
    assert inbound.index("ether saddr @macs drop") < inbound.index(
        "udp dport { 67, 547 } accept")
    assert inbound.index("ether saddr @macs drop") < inbound.index(
        "meta l4proto { tcp, udp } th dport 53 accept")


def test_sites_are_answered_by_dnsmasq_and_forced_through_our_dns():
    """Nft cannot match a name, so dnsmasq answers "no such name" and
    the last rule sends the guest's own DNS elsewhere."""
    script = guard.build_script(cfg(domains=["example.com"]), AP, AP_SUBNET, HOME)
    assert "meta l4proto { tcp, udp } th dport { 53, 853 } drop" in script
    assert guard.build_script(cfg(), AP).count("{ 53, 853 }") == 0


def test_a_port_without_a_protocol_goes_into_both_sets():
    script = guard.build_script(cfg(ports=["25", "6881-6889/udp"]), AP)
    assert "set tports { type inet_service; flags interval; auto-merge; elements = { 25 } }" \
        in script
    assert "set uports { type inet_service; flags interval; auto-merge; " \
        "elements = { 25, 6881-6889 } }" in script


def test_a_tcp_port_is_blocked_for_both_families():
    """The sets are inet_service, so one entry covers IPv4 and IPv6 alike."""
    script = guard.build_script(cfg(ports=["443/tcp"]), AP)
    assert "elements = { 443 }" in script
    assert script.count("tcp dport @tports drop") == 1  # not one rule per family


def test_a_hostile_interface_name_is_refused():
    with pytest.raises(guard.GuardError, match="interface name"):
        guard.build_script(cfg(ranges=["192.0.2.0/24"]), 'we"ird')


def test_a_hostile_site_name_never_reaches_the_file():
    """A site line is written into a root-owned config file, so it cannot hold
    a quote, a newline or a comment marker."""
    names = guard.site_names(cfg(domains=['a"b', "c#d", "e f", "g.h"]))
    assert names == ["g.h"]


def test_off_or_nothing_to_block_writes_no_table():
    assert guard.build_script(cfg(enabled=False, ranges=["192.0.2.0/24"]), AP) == ""
    assert guard.build_script(cfg(ranges=["192.0.2.0/24"]), "") == ""


def test_a_bad_line_is_never_rendered_into_the_rules():
    script = guard.build_script(cfg(ranges=["192.0.2.0/24", "nonsense"]), AP)
    assert "nonsense" not in script
    assert "192.0.2.0/24" in script


def test_an_unknown_subnet_is_simply_not_blocked():
    script = guard.build_script(cfg(), AP, "not a subnet", ["also not one"])
    assert "10.0.0.0/8" in script
    assert "not a subnet" not in script


def test_the_uplink_own_subnet_is_blocked_too():
    """The host's services live on it, whether it is private or public."""
    script = guard.build_script(cfg(), AP, AP_SUBNET, ["203.0.113.0/24"])
    assert "203.0.113.0/24" in script.split("set lan4")[1].split("}")[0]


# -- install / remove ---------------------------------------------------------
def test_install_replaces_the_table_in_one_atomic_load(monkeypatch):
    """No separate delete first -- if the new table fails, the old one
    must still be there."""
    ran, loaded = _record(monkeypatch)
    guard.install(cfg(ranges=["192.0.2.0/24"]), AP, AP_SUBNET, HOME)
    assert [c[:2] for c in ran] == [["nft", "list"], ["nft", "-f"]]
    assert loaded == [guard.build_script(cfg(ranges=["192.0.2.0/24"]), AP, AP_SUBNET, HOME)]
    assert loaded[0].startswith("table inet sushtun_hotspot {")
    assert "\tdelete table inet sushtun_hotspot\n" in loaded[0]


def test_a_table_that_is_not_loaded_yet_is_not_deleted_first(monkeypatch):
    ran, loaded = _record(monkeypatch)
    monkeypatch.setattr(guard, "is_active", lambda: False)
    guard.install(cfg(ranges=["192.0.2.0/24"]), AP)
    assert [c[:2] for c in ran] == [["nft", "-f"]]
    assert "\tdelete table" not in loaded[0]


def test_install_without_nft_says_so_and_installs_nothing(monkeypatch):
    ran, loaded = _record(monkeypatch, has_nft=False)
    with pytest.raises(guard.GuardError, match="nftables"):
        guard.install(cfg(ranges=["192.0.2.0/24"]), AP)
    assert ran == [] and loaded == []


def test_install_says_what_nft_complained_about(monkeypatch):
    _record(monkeypatch, load_rc=1, load_err="\nError: syntax error\n")
    with pytest.raises(guard.GuardError, match="syntax error"):
        guard.install(cfg(ranges=["192.0.2.0/24"]), AP)


def test_nothing_is_installed_when_there_is_nothing_to_block(monkeypatch):
    """The old table is the thing that would stay loaded, so it
    goes instead. `nft -f -` is only for a table there is something to write."""
    ran, loaded = _record(monkeypatch)
    guard.install(cfg(enabled=False, ranges=["192.0.2.0/24"]), AP)
    assert loaded == []
    assert ran == [["nft", "delete", "table", "inet", "sushtun_hotspot"]]


def test_no_table_is_loaded_for_a_hotspot_that_never_started(monkeypatch):
    """No interface means no table at all, protection on or off: the check
    has nothing to take down and says nothing."""
    ran, loaded = _record(monkeypatch)
    guard.install(cfg(ranges=["192.0.2.0/24"]), "")
    assert ran == [] and loaded == []


def test_protection_off_writes_no_site_file(monkeypatch, tmp_path):
    """Dnsmasq must stop answering a name the guest may reach
    again, so the file goes with the switch."""
    written = guard.write_sites(cfg(domains=["example.com"]), tmp_path)
    assert written is not None
    assert guard.site_names(cfg(enabled=False, domains=["example.com"])) == []
    assert guard.write_sites(cfg(enabled=False, domains=["example.com"]), tmp_path) is None
    assert not written.exists()


def test_remove_deletes_the_table_and_is_idempotent_without_nft(monkeypatch):
    ran, _loaded = _record(monkeypatch)
    guard.remove()
    assert ran == [["nft", "delete", "table", "inet", "sushtun_hotspot"]]
    ran.clear()
    _record(monkeypatch, has_nft=False)
    guard.remove()
    assert ran == []


# -- the dnsmasq config file --------------------------------------------------
def test_the_site_file_has_one_address_line_per_site(monkeypatch, tmp_path):
    written = guard.write_sites(cfg(domains=["Example.com", "sub.example.com"]), tmp_path)
    assert written == tmp_path / "sushtun-guard.conf"
    assert written.read_text(encoding="utf-8") == (
        "# Written by sushTun for the hotspot; do not edit.\n"
        "address=/example.com/\n"
        "address=/sub.example.com/\n")


def test_the_site_file_is_removed_with_the_sites(monkeypatch, tmp_path):
    written = guard.write_sites(cfg(domains=["example.com"]), tmp_path)
    assert written.exists()
    guard.remove_sites(tmp_path)
    assert not written.exists()
    guard.remove_sites(tmp_path)  # idempotent


def test_a_site_list_that_is_empty_leaves_no_file(monkeypatch, tmp_path):
    written = guard.write_sites(cfg(domains=["example.com"]), tmp_path)
    guard.write_sites(cfg(), tmp_path)
    assert not written.exists()


def test_only_our_own_file_is_touched(monkeypatch, tmp_path):
    """The directory is NetworkManager's: another file must survive."""
    other = tmp_path / "other.conf"
    other.write_text("address=/keep.me/\n", encoding="utf-8")
    guard.write_sites(cfg(domains=["example.com"]), tmp_path)
    guard.remove_sites(tmp_path)
    assert other.read_text(encoding="utf-8") == "address=/keep.me/\n"


def test_a_persian_site_is_written_as_punycode(monkeypatch, tmp_path):
    written = guard.write_sites(cfg(domains=["مثال.ir"]), tmp_path)
    assert "address=/xn--mgbh0fb.ir/" in written.read_text(encoding="utf-8")


# -- joined devices -----------------------------------------------------------
def _lease_file(tmp_path, text, name="dnsmasq-sushap0.leases") -> str:
    (tmp_path / name).write_text(text, encoding="utf-8")
    return str(tmp_path / "dnsmasq-{iface}.leases")


def test_joined_devices_come_from_the_lease_file(monkeypatch, tmp_path):
    monkeypatch.setattr(guard, "LEASE", _lease_file(tmp_path, LEASES))
    _record(monkeypatch)
    assert guard.devices(AP) == [
        {"name": "phone", "ip": "10.42.0.7", "mac": "aa:bb:cc:dd:ee:ff"},
        {"name": "", "ip": "10.42.0.9", "mac": "11:22:33:44:55:66"},
    ]


def test_the_duid_line_and_a_short_line_are_ignored(monkeypatch, tmp_path):
    """The third line of LEASES holds a client id, not an address: not a lease,
    and skipped rather than shown as a device with no IP."""
    monkeypatch.setattr(guard, "LEASE", _lease_file(tmp_path, LEASES))
    _record(monkeypatch)
    assert [d["ip"] for d in guard.devices(AP)] == ["10.42.0.7", "10.42.0.9"]


def test_joined_devices_fall_back_to_the_neighbour_table(monkeypatch, tmp_path):
    monkeypatch.setattr(guard, "LEASE", str(tmp_path / "missing.leases"))
    ran, _loaded = _record(monkeypatch)
    monkeypatch.setattr(guard.proc, "run",
                        lambda args, **k: (ran.append(list(args)),
                                           types.SimpleNamespace(
                                               returncode=0,
                                               stdout='[{"dst": "10.42.0.8", '
                                                      '"lladdr": "DE:AD:BE:EF:00:01", '
                                                      '"state": "REACHABLE"}]'))[1])
    assert guard.devices(AP) == [{"name": "", "ip": "10.42.0.8", "mac": "de:ad:be:ef:00:01"}]


def test_a_failed_neighbour_entry_is_not_a_device(monkeypatch, tmp_path):
    """An entry the kernel never answered for is a guess, not a device."""
    monkeypatch.setattr(guard, "LEASE", str(tmp_path / "missing.leases"))
    _record(monkeypatch)
    monkeypatch.setattr(guard.proc, "run",
                        lambda args, **k: types.SimpleNamespace(
                            returncode=0,
                            stdout='[{"dst": "10.42.0.8", "lladdr": "de:ad:be:ef:00:01", '
                                   '"state": "INCOMPLETE"}]'))
    assert guard.devices(AP) == []


def test_a_neighbour_already_in_the_lease_file_is_not_listed_twice(monkeypatch, tmp_path):
    monkeypatch.setattr(guard, "LEASE", _lease_file(tmp_path, LEASES))
    _record(monkeypatch)
    monkeypatch.setattr(guard.proc, "run",
                        lambda args, **k: types.SimpleNamespace(
                            returncode=0,
                            stdout='[{"dst": "10.42.0.7", "lladdr": "aa:bb:cc:dd:ee:ff", '
                                   '"state": "REACHABLE"}]'))
    assert [d["mac"] for d in guard.devices(AP)] == ["aa:bb:cc:dd:ee:ff",
                                                     "11:22:33:44:55:66"]


def test_a_neighbour_table_that_says_nothing_lists_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(guard, "LEASE", str(tmp_path / "missing.leases"))
    _record(monkeypatch)
    monkeypatch.setattr(guard.proc, "run",
                        lambda args, **k: types.SimpleNamespace(returncode=0, stdout="not json"))
    assert guard.devices(AP) == []


def test_named_maps_a_blocked_mac_to_its_name():
    assert guard.named(cfg(devices=[{"mac": "aa:bb:cc:dd:ee:ff", "name": "Phone"},
                                    {"mac": "11:22:33:44:55:66", "name": ""}])) == \
        {"aa:bb:cc:dd:ee:ff": "Phone"}
