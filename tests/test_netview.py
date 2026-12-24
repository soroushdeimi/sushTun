"""core/netview.py: the parsers, ownership, default-interface, the page warnings
and conflicts, all over canned command text. No system command runs; every
parser is a pure function of text, so the fixtures below are the whole contract.
"""
from __future__ import annotations

import types

from xrayui.core import netview as nv
from xrayui.core import proc

# Real-shaped `ip -j -d addr show` output: a loopback, a Wi-Fi link, a docker
# bridge, a wireguard tunnel and the sushTun TUN device. linkinfo.info_kind is
# what tells wireguard/tun/bridge/veth/docker apart.
_ADDR = """[
 {"ifindex":1,"ifname":"lo","mtu":65536,"flags":["LOOPBACK","UP","LOWER_UP","RUNNING"],"operstate":"UNKNOWN","link_type":"loopback","addr_info":[{"family":"inet","prefixlen":8,"local":"127.0.0.1"},{"family":"inet6","prefixlen":128,"local":"::1"}]},
 {"ifindex":2,"ifname":"wlp2s0","mtu":1500,"flags":["BROADCAST","MULTICAST","UP","LOWER_UP"],"operstate":"UP","link_type":"ether","addr_info":[{"family":"inet","prefixlen":24,"local":"192.168.1.50"},{"family":"inet6","prefixlen":64,"local":"fe80::abcd"}]},
 {"ifindex":3,"ifname":"docker0","mtu":1500,"flags":["BROADCAST","MULTICAST","UP"],"operstate":"DOWN","link_type":"bridge","linkinfo":{"info_kind":"bridge","info_data":[]},"addr_info":[{"family":"inet","prefixlen":16,"local":"172.17.0.1"}]},
 {"ifindex":4,"ifname":"wg0","mtu":1420,"flags":["UP"],"operstate":"UNKNOWN","link_type":"none","linkinfo":{"info_kind":"wireguard","info_data":[]},"addr_info":[{"family":"inet","prefixlen":32,"local":"10.66.0.1"}]},
 {"ifindex":5,"ifname":"xray0","mtu":1420,"flags":["UP","LOWER_UP","POINTOPOINT","NOARP"],"operstate":"UNKNOWN","link_type":"none","linkinfo":{"info_kind":"tun","info_data":[]},"addr_info":[{"family":"inet","prefixlen":30,"local":"172.19.0.2"}]},
 {"ifindex":6,"ifname":"tun0","mtu":1500,"flags":["UP","LOWER_UP"],"operstate":"UP","link_type":"none","linkinfo":{"info_kind":"tun","info_data":[]},"addr_info":[{"family":"inet","prefixlen":16,"local":"10.8.0.2"}]}
]"""

_ROUTE_V4 = """[
 {"dst":"default","gateway":"192.168.1.1","dev":"wlp2s0","metric":600},
 {"dst":"192.168.1.0/24","dev":"wlp2s0","scope":"link","metric":100},
 {"dst":"0.0.0.0/1","dev":"xray0","metric":0},
 {"dst":"128.0.0.0/1","dev":"xray0","metric":0},
 {"dst":"10.20.0.0/16","dev":"tun0","metric":50}
]"""

_ROUTE_V6 = '[{"dst":"default","gateway":"fe80::1","dev":"wlp2s0","metric":1024}]'

_RESOLVCTL = "Link 2 (wlp2s0): 192.168.1.1 1.1.1.1\nLink 3 (xray0): 172.19.0.1\n"


def _fake(monkeypatch, *, platform="linux", run=None, powershell=None):
    """Route every command netview runs to a canned reply."""
    monkeypatch.setattr(nv, "IS_MAC", platform == "darwin")
    monkeypatch.setattr(nv, "IS_WIN", platform == "win32")
    calls: list[list[str]] = []

    def fake_run(args, **_k):
        calls.append(list(args))
        if run is not None:
            return run(args)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(proc, "run", fake_run)
    if powershell is not None:
        monkeypatch.setattr(proc, "powershell", powershell)
    return calls


def _addr_run(stdout: str):
    def run(args):
        if "addr" in args:
            return types.SimpleNamespace(returncode=0, stdout=stdout, stderr="")
        if "route" in args:
            out = _ROUTE_V6 if "-6" in args else _ROUTE_V4
            return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
        return types.SimpleNamespace(returncode=0, stdout=_RESOLVCTL, stderr="")
    return run


