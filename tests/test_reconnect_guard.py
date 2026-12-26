"""A reconnect must never show the real IP between the two halves.

`disconnect()` lifts the kill switch blackholes and the OS firewall, so a
reconnect built from it exposed the machine for the whole rebuild -- and left
it exposed when the connect failed. These tests drive the real Connection
against a fake network/firewall that records the ORDER of every call, and
assert nothing lifts the protection until the new tunnel is up.
"""
from __future__ import annotations

import copy
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from xrayui import paths
from xrayui.core import connection, settings
from xrayui.core.network import DnsState, Interface
from xrayui.core.profiles import Profile

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"
IFACE = Interface("eth0", "192.0.2.2", "192.0.2.1")
OLD = "192.0.2.9"
NEW = "198.51.100.7"
# Address literals the fake resolver answers with, as its own lookup.
_LITERAL = {"2001:db8::1": "2001:db8::1"}


class Rig:
    """A Connection with every side effect recorded, in order, and none done."""

    def __init__(self, monkeypatch, tmp_path, *, platform="linux"):
        self.calls: list[str] = []
        monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
        monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
        monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
        monkeypatch.setattr(paths, "runtime_config", lambda: tmp_path / "runtime.json")
        monkeypatch.setattr(paths, "config_template", lambda: TEMPLATE)
        self.cfg = copy.deepcopy(settings.DEFAULTS)
        monkeypatch.setattr(connection.app_settings, "load",
                            lambda: copy.deepcopy(self.cfg))
        monkeypatch.setattr(connection, "IS_MAC", platform == "darwin")
        monkeypatch.setattr(connection, "IS_WIN", platform == "win32")
        net = connection.network
        monkeypatch.setattr(net, "detect_interface", lambda: IFACE)
        monkeypatch.setattr(net, "foreign_tunnel", lambda _a: None)
        monkeypatch.setattr(net, "backup_dns", lambda _a: DnsState())
        for name in ("remove_routes", "add_host_route", "add_default_routes",
                     "set_dns_loopback", "restore_dns", "add_killswitch_routes",
                     "remove_killswitch_routes", "block_ipv6"):
            monkeypatch.setattr(
                net, name, self._record(name), raising=False)
        monkeypatch.setattr(net, "release_stranded_dns", lambda **k: [])
        monkeypatch.setattr(net, "dns_target_exists", lambda *a: True, raising=False)
        monkeypatch.setattr(net, "wait_for_tun", lambda **k: 7)
        monkeypatch.setattr(net, "configure_tun", lambda _t: True)
        for name, fn in {
            "mac_other_vpn": lambda _a: None,
            "mac_ensure_scoped_default": lambda *a: False,
            "mac_wait_for_device": lambda **k: True,
            "mac_add_split_routes": lambda native: self.calls.append("split_routes"),
            "mac_route_device": lambda _d: connection.t2s.DEVICE,
        }.items():
            monkeypatch.setattr(net, name, fn, raising=False)
        monkeypatch.setattr(connection.t2s, "kill_stale", lambda: None)
        monkeypatch.setattr(connection.t2s, "bring_up_device", lambda **k: True)
        monkeypatch.setattr(connection, "_wait_port", lambda *a, **k: True)
        monkeypatch.setattr(connection.bootrestore, "install", lambda: None)
        monkeypatch.setattr(connection.bootrestore, "uninstall", lambda: None)
        # The firewall facade: install/remove recorded, and `is_active` says
        # whatever the test wants the lockdown to be.
        import xrayui.core.firewall as fw
        self.firewall_active = False
        monkeypatch.setattr(fw, "supported", lambda: True)
        monkeypatch.setattr(fw, "is_active",
                            lambda: self.firewall_active)
        monkeypatch.setattr(fw, "install", lambda *a, **k: self.calls.append("fw_install"))
        monkeypatch.setattr(fw, "remove", lambda: self.calls.append("fw_remove") or [])
        monkeypatch.setattr(fw, "recover_stale", lambda: self.calls.append("fw_remove") or [])
        # The resolver: one address per host, so a failover is distinguishable.
        self.addresses = {"old.example": OLD, "new.example": NEW}
        monkeypatch.setattr(connection, "_resolve", self._resolve)
        conn = connection.Connection()
        monkeypatch.setattr(conn, "_setup_gateway", lambda: None)
        monkeypatch.setattr(conn, "_retry_without_extras", lambda *a: None)
        monkeypatch.setattr(conn.xray, "start", lambda p: self.calls.append("xray_start"))
        monkeypatch.setattr(conn.xray, "stop", lambda: self.calls.append("xray_stop"))
        monkeypatch.setattr(conn.xray, "is_running", lambda: True)
        monkeypatch.setattr(conn.tun2socks, "start", lambda *a: None)
        monkeypatch.setattr(conn.tun2socks, "stop", lambda: None)
        self.conn = conn

    def _record(self, name):
        def call(*args, **kwargs):
            # The guarded sweep is what the assertion is about, so the keyword
            # is part of the recorded name.
            keep = bool(kwargs.get("keep_killswitch", False))
            self.calls.append(f"{name}(keep={keep})")
            if name == "set_dns_loopback":
                return True
            return None
        return call

    def _resolve(self, host):
        self.calls.append(f"resolve({host})")
        try:
            return self.addresses[host]
        except KeyError:
            pass
        try:
            return _LITERAL[host]
        except KeyError:
            raise OSError(-2, "Name or service not known") from None

    def profile(self, address="old.example", uid="p1"):
        return Profile(uid=uid, name=address, address=address, id="password")

    def between(self, first: str, last: str) -> list[str]:
        """The recorded calls strictly between two markers."""
        return self.calls[self.calls.index(first) + 1:self.calls.index(last)]


