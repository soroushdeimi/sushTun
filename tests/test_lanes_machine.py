"""core/lanes/machine.py: what the planner needs to know about this machine."""
from __future__ import annotations

from xrayui.core.lanes import machine


def test_the_input_is_a_dataclass_with_both_lists():
    out = machine.MachineInput()
    assert out.lan_subnets == []
    assert out.foreign_routes == []


# --- Netview is merged, so no fallback and no sys.modules games -
def test_machine_reads_the_real_netview(monkeypatch):
    # The module is imported for real now: patch netview.snapshot, not
    # sys.modules.

    from xrayui.core import netview

    snap = netview.Snapshot(
        ifaces=[netview.Iface("wlp2s0", "Wi-Fi", "wifi", True,
                              "192.168.1.50", "", 1500, [], False)],
        routes=[netview.Route("10.20.0.0/16", "192.168.1.1", "tun0", 50, "vpn"),
                netview.Route("192.168.1.0/24", "", "wlp2s0", 100, "system"),
                netview.Route("0.0.0.0/1", "", "xray0", 0, "sushtun"),
                netview.Route("172.16.0.0/12", "", "tun1", 50, "vpn", True)],
        default_iface="wlp2s0", warnings=[], errors=[])
    monkeypatch.setattr(netview, "snapshot", lambda: snap)
    out = machine.lanes_input()
    assert out.lan_subnets == ["192.168.1.0/24"]
    # Only unblocked routes of another VPN: our own tunnel routes and a
    # blackhole are not "another VPN holds this".
    assert out.foreign_routes == [("10.20.0.0/16", "tun0")]


def test_a_broken_snapshot_gives_empty_lists(monkeypatch):
    from xrayui.core import netview

    def boom():
        raise OSError("no network")

    monkeypatch.setattr(netview, "snapshot", boom)
    assert machine.lanes_input() == machine.MachineInput([], [])


def test_lan_networks_has_a_public_name():
    from xrayui.core import netview

    assert hasattr(netview, "lan_networks")
    # The private name is gone, or it is the same function.
    private = getattr(netview, "_lan_networks", netview.lan_networks)
    assert private is netview.lan_networks


# --- The default-route interface counts as the LAN -------------
def test_a_virtual_uplink_holding_the_default_is_the_lan(monkeypatch):
    """A real machine: 172.17.0.0/16 through a veth of kind "virtual".

    A lane asking for that range must be told it is on the LAN, not accepted
    in silence.
    """
    from xrayui.core import netview

    snap = netview.Snapshot(
        ifaces=[netview.Iface("br0", "br0", "virtual", True,
                              "172.17.0.1", "", 1500, [], False)],
        routes=[netview.Route("172.17.0.0/16", "", "br0", 100, "system"),
                netview.Route("0.0.0.0/0", "172.17.0.1", "br0", 100, "system")],
        default_iface="br0", warnings=[], errors=[])
    monkeypatch.setattr(netview, "snapshot", lambda: snap)
    out = machine.lanes_input()
    assert out.lan_subnets == ["172.17.0.0/16"]


def test_a_bridge_uplink_is_the_lan(monkeypatch):
    from xrayui.core import netview

    # A bridge with no default route of its own: the on-link route alone is
    # enough, because the interface is up and the route is on-link.
    snap = netview.Snapshot(
        ifaces=[netview.Iface("bridge0", "Thunderbolt Bridge", "virtual", True,
                              "192.168.4.1", "", 1500, [], False)],
        routes=[netview.Route("192.168.4.0/24", "", "bridge0", 100, "system"),
                netview.Route("0.0.0.0/0", "192.168.4.1", "bridge0", 100,
                              "system")],
        default_iface="bridge0", warnings=[], errors=[])
    monkeypatch.setattr(netview, "snapshot", lambda: snap)
    assert machine.lanes_input().lan_subnets == ["192.168.4.0/24"]


def test_a_vpn_interface_is_never_the_lan(monkeypatch):
    from xrayui.core import netview

    snap = netview.Snapshot(
        ifaces=[netview.Iface("tun0", "tun0", "vpn", True,
                              "10.8.0.2", "", 1500, [], False)],
        routes=[netview.Route("10.8.0.0/24", "", "tun0", 50, "vpn"),
                netview.Route("0.0.0.0/0", "10.8.0.1", "tun0", 50, "vpn")],
        default_iface="tun0", warnings=[], errors=[])
    monkeypatch.setattr(netview, "snapshot", lambda: snap)
    out = machine.lanes_input()
    assert out.lan_subnets == []
    # The VPN's own route is a foreign route, and it is not blocked.
    assert ("10.8.0.0/24", "tun0") in out.foreign_routes


def test_our_own_tunnel_is_never_the_lan(monkeypatch):
    from xrayui.core import netview

    snap = netview.Snapshot(
        ifaces=[netview.Iface("xray0", "xray0", "vpn", True,
                              "172.19.0.2", "", 1420, [], True)],
        routes=[netview.Route("0.0.0.0/1", "", "xray0", 0, "sushtun"),
                netview.Route("128.0.0.0/1", "", "xray0", 0, "sushtun")],
        default_iface="xray0", warnings=[], errors=[])
    monkeypatch.setattr(netview, "snapshot", lambda: snap)
    assert machine.lanes_input().lan_subnets == []