# -- Linux address parsing ----------------------------------------------------
def test_linux_addresses_carry_kind_up_mtu_and_family():
    rows = {r["name"]: r for r in nv.parse_ip_addr(_ADDR)}
    assert rows["lo"]["kind"] == "loopback"
    assert rows["wlp2s0"]["kind"] == "wifi"
    assert rows["wlp2s0"]["up"] is True
    assert rows["wlp2s0"]["mtu"] == 1500
    assert rows["wlp2s0"]["ipv4"] == "192.168.1.50"
    assert rows["wlp2s0"]["ipv6"] == "fe80::abcd"
    # linkinfo.info_kind wins over link_type: wireguard and tun are tunnels.
    assert rows["wg0"]["kind"] == "vpn"
    assert rows["xray0"]["kind"] == "vpn"
    # A bridge (docker) is virtual; operstate DOWN makes it not up.
    assert rows["docker0"]["kind"] == "virtual"
    assert rows["docker0"]["up"] is False


def test_up_is_up_flag_and_not_down_operstate():
    text = ('[{"ifname":"eth0","flags":["UP","LOWER_UP"],"operstate":"DOWN",'
            '"link_type":"ether","addr_info":[]}]')
    assert nv.parse_ip_addr(text)[0]["up"] is False
    text = ('[{"ifname":"eth0","flags":["UP"],"operstate":"UP",'
            '"link_type":"ether","addr_info":[]}]')
    assert nv.parse_ip_addr(text)[0]["up"] is True


def test_malformed_addr_json_yields_nothing():
    assert nv.parse_ip_addr("not json") == []
    assert nv.parse_ip_addr("") == []
    assert nv.parse_ip_addr('{"ifname": "lo"}') == []  # an object, not a list


# -- Linux route parsing ------------------------------------------------------
def test_route_parsing_keeps_gateway_and_metric():
    rows = nv.parse_ip_route(_ROUTE_V4)
    default = next(r for r in rows if r["dest"] == "default")
    assert default["gateway"] == "192.168.1.1"
    assert default["metric"] == 600
    assert default["iface"] == "wlp2s0"


def test_local_broadcast_multicast_anycast_routes_are_dropped():
    text = ('[{"dst":"127.0.0.0/8","type":"local","dev":"lo"},'
            '{"dst":"192.168.1.255","type":"broadcast","dev":"wlp2s0"},'
            '{"dst":"224.0.0.0/4","type":"multicast","dev":"wlp2s0"},'
            '{"dst":"192.0.2.0/24","type":"anycast","dev":"wlp2s0"},'
            '{"dst":"192.168.1.0/24","dev":"wlp2s0"}]')
    dests = {r["dest"] for r in nv.parse_ip_route(text)}
    assert dests == {"192.168.1.0/24"}


def test_blackhole_route_is_kept_and_marked():
    text = '[{"dst":"0.0.0.0/1","type":"blackhole","metric":1000,"table":"main"}]'
    rows = nv.parse_ip_route(text)
    assert rows[0]["type"] == "blackhole"
    routes = nv._build_routes(rows, {"xray0": "vpn"})
    assert routes[0].blocked is True


def test_route_carries_type_and_table():
    text = '[{"dst":"192.0.2.0/24","dev":"eth0","table":"5170","type":"unicast"}]'
    rows = nv.parse_ip_route(text)
    assert rows[0]["table"] == "5170"
    assert rows[0]["type"] == "unicast"


def test_malformed_route_json_yields_nothing():
    assert nv.parse_ip_route("oops") == []


def test_resolvectl_dns_maps_link_to_servers():
    dns = nv.parse_resolvectl_dns(_RESOLVCTL)
    assert dns["wlp2s0"] == ["192.168.1.1", "1.1.1.1"]
    assert dns["xray0"] == ["172.19.0.1"]


# -- ownership ----------------------------------------------------------------
def test_our_device_is_sushtun_regardless_of_prefix():
    assert nv.owner_of("0.0.0.0/1", "xray0", "vpn") == "sushtun"
    assert nv.owner_of("128.0.0.0/1", "xray0", "vpn") == "sushtun"
    assert nv.owner_of("0.0.0.0/2", "utun233", "vpn") == "sushtun"
    assert nv.owner_of("::/1", "xray0", "vpn") == "sushtun"