def _killswitch(rig) -> None:
    rig.cfg["killswitch"]["enabled"] = True


def _firewall(rig) -> None:
    rig.cfg["firewall"]["enabled"] = True
    rig.firewall_active = True


# -- the guard itself ------------------------------------------------------

def test_a_reconnect_never_lifts_the_protection_before_connected(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    del rig.calls[:]
    rig.conn.reconnect(rig.profile("new.example", "p2"))
    assert rig.conn.guard_held is False
    assert rig.conn.killswitch_active is True
    assert rig.conn.state.is_connected()
    # The blackholes and the firewall are only removed by the teardown itself.
    assert "remove_killswitch_routes(keep=False)" not in rig.calls
    assert "fw_remove" not in rig.calls
    assert "remove_routes(keep=True)" in rig.calls      # guarded route sweep
    assert "add_killswitch_routes(keep=False)" in rig.calls


def test_a_failed_reconnect_leaves_the_guard_and_the_kill_switch_up(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    del rig.calls[:]
    # The new server has no address at all: the connect fails at resolution.
    rig.addresses.pop("new.example")
    with pytest.raises(connection.ConnectError, match="could not resolve"):
        rig.conn.reconnect(rig.profile("new.example", "p2"))
    assert rig.conn.guard_held is True
    assert rig.conn.killswitch_active is True
    assert not rig.conn.state.is_connected()
    assert "fw_remove" not in rig.calls


def test_disconnect_after_a_failed_reconnect_removes_both(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    del rig.calls[:]
    rig.addresses.pop("new.example")
    with pytest.raises(connection.ConnectError):
        rig.conn.reconnect(rig.profile("new.example", "p2"))
    del rig.calls[:]

    rig.conn.disconnect()

    assert rig.conn.guard_held is False
    assert rig.conn.killswitch_active is False
    assert "remove_killswitch_routes(keep=False)" in rig.calls
    assert "fw_remove" in rig.calls
    assert not rig.conn.state.is_connected()


def test_a_second_reconnect_after_a_failed_one_works(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    rig.addresses.pop("new.example")
    with pytest.raises(connection.ConnectError):
        rig.conn.reconnect(rig.profile("new.example", "p2"))
    del rig.calls[:]

    rig.conn.reconnect(rig.profile())  # the old server is still there
    assert rig.conn.state.is_connected()
    assert rig.conn.guard_held is False
    assert rig.conn.killswitch_active is True


def test_an_invalid_profile_leaves_the_live_connection_untouched(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    del rig.calls[:]

    broken = Profile(uid="bad", name="bad", address="", id="password")
    with pytest.raises(connection.ConnectError, match="missing address or id"):
        rig.conn.reconnect(broken)

    assert rig.calls == []
    assert rig.conn.state.is_connected()
    assert rig.conn.guard_held is False


def _refused_by_serverless(rig):
    rig.cfg["serverless"]["enabled"] = True  # the server has no TLS
    return "Serverless needs"


def _refused_by_warp_and_mux(rig):
    rig.cfg["warp"] = {"enabled": True}
    rig.cfg["core"]["mux"]["enabled"] = True
    return "Multiplexing"


@pytest.mark.parametrize("protected", [False, True])
@pytest.mark.parametrize("refuse", [_refused_by_serverless, _refused_by_warp_and_mux])
def test_a_switch_the_server_cannot_do_leaves_the_connection_up(rig, refuse, protected):
    # Seen live: Serverless on, Reconnect now, and the working tunnel was gone
    # before the app found that the server cannot do it.
    if protected:
        _killswitch(rig)
    server = rig.profile()
    server.protocol, server.network, server.security = "vless", "tcp", "none"
    if refuse is _refused_by_warp_and_mux:
        server.security, server.sni = "tls", "old.example"
    rig.conn.connect(server)
    del rig.calls[:]
    message = refuse(rig)
    with pytest.raises(connection.ConnectError, match=message):
        rig.conn.reconnect(server)
    assert rig.calls == []
    assert rig.conn.state.is_connected()


def test_a_plain_reconnect_with_nothing_up_is_disconnect_then_connect(rig):
    rig = _rig(rig)
    _killswitch(rig)
    _firewall(rig)
    rig.conn.connect(rig.profile())
    rig.conn.disconnect()
    assert rig.conn.killswitch_active is False
    assert rig.conn.guard_held is False
    del rig.calls[:]

    rig.conn.reconnect(rig.profile("new.example", "p2"))

    assert rig.conn.state.is_connected()
    assert rig.conn.guard_held is False
    # Nothing was in force any more, so the rebuild is the ordinary one: the
    # blackholes and the firewall went with the earlier teardown, and the new
    # tunnel's protection is installed after it is up.
    assert "add_killswitch_routes(keep=False)" in rig.calls
    assert "fw_install" in rig.calls
    assert "fw_remove" not in rig.calls


def test_connect_while_the_guard_is_held_keeps_it_and_builds(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    rig.addresses.pop("new.example")
    with pytest.raises(connection.ConnectError):
        rig.conn.reconnect(rig.profile("new.example", "p2"))
    assert rig.conn.guard_held is True

    # The user presses Connect on a server that does resolve: the guard is
    # kept across the rebuild and cleared by the success.
    rig.addresses["dead.example"] = "203.0.113.9"
    rig.conn.connect(rig.profile("dead.example", "p3"))
    assert rig.conn.state.is_connected()
    assert rig.conn.guard_held is False


# -- the remembered address -------------------------------------------------

def test_the_remembered_address_is_used_only_under_the_guard(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    del rig.calls[:]
    rig.addresses.pop("old.example")

    # Not guarded: a dead DNS is a bad address, as always. (The live tunnel
    # goes first: the remember only happens on a connect.)
    rig.conn.disconnect()
    with pytest.raises(connection.ConnectError, match="could not resolve"):
        rig.conn.connect(rig.profile())
    assert rig.conn.state.server_ip is None

    # Guarded, from a failed reconnect: the last good address is reused.
    rig.conn._killswitch_active = True  # as a held guard leaves it
    del rig.calls[:]
    with pytest.raises(connection.ConnectError, match="could not resolve"):
        rig.conn.reconnect(rig.profile("gone.example", "p2"))
    # Nothing was remembered for a host that never resolved.
    assert rig.conn._resolved.get("gone.example") is None
    # And the remembered one carries the next rebuild.
    rig.conn.reconnect(rig.profile())
    assert rig.conn.state.is_connected()
    assert rig.conn.state.server_ip == OLD


def test_a_failed_first_connect_remembers_nothing(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.addresses.pop("old.example")
    with pytest.raises(connection.ConnectError, match="could not resolve"):
        rig.conn.connect(rig.profile())
    assert rig.conn._resolved == {}


def test_a_reconnect_under_the_guard_says_it_reused_the_address(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    messages = []
    rig.conn._log = messages.append
    rig.addresses.pop("old.example")

    rig.conn.reconnect(rig.profile())

    assert any("did not resolve" in m and "reusing" in m for m in messages)


def test_remember_addresses_resolves_failover_candidates(rig):
    rig = _rig(rig)
    rig.conn.remember_addresses([rig.profile("new.example", "p2")])
    assert rig.conn._resolved["new.example"] == NEW
    # A dead candidate is skipped, not raised.
    rig.conn.remember_addresses([Profile(uid="gone", address="gone.example",
                                         id="password")])
    assert "gone.example" not in rig.conn._resolved


# -- the firewall allow-list ------------------------------------------------

def test_the_firewall_names_the_new_server_before_xray_starts(rig):
    rig = _rig(rig)
    _killswitch(rig)
    _firewall(rig)
    installed: list[list[str]] = []

    def install(tun, ips, *args, **kwargs):
        installed.append(list(ips))
        rig.calls.append("fw_install")

    import xrayui.core.firewall as fw
    fw.install = install
    rig.conn.connect(rig.profile())
    del rig.calls[:]
    del installed[:]

    rig.conn.reconnect(rig.profile("new.example", "p2"))

    # Re-installed before Xray dials the new server, and once more after the
    # tunnel is verified (the normal install path).
    assert rig.calls.index("fw_install") < rig.calls.index("xray_start")
    assert installed[0] == [NEW]          # the guarded pre-Xray install
    assert NEW in installed[-1]           # and the fresh one after it is up


# -- macOS -----------------------------------------------------------------

def test_a_first_connect_that_fails_on_macos_leaves_nothing(rig_macos):
    rig = rig_macos
    _killswitch(rig)
    _firewall(rig)
    # No device ever appears and the probe route goes elsewhere: the connect
    # fails after the tunnel was built, so nothing may be left behind.
    connection.network.mac_wait_for_device = lambda **k: False
    connection.network.mac_route_device = lambda _d: "utun4"
    with pytest.raises(connection.ConnectError):
        rig.conn.connect(rig.profile())
    assert not rig.conn.state.is_connected()
    assert rig.conn.guard_held is False
    assert rig.conn.killswitch_active is False
    assert "fw_remove" in rig.calls


def test_turning_the_firewall_off_during_a_reconnect_removes_its_rules(rig):
    rig = _rig(rig)
    _firewall(rig)
    rig.conn.connect(rig.profile())
    assert "fw_install" in rig.calls
    del rig.calls[:]

    rig.cfg["firewall"]["enabled"] = False
    rig.firewall_active = False
    rig.conn.reconnect(rig.profile("new.example", "p2"))
    # The tunnel is up again behind the removed rules.
    assert "xray_start" in rig.calls

    # The rules went with the setting instead of surviving the reconnect.
    # A guarded restore never lifts it, so only the setting check can.
    assert "fw_remove" in rig.calls
    assert rig.calls.index("fw_remove") < rig.calls.index("xray_start")
    # The rules were lifted, before the new tunnel was built, and the new
    # connect did not put them straight back.
    assert rig.calls.index("fw_remove") < rig.calls.index("xray_start")
    assert "fw_install" not in rig.calls[rig.calls.index("fw_remove"):]
    assert rig.conn._firewall_was_on is False
    assert rig.conn._firewall_was_on is False
    assert rig.conn.state.is_connected()
    assert not rig.conn.guard_held


# -- crash recovery ---------------------------------------------------------

def test_crash_recovery_sweeps_a_held_kill_switch(rig, monkeypatch):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    # A crash while the guard was held leaves the blackholes with no saved
    # state, so the next launch has to sweep them.
    del rig.calls[:]
    monkeypatch.setattr(connection.xray_mod, "is_xray_running", lambda: False)
    rig.conn.state.clear()
    assert rig.conn.recover_if_stale() is False
    assert "remove_killswitch_routes(keep=False)" in rig.calls


# -- IPv6 -------------------------------------------------------------------

def test_an_ipv6_server_is_refused_while_the_kill_switch_is_on(rig):
    rig = _rig(rig)
    _killswitch(rig)
    v6 = Profile(uid="v6", name="v6", address="2001:db8::1", id="password")
    # The SETTING is what matters, not the live flag: a first connect has no
    # blackholes in the route table yet, and they would cut the server off.
    assert rig.conn.killswitch_active is False
    with pytest.raises(connection.ConnectError, match="only has an IPv6 address"):
        rig.conn.connect(v6)
    # Refused before the interface was even detected.
    assert not any(c.startswith("remove_routes") or c == "xray_start"
                   for c in rig.calls)
    assert not rig.conn.state.is_connected()


def test_a_hostname_that_resolves_to_ipv6_is_refused_too(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.addresses["v6name.example"] = "2001:db8::9"
    with pytest.raises(connection.ConnectError, match="only has an IPv6 address"):
        rig.conn.connect(rig.profile("v6name.example", "v6"))
    assert not rig.conn.state.is_connected()
    assert rig.conn.guard_held is False


def test_a_hostname_that_resolves_to_ipv6_under_a_guard_keeps_it(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    del rig.calls[:]
    rig.addresses["old.example"] = "2001:db8::9"
    # A guard already held: the refusal happens before anything is torn down,
    # so the guard survives it.
    with pytest.raises(connection.ConnectError, match="only has an IPv6 address"):
        rig.conn.reconnect(rig.profile())
    assert rig.conn.guard_held is True
    # The live tunnel was torn down by the guarded restore before the refusal,
    # so what is left is the protection, not a connection.
    assert not rig.conn.state.is_connected()


def test_an_ipv6_server_is_accepted_when_the_setting_is_off(rig):
    rig = _rig(rig)
    v6 = Profile(uid="v6", name="v6", address="2001:db8::1", id="password")
    rig.conn.connect(v6)
    assert rig.conn.state.is_connected()


def test_a_reconnect_to_an_ipv6_server_is_refused_too(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    assert rig.conn.killswitch_active is True
    del rig.calls[:]
    v6 = Profile(uid="v6", name="v6", address="2001:db8::1", id="password")
    with pytest.raises(connection.ConnectError, match="only has an IPv6 address"):
        rig.conn.reconnect(v6)
    # The live connection survived, and nothing was torn down for it.
    assert rig.conn.state.is_connected()
    assert rig.conn.guard_held is False
    assert not any(c.startswith("remove_routes") for c in rig.calls)


def test_an_ipv6_server_connects_with_the_kill_switch_off(rig):
    rig = _rig(rig)
    v6 = Profile(uid="v6", name="v6", address="2001:db8::1", id="password")
    rig.conn.connect(v6)
    assert rig.conn.state.is_connected()
    assert rig.conn.state.server_ip == "2001:db8::1"
    # The tunnel takes IPv4 routes only: no pinned host route, and v6 is not
    # blackholed (the server itself needs it).
    assert "add_host_route(keep=False)" not in rig.calls
    assert not any(c == "add_host_route" for c in rig.calls)
    assert "block_ipv6(keep=False)" not in rig.calls


def test_an_ipv6_server_logs_that_v6_stays_open(rig):
    rig = _rig(rig)
    messages = []
    monkey = rig.conn
    monkey._log = messages.append
    v6 = Profile(uid="v6", name="v6", address="2001:db8::1", id="password")
    rig.conn.connect(v6)
    assert any("IPv6 stays open" in m for m in messages)


def test_ipv6_is_blackholed_for_an_ipv4_server(rig):
    rig = _rig(rig)
    rig.conn.connect(rig.profile())
    assert "block_ipv6(keep=False)" in rig.calls


def test_the_kill_switch_blackholes_cover_ipv6_so_it_is_not_blocked_twice(rig):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    assert "add_killswitch_routes(keep=False)" in rig.calls
    assert not any(c.startswith("block_ipv6") for c in rig.calls)


def test_ipv6_block_off_adds_nothing(rig):
    rig = _rig(rig)
    rig.cfg["ipv6"] = {"block": False}
    rig.conn.connect(rig.profile())
    assert not any(c.startswith("block_ipv6") for c in rig.calls)


def test_a_refused_ipv6_block_is_a_warning_not_a_failure(rig):
    rig = _rig(rig)
    messages = []
    rig.conn._log = messages.append

    def refuse():
        raise RuntimeError("route add failed")

    connection.network.block_ipv6 = refuse
    rig.conn.connect(rig.profile())
    assert rig.conn.state.is_connected()
    assert any("WARNING" in m and "IPv6" in m for m in messages)


# -- resolver ---------------------------------------------------------------

def test_resolve_accepts_every_address_shape(monkeypatch):
    import socket

    calls = []

    def gethostbyname(host):
        calls.append(("v4", host))
        return "192.0.2.9"

    def getaddrinfo(host, port, family):
        calls.append(("v6", host, family))
        return [(socket.AF_INET6, socket.SOCK_STREAM, 0, "", ("2001:db8::1", 0, 0, 0))]

    monkeypatch.setattr(socket, "gethostbyname", gethostbyname)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    assert connection._resolve("192.0.2.9") == "192.0.2.9"
    assert connection._resolve("2001:db8::1") == "2001:db8::1"
    assert connection._resolve("[2001:db8::1]") == "2001:db8::1"
    assert connection._resolve("old.example") == "192.0.2.9"
    assert calls == [("v4", "old.example")]

    def no_v4(host):
        raise OSError(-2, "Name or service not known")

    monkeypatch.setattr(socket, "gethostbyname", no_v4)
    assert connection._resolve("v6only.example") == "2001:db8::1"
    assert calls[-1] == ("v6", "v6only.example", socket.AF_INET6)


# -- a chain must stay a chain ----------------------------------------------

def _chain(monkeypatch, tmp_path, count=3):
    """A saved chain of `count` hops, plus the profiles it names."""
    from xrayui.core import chains
    from xrayui.core.profiles import ProfileStore

    items = [Profile(uid=f"hop-{n}", name=f"Hop {n}", address=f"hop{n}.example",
                     id="password") for n in range(count)]
    for item in items:
        ProfileStore().save(item)
    return chains.Chain(uid="ordered", name="Ordered",
                        hops=[item.uid for item in items]), items


def _answers(rig, items) -> None:
    """Teach the rig's fake resolver the chain's own addresses."""
    for item in items:
        rig.addresses[item.address] = f"203.0.113.{len(rig.addresses) % 200 + 1}"


def test_a_guarded_reconnect_keeps_the_whole_chain(rig, monkeypatch, tmp_path):
    from xrayui.core import chains

    rig = _rig(rig)
    _killswitch(rig)
    chain, items = _chain(monkeypatch, tmp_path)
    _answers(rig, items)
    built: list[dict] = []

    def render(profile, *args, **kwargs):
        built.append(profile if isinstance(profile, chains.ResolvedChain) else None)
        return tmp_path / "cfg.json"

    monkeypatch.setattr(connection.render, "build", render)
    rig.conn.connect(chain)
    assert rig.conn.state.chain_uid == chain.uid
    del rig.calls[:]

    rig.conn.reconnect(chain)

    # The chain is still the chain: the exit did not silently become the entry.
    assert rig.conn.state.chain_uid == chain.uid
    assert rig.conn.state.profile_uid == "hop-2"
    assert built and built[0] is not None
    assert [p.uid for p in built[0].profiles] == ["hop-0", "hop-1", "hop-2"]
    assert rig.conn.guard_held is False
    assert rig.conn.state.is_connected()


def test_a_guarded_reconnect_of_a_resolved_chain_keeps_it(rig, monkeypatch, tmp_path):
    from xrayui.core import chains
    from xrayui.core.profiles import ProfileStore

    rig = _rig(rig)
    _killswitch(rig)
    chain, items = _chain(monkeypatch, tmp_path)
    _answers(rig, items)
    plan = chains.resolve(chain, ProfileStore().list())
    built: list[object] = []

    def render(profile, *args, **kwargs):
        built.append(profile)
        return tmp_path / "cfg.json"

    monkeypatch.setattr(connection.render, "build", render)
    rig.conn.connect(plan)
    del rig.calls[:]

    rig.conn.reconnect(plan)

    assert rig.conn.state.chain_uid == chain.uid
    assert built and [p.uid for p in built[-1].profiles] == ["hop-0", "hop-1", "hop-2"]
    assert rig.conn.state.is_connected()


# -- "restore network" while the guard is held -------------------------------

def test_restore_network_while_guarded_lifts_the_protection(rig):
    rig = _rig(rig)
    _killswitch(rig)
    _firewall(rig)
    rig.conn.connect(rig.profile())
    rig.addresses.pop("new.example")
    with pytest.raises(connection.ConnectError):
        rig.conn.reconnect(rig.profile("new.example", "p2"))
    assert rig.conn.guard_held is True
    del rig.calls[:]

    rig.conn.cleanup()

    assert rig.conn.guard_held is False
    assert rig.conn.killswitch_active is False
    assert not rig.conn.state.is_connected()
    assert "remove_killswitch_routes(keep=False)" in rig.calls
    assert "fw_remove" in rig.calls


# -- every failure point of a guarded rebuild -------------------------------

def _boom(cfg):
    raise OSError(13, "Permission denied")


FAILURES = ("resolve", "iface", "core", "tunnel")


@pytest.mark.parametrize("where", FAILURES)
def test_every_failure_point_keeps_the_guard_and_the_blackholes(rig, where):
    rig = _rig(rig)
    _killswitch(rig)
    rig.conn.connect(rig.profile())
    del rig.calls[:]
    if where == "resolve":
        rig.addresses.pop("new.example")
    elif where == "iface":
        connection.network.detect_interface = lambda: None
    elif where == "core":
        rig.conn.xray.start = _boom
    else:
        connection.network.wait_for_tun = lambda **k: None
    with pytest.raises(connection.ConnectError):
        rig.conn.reconnect(rig.profile("new.example", "p2"))
    assert rig.conn.guard_held is True
    assert rig.conn.killswitch_active is True
    assert not rig.conn.state.is_connected()
    # The protection was never lifted between the two halves.
    assert "fw_remove" not in rig.calls
    assert "remove_killswitch_routes(keep=False)" not in rig.calls
    # And the route sweep that did run kept the blackholes.
    assert "remove_routes(keep=True)" in rig.calls


# -- the route argv ---------------------------------------------------------

def test_windows_remove_routes_keeps_the_blackholes_when_asked(monkeypatch, win_net):
    default = _win_argv(monkeypatch, win_net)
    guarded = _win_argv(monkeypatch, win_net, keep_killswitch=True)
    # The v4 blackholes (loopback next hop) and the v6 ones (route -6).
    blackholes = [c for c in default if c[-2:] == ["if", "1"]]
    assert blackholes, "the default argv must still delete the blackholes"
    assert not [c for c in guarded if c[-2:] == ["if", "1"]]
    assert not [c for c in guarded if c[:2] == ["route", "-6"]]
    # Everything else is identical: the tunnel routes and the host route.
    kept = [c for c in default if c[-2:] != ["if", "1"] and c[:2] != ["route", "-6"]]
    assert sorted(map(tuple, guarded)) == sorted(map(tuple, kept))


def _win_argv(monkeypatch, win_net, **kwargs):
    # The deletes run in a thread pool, so the argv order is not fixed.
    ran: list[list[str]] = []
    lock = threading.Lock()

    def fake_run(args, **_kw):
        with lock:
            ran.append(list(args))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(win_net.proc, "run", fake_run)
    win_net.remove_routes("203.0.113.10", **kwargs)
    return ran


def test_posix_remove_routes_keeps_the_blackholes_when_asked(monkeypatch):
    from xrayui.core import _net_posix as posix

    default = _posix_argv(monkeypatch, posix)
    guarded = _posix_argv(monkeypatch, posix, keep_killswitch=True)
    blackholes = [c for c in default if "blackhole" in c]
    assert blackholes, "the default argv must still delete the blackholes"
    assert not [c for c in guarded if "blackhole" in c]
    # The tunnel routes and the host route still go.
    assert ["ip", "route", "del", "0.0.0.0/1", "dev", posix.TUN_NAME] in guarded
    assert ["ip", "route", "del", "203.0.113.10"] in guarded


def _posix_argv(monkeypatch, posix, **kwargs):
    # The deletes run in a thread pool too: the argv order is not fixed.
    ran: list[list[str]] = []
    lock = threading.Lock()

    def fake_run(args, **_kw):
        with lock:
            ran.append(list(args))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(posix, "IS_MAC", False)
    monkeypatch.setattr(posix.proc, "run", fake_run)
    posix.remove_routes("203.0.113.10", **kwargs)
    return ran


def test_linux_remove_routes_keeps_the_uplink_table_when_asked(monkeypatch):
    from xrayui.core import _net_posix as posix

    default = _posix_argv(monkeypatch, posix)
    guarded = _posix_argv(monkeypatch, posix, keep_killswitch=True)
    table = [c for c in default if c[:3] == ["ip", "route", "flush"]
             or c[:4] == ["ip", "rule", "del"]]
    assert table, "the default argv must still tear the uplink table down"
    assert not [c for c in guarded if c in table]


# -- fixtures ---------------------------------------------------------------

@pytest.fixture
def rig(monkeypatch, tmp_path):
    return Rig(monkeypatch, tmp_path)


@pytest.fixture
def rig_macos(monkeypatch, tmp_path):
    return Rig(monkeypatch, tmp_path, platform="darwin")


def _rig(rig):
    """A Rig whose kill switch/firewall settings were changed in place."""
    return rig


@pytest.mark.parametrize("device", [True, False])
def test_macos_a_held_kill_switch_survives_the_route_sweep(monkeypatch, device):
    # macOS deletes a route by its prefix and ignores the gateway in the
    # command (checked live), so the table here does the same.
    from xrayui.core import _net_posix as posix

    table = {*posix.MAC_SPLIT, *posix.KILLSWITCH_SPLIT, *posix.KILLSWITCH_V6_SPLIT}

    def run(cmd, **_kw):
        if cmd[:3] == ["route", "-n", "delete"]:
            table.discard(next(part for part in cmd if "/" in part) if "-net" in cmd else cmd[-1])

    monkeypatch.setattr(posix, "IS_MAC", True)
    monkeypatch.setattr(posix, "_mac_device_exists", lambda: device)
    monkeypatch.setattr(posix.proc, "run", run)
    posix.remove_routes("192.0.2.9", keep_killswitch=True)
    assert table == {*posix.KILLSWITCH_SPLIT, *posix.KILLSWITCH_V6_SPLIT}
    posix.remove_routes("192.0.2.9")
    assert not table