def test_a_vpn_interface_is_another_vpn_regardless_of_prefix():
    assert nv.owner_of("0.0.0.0/0", "tun0", "vpn") == "vpn"
    assert nv.owner_of("10.8.0.0/16", "tun0", "vpn") == "vpn"
    assert nv.owner_of("0.0.0.0/1", "tun0", "vpn") == "vpn"


def test_a_physical_interface_is_system_even_for_a_default():
    assert nv.owner_of("0.0.0.0/0", "wlp2s0", "wifi") == "system"
    assert nv.owner_of("default", "en0", "ethernet") == "system"
    assert nv.owner_of("192.168.1.0/24", "wlp2s0", "wifi") == "system"


def test_blackhole_on_our_prefix_or_uplink_table_is_sushtun():
    # A blackhole on one of our split prefixes.
    routes = nv._build_routes(
        [{"dest": "0.0.0.0/1", "type": "blackhole", "table": "main",
          "iface": "lo", "metric": 1000, "gateway": ""}], {})
    assert routes[0].owner == "sushtun"
    # Any route in the Linux uplink table (KILLSWITCH_TABLE = 5170).
    routes = nv._build_routes(
        [{"dest": "192.168.1.0/24", "type": "unicast", "table": "5170",
          "iface": "eth0", "metric": 100, "gateway": ""}], {"eth0": "ethernet"})
    assert routes[0].owner == "sushtun"


# -- the default interface ----------------------------------------------------
def test_default_iface_prefers_the_tunnel_over_the_physical_default():
    kinds = {"xray0": "vpn", "wlp2s0": "wifi", "tun0": "vpn"}
    routes = nv._build_routes(nv.parse_ip_route(_ROUTE_V4)
                              + nv.parse_ip_route(_ROUTE_V6), kinds)
    # The /1 pair on xray0 outranks the /0 on wlp2s0 by longest-prefix match.
    assert nv._default_iface(routes, []) == "xray0"


def test_default_iface_breaks_ties_by_lowest_metric_either_order():
    # The kill switch leaves 0.0.0.0/2 twice: our device at a low metric and a
    # blackhole at a high one. Whichever row comes first, the low-metric one
    # wins -- not the first row.
    kinds = {"xray0": "vpn", "wlp2s0": "wifi"}
    low = {"dest": "0.0.0.0/2", "gateway": "", "iface": "xray0", "metric": 0,
           "type": "unicast", "table": "main"}
    black = {"dest": "0.0.0.0/2", "gateway": "", "iface": "", "metric": 1000,
             "type": "blackhole", "table": "main"}
    for rows in ([black, low], [low, black]):
        routes = nv._build_routes(rows, kinds)
        assert nv._default_iface(routes, []) == "xray0"


def test_default_route_reports_a_winning_blackhole_as_blocked():
    # Only a blackhole covers 1.1.1.1: the winner is blocked.
    kinds = {"wlp2s0": "wifi"}
    routes = nv._build_routes(
        [{"dest": "0.0.0.0/2", "gateway": "", "iface": "", "metric": 1000,
          "type": "blackhole", "table": "main"}], kinds)
    winner = nv.default_route(routes, [])
    assert winner is not None and winner.blocked is True
    # A real route wins over the blackhole: not blocked.
    routes = nv._build_routes(
        [{"dest": "0.0.0.0/2", "gateway": "", "iface": "", "metric": 1000,
          "type": "blackhole", "table": "main"},
         {"dest": "0.0.0.0/2", "gateway": "", "iface": "xray0", "metric": 0,
          "type": "unicast", "table": "main"}], {"xray0": "vpn"})
    winner = nv.default_route(routes, [])
    assert winner is not None and winner.blocked is False


def test_default_iface_is_empty_with_no_routes():
    assert nv._default_iface([], []) == ""


# -- macOS parsers ------------------------------------------------------------
_NETSTAT = """Routing tables

Internet:
Destination        Gateway            Flags               Netif Expire
0/2                link#25            UScg              utun233
default            192.168.1.1        UGScg                 en0
64/2               link#25            USc               utun233
127                127.0.0.1          UCS                   lo0
128.0/2            link#25            USc               utun233
169.254            link#14            UCS                   en0      !
192.0.0/2          link#25            USc               utun233
192.168.1          link#14            UCS                   en0      !
default            link#24            UCSIg               utun4

Internet6:
Destination                             Gateway                                 Flags               Netif Expire
default                                 fe80::%utun0                            UGcIg               utun0
"""


def test_netstat_short_forms_expand_to_cidr():
    rows = nv.parse_netstat_routes(_NETSTAT)
    dests = {r["dest"] for r in rows}
    assert "0.0.0.0/2" in dests
    assert "128.0.0.0/2" in dests
    assert "192.0.0.0/2" in dests
    assert "127.0.0.0/8" in dests
    assert "169.254.0.0/16" in dests
    assert "192.168.1.0/24" in dests
    # The plain (non-scoped) en0 default is present.
    plain = [r for r in rows if r["dest"] == "0.0.0.0/0" and "I" not in r["flags"]]
    assert plain and plain[0]["iface"] == "en0"


def test_netstat_keeps_the_flags_for_the_scoped_filter():
    # The interface-scoped utun4 default carries the I flag; the plain en0
    # default does not.
    scoped = [r for r in nv.parse_netstat_routes(_NETSTAT)
              if r["dest"] == "0.0.0.0/0" and "I" in r["flags"]]
    plain = [r for r in nv.parse_netstat_routes(_NETSTAT)
             if r["dest"] == "0.0.0.0/0" and "I" not in r["flags"]]
    assert scoped and scoped[0]["iface"] == "utun4"
    assert plain and plain[0]["iface"] == "en0"


def test_netstat_keeps_the_v6_section_separate():
    rows = nv.parse_netstat_routes(_NETSTAT)
    v6 = [r for r in rows if ":" in r["dest"]]
    assert any(r["dest"] == "::/0" for r in v6)


def test_ifconfig_reads_flags_mtu_and_addresses():
    text = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
\tinet6 ::1 prefixlen 128
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tether 02:00:00:00:00:00
\tinet 192.168.1.20 netmask 0xffffff00 broadcast 192.168.1.255
\tstatus: active
"""
    rows = {r["name"]: r for r in nv.parse_ifconfig(text)}
    assert rows["lo0"]["kind"] == "loopback"
    assert rows["lo0"]["mtu"] == 16384
    assert rows["lo0"]["ipv4"] == "127.0.0.1"
    assert rows["en0"]["kind"] == "wifi"
    assert rows["en0"]["up"] is True
    assert rows["en0"]["ipv4"] == "192.168.1.20"


def test_utun_is_vpn_only_with_a_real_address():
    # A utun with an IPv4 address is a VPN.
    text = ("utun5: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1280\n"
            "\tinet 10.8.0.3 --> 10.8.0.3 netmask 0xffffffff\n")
    assert nv.parse_ifconfig(text)[0]["kind"] == "vpn"
    # A utun with only a link-local IPv6 address is virtual.
    text = ("utun0: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1380\n"
            "\tinet6 fe80::1%utun0 prefixlen 64 scopeid 0x12\n")
    assert nv.parse_ifconfig(text)[0]["kind"] == "virtual"
    # A utun with a non-link-local IPv6 address is a VPN.
    text = ("utun7: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1280\n"
            "\tinet6 fd00::1 prefixlen 64\n")
    assert nv.parse_ifconfig(text)[0]["kind"] == "vpn"


def test_hardware_ports_map_device_to_port():
    text = """Hardware Port: Wi-Fi
Device: en0
Ethernet Address: 02:00:00:00:00:01

Hardware Port: Thunderbolt Bridge
Device: bridge0
Ethernet Address: 02:00:00:00:00:00
"""
    ports = nv.parse_hardware_ports(text)
    assert ports["en0"] == "Wi-Fi"
    assert ports["bridge0"] == "Thunderbolt Bridge"


# -- Windows parser -----------------------------------------------------------
def test_windows_json_parser_reads_adapters_routes_and_dns():
    import json
    blob = {
        "adapters": [
            {"Name": "Wi-Fi", "InterfaceIndex": 12, "Status": "Up",
             "InterfaceDescription": "Broadcom 802.11ac"},
            {"Name": "xray0", "InterfaceIndex": 42, "Status": "Up",
             "InterfaceDescription": "WAN Miniport (TUN)"},
        ],
        "addresses": [
            # [string]$_.AddressFamily prints "IPv4"/"IPv6", not "2"/"23".
            {"InterfaceIndex": 12, "IPAddress": "192.168.1.50",
             "PrefixLength": 24, "AddressFamily": "IPv4"},
            {"InterfaceIndex": 42, "IPAddress": "172.19.0.2",
             "PrefixLength": 30, "AddressFamily": "IPv4"},
        ],
        "routes": [
            {"DestinationPrefix": "0.0.0.0/0", "NextHop": "192.168.1.1",
             "InterfaceIndex": 12, "RouteMetric": "50", "InterfaceAlias": "Wi-Fi"},
        ],
        "dns": [
            {"InterfaceIndex": 12, "InterfaceAlias": "Wi-Fi",
             "ServerAddresses": ["192.168.1.1"]},
        ],
    }
    ifaces, routes, dns = nv.parse_windows_snapshot(json.dumps(blob))
    by_name = {f["name"]: f for f in ifaces}
    assert by_name["Wi-Fi"]["kind"] == "wifi"
    assert by_name["Wi-Fi"]["ipv4"] == "192.168.1.50"
    assert by_name["Wi-Fi"]["dns"] == ["192.168.1.1"]
    assert by_name["xray0"]["is_ours"] is True
    assert routes[0]["dest"] == "0.0.0.0/0"
    assert routes[0]["metric"] == 50
    assert dns["Wi-Fi"] == ["192.168.1.1"]


def test_windows_accepts_numeric_address_family():
    import json
    blob = {"adapters": [{"Name": "Wi-Fi", "InterfaceIndex": 12, "Status": "Up",
                          "InterfaceDescription": "802.11"}],
            "addresses": [{"InterfaceIndex": 12, "IPAddress": "192.168.1.50",
                           "AddressFamily": "2"}],
            "routes": [], "dns": []}
    ifaces, _routes, _dns = nv.parse_windows_snapshot(json.dumps(blob))
    assert ifaces[0]["ipv4"] == "192.168.1.50"


def test_windows_accepts_a_one_item_object_instead_of_a_list():
    # ConvertTo-Json turns a one-item list into a bare object.
    import json
    blob = {"adapters": {"Name": "Wi-Fi", "InterfaceIndex": 12, "Status": "Up",
                         "InterfaceDescription": "802.11"},
            "addresses": {"InterfaceIndex": 12, "IPAddress": "192.168.1.50",
                          "AddressFamily": "IPv4"},
            "routes": {"DestinationPrefix": "0.0.0.0/0", "NextHop": "192.168.1.1",
                       "InterfaceAlias": "Wi-Fi", "RouteMetric": "50"},
            "dns": {"InterfaceAlias": "Wi-Fi",
                    "ServerAddresses": "192.168.1.1"}}
    ifaces, routes, dns = nv.parse_windows_snapshot(json.dumps(blob))
    assert ifaces[0]["name"] == "Wi-Fi"
    assert ifaces[0]["ipv4"] == "192.168.1.50"
    assert routes[0]["dest"] == "0.0.0.0/0"
    assert dns["Wi-Fi"] == ["192.168.1.1"]


def test_windows_bad_json_yields_empty():
    assert nv.parse_windows_json("not json") == {}
    # The second element is a list, never a dict.
    assert nv.parse_windows_snapshot("[]") == ([], [], {})
    ifaces, routes, dns = nv.parse_windows_snapshot("not json")
    assert ifaces == [] and routes == [] and dns == {}


# -- snapshot (faked commands) ------------------------------------------------
def test_linux_snapshot_assembles_everything(monkeypatch):
    _fake(monkeypatch, run=_addr_run(_ADDR))
    snap = nv.snapshot()
    assert snap.errors == []
    assert snap.default_iface == "xray0"
    by_name = {i.name: i for i in snap.ifaces}
    assert by_name["wlp2s0"].dns == ["192.168.1.1", "1.1.1.1"]
    assert by_name["xray0"].is_ours is True
    owners = {r.dest: r.owner for r in snap.routes}
    assert owners["0.0.0.0/1"] == "sushtun"
    # wlp2s0 is Wi-Fi, so its default is the system's, not a VPN's.
    assert owners["0.0.0.0/0"] == "system"
    # tun0 is a VPN interface, so its 10.20.0.0/16 is another VPN's.
    assert owners["10.20.0.0/16"] == "vpn"


def test_a_failing_command_is_an_error_not_a_crash(monkeypatch):
    def run(args):
        if "addr" in args:
            return types.SimpleNamespace(returncode=1, stdout="", stderr="boom")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    _fake(monkeypatch, run=run)
    snap = nv.snapshot()
    assert snap.errors == ["ip: exit 1"]
    assert snap.ifaces == []


def test_a_timeout_is_an_error_too(monkeypatch):
    import subprocess

    def run(args):
        raise subprocess.TimeoutExpired(args, 10)

    _fake(monkeypatch, run=run)
    snap = nv.snapshot()
    assert snap.errors and "timed out" in snap.errors[0]
    assert snap.ifaces == []


def test_macos_snapshot_skips_the_scoped_routes(monkeypatch):
    def run(args):
        if args == ["ifconfig"]:
            return types.SimpleNamespace(returncode=0, stdout=_MAC_IFCONFIG,
                                         stderr="")
        if args == ["netstat", "-rn"]:
            return types.SimpleNamespace(returncode=0, stdout=_NETSTAT, stderr="")
        if args == ["scutil", "--dns"]:
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    _fake(monkeypatch, platform="darwin", run=run)
    snap = nv.snapshot()
    # The interface-scoped utun4 default (I flag) is gone; the plain en0 one is
    # the only default left.
    defaults = [r for r in snap.routes if r.dest == "0.0.0.0/0"]
    assert len(defaults) == 1
    assert defaults[0].iface == "en0"


_MAC_IFCONFIG = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tether 02:00:00:00:00:00
\tinet 192.168.1.20 netmask 0xffffff00 broadcast 192.168.1.255
\tstatus: active
utun233: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1420
\tinet 169.254.10.2 --> 169.254.10.1 netmask 0xfffffffc
utun0: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1380
\tinet6 fe80::1%utun0 prefixlen 64 scopeid 0x12
"""


# -- page warnings ------------------------------------------------------------
def test_a_foreign_vpn_owning_a_default_warns():
    kinds = {"tun0": "vpn", "wlp2s0": "wifi"}
    routes = nv._build_routes(nv.parse_ip_route(
        '[{"dst":"0.0.0.0/0","gateway":"10.8.0.1","dev":"tun0","metric":50},'
        '{"dst":"192.168.1.0/24","dev":"wlp2s0","scope":"link"}]'), kinds)
    snap = nv.Snapshot(
        [nv.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                  [], False),
         nv.Iface("tun0", "tun0", "vpn", True, "10.8.0.2", "", 1500, [], False)],
        routes, "tun0", [], [])
    problems = nv.page_warnings(snap)
    assert any(p.kind == "second-default" for p in problems)


def test_a_normal_machine_has_nothing_to_warn():
    kinds = {"wlp2s0": "wifi", "xray0": "vpn"}
    routes = nv._build_routes(nv.parse_ip_route(_ROUTE_V4), kinds)
    snap = nv.Snapshot(
        [nv.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                  [], False),
         nv.Iface("xray0", "xray0", "vpn", True, "172.19.0.2", "", 1420, [], True)],
        routes, "xray0", [], [])
    # The LAN route and the tunnel's own routes say nothing.
    assert nv.page_warnings(snap) == []


def test_a_foreign_vpn_route_overlapping_the_lan_warns():
    kinds = {"tun0": "vpn", "wlp2s0": "wifi"}
    routes = nv._build_routes(nv.parse_ip_route(
        '[{"dst":"192.168.0.0/16","dev":"tun0","metric":50},'
        '{"dst":"192.168.1.0/24","dev":"wlp2s0","scope":"link"}]'), kinds)
    snap = nv.Snapshot(
        [nv.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                  [], False),
         nv.Iface("tun0", "tun0", "vpn", True, "10.8.0.2", "", 1500, [], False)],
        routes, "", [], [])
    problems = nv.page_warnings(snap)
    assert any(p.kind == "lan-overlap" for p in problems)


def test_two_foreign_vpns_on_the_same_prefix_warn():
    kinds = {"tun0": "vpn", "tun1": "vpn", "wlp2s0": "wifi"}
    routes = nv._build_routes(nv.parse_ip_route(
        '[{"dst":"10.20.0.0/16","dev":"tun0","metric":50},'
        '{"dst":"10.20.0.0/16","dev":"tun1","metric":60},'
        '{"dst":"192.168.1.0/24","dev":"wlp2s0","scope":"link"}]'), kinds)
    snap = nv.Snapshot(
        [nv.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                  [], False),
         nv.Iface("tun0", "tun0", "vpn", True, "10.8.0.2", "", 1500, [], False),
         nv.Iface("tun1", "tun1", "vpn", True, "10.9.0.2", "", 1500, [], False)],
        routes, "", [], [])
    problems = nv.page_warnings(snap)
    assert any(p.kind == "vpn-overlap" for p in problems)


# -- conflicts (the lanes work) -----------------------------------------------
def test_second_default_only_for_a_vpn_owned_default():
    kinds = {"tun0": "vpn", "wlp2s0": "wifi"}
    routes = nv._build_routes(nv.parse_ip_route(
        '[{"dst":"0.0.0.0/0","gateway":"10.8.0.1","dev":"tun0","metric":50},'
        '{"dst":"192.168.1.0/24","dev":"wlp2s0","scope":"link"}]'), kinds)
    snap = nv.Snapshot(
        [nv.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                  [], False),
         nv.Iface("tun0", "tun0", "vpn", True, "10.8.0.2", "", 1500, [], False)],
        routes, "tun0", [], [])
    problems = nv.conflicts(snap, ["0.0.0.0/0"])
    assert any(p.kind == "second-default" for p in problems)


def test_conflicts_and_page_warnings_agree_on_a_vpn_half():
    # A foreign VPN holding the /1 halves: both functions must call it
    # second-default, not vpn-overlap in one and second-default in the other.
    kinds = {"tun0": "vpn", "wlp2s0": "wifi"}
    routes = nv._build_routes(nv.parse_ip_route(
        '[{"dst":"0.0.0.0/1","dev":"tun0","metric":50},'
        '{"dst":"128.0.0.0/1","dev":"tun0","metric":50},'
        '{"dst":"192.168.1.0/24","dev":"wlp2s0","scope":"link"}]'), kinds)
    snap = nv.Snapshot(
        [nv.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                  [], False),
         nv.Iface("tun0", "tun0", "vpn", True, "10.8.0.2", "", 1500, [], False)],
        routes, "tun0", [], [])
    conflict_kinds = {p.kind for p in nv.conflicts(snap, ["0.0.0.0/1"])}
    page_kinds = {p.kind for p in nv.page_warnings(snap)}
    assert "second-default" in conflict_kinds
    assert "second-default" in page_kinds
    assert "vpn-overlap" not in conflict_kinds


def test_lan_overlap_never_when_wanted_is_a_default():
    kinds = {"wlp2s0": "wifi"}
    routes = nv._build_routes(nv.parse_ip_route(
        '[{"dst":"192.168.1.0/24","dev":"wlp2s0","scope":"link"}]'), kinds)
    snap = nv.Snapshot(
        [nv.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                  [], False)],
        routes, "wlp2s0", [], [])
    # A wanted /0 overlaps the LAN but is itself a default: no lan-overlap.
    assert nv.conflicts(snap, ["0.0.0.0/0"]) == []
    # A wanted /16 that overlaps the LAN: lan-overlap.
    assert any(p.kind == "lan-overlap" for p in nv.conflicts(snap, ["192.168.0.0/16"]))


def test_v4_and_v6_never_clash():
    kinds = {"wlp2s0": "wifi"}
    routes = nv._build_routes(nv.parse_ip_route(_ROUTE_V4), kinds)
    snap = nv.Snapshot([], routes, "wlp2s0", [], [])
    assert nv.conflicts(snap, ["2001:db8::/32"]) == []


def test_our_own_route_is_never_a_clash():
    kinds = {"xray0": "vpn"}
    routes = nv._build_routes(nv.parse_ip_route(
        '[{"dst":"0.0.0.0/1","dev":"xray0","metric":0},'
        '{"dst":"128.0.0.0/1","dev":"xray0","metric":0}]'), kinds)
    snap = nv.Snapshot([], routes, "xray0", [], [])
    assert nv.conflicts(snap, ["0.0.0.0/1", "128.0.0.0/1"]) == []
