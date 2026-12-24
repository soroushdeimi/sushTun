"""WireGuard .conf parsing: peers, keys, IPv6, comments, duplicates, drops."""
from __future__ import annotations

import base64
import ipaddress

import pytest

from xrayui.core.lanes import wgconf

PRIV = base64.b64encode(bytes(range(32))).decode()
PUB_A = base64.b64encode(bytes(range(32, 64))).decode()
PUB_B = base64.b64encode(bytes(range(64, 96))).decode()


def test_one_peer_full_conf():
    conf = wgconf.parse(
        "[Interface]\n"
        f"PrivateKey = {PRIV}\n"
        "Address = 10.13.0.2/32, fd00::2/128\n"
        "DNS = 1.1.1.1\n"
        "MTU = 1420\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        f"PresharedKey = {PUB_B}\n"
        "Endpoint = 203.0.113.10:51820\n"
        "AllowedIPs = 0.0.0.0/0, ::/0\n"
        "PersistentKeepalive = 25\n"
    )
    assert conf.private_key_hex == bytes(range(32)).hex()
    assert [str(a) for a in conf.address] == ["10.13.0.2/32", "fd00::2/128"]
    assert conf.dns == ["1.1.1.1"]
    assert conf.mtu == 1420
    assert len(conf.peers) == 1
    peer = conf.peers[0]
    assert peer.public_key_hex == bytes(range(32, 64)).hex()
    assert peer.preshared_key_hex == bytes(range(64, 96)).hex()
    assert (peer.endpoint_host, peer.endpoint_port) == ("203.0.113.10", 51820)
    assert [str(n) for n in peer.allowed_ips] == ["0.0.0.0/0", "::/0"]
    assert peer.keepalive == 25
    assert wgconf.is_full_tunnel(conf)
    assert conf.problems == []
    assert conf.dropped == []


def test_several_peers_keep_their_own_allowed_ips():
    conf = wgconf.parse(
        "[Interface]\n"
        f"PrivateKey = {PRIV}\n"
        "Address = 10.13.0.2/32\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "Endpoint = 203.0.113.10:51820\n"
        "AllowedIPs = 10.10.0.0/16\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {PUB_B}\n"
        "Endpoint = 203.0.113.11:51821\n"
        "AllowedIPs = 192.168.5.0/24, 172.16.0.0/12\n"
    )
    assert [p.public_key_hex for p in conf.peers] == [
        bytes(range(32, 64)).hex(), bytes(range(64, 96)).hex()]
    assert wgconf.allowed_cidrs(conf, 0) == ["10.10.0.0/16"]
    assert wgconf.allowed_cidrs(conf, 1) == ["192.168.5.0/24", "172.16.0.0/12"]
    assert not wgconf.is_full_tunnel(conf)


def test_comments_and_blank_lines_are_skipped():
    conf = wgconf.parse(
        "# a comment\n"
        "; another\n"
        "\n"
        "   \n"
        "[Interface]\n"
        f"  PrivateKey = {PRIV}   \n"
        "\n"
        "[Peer]  # trailing comment on the header\n"
        f"PublicKey = {PUB_A}\n"
        "AllowedIPs = 10.0.0.0/8\n"
    )
    assert conf.private_key_hex == bytes(range(32)).hex()
    # The comment is not part of the section name, so the peer still parses.
    assert conf.dropped == []
    assert len(conf.peers) == 1
    assert conf.peers[0].public_key_hex == bytes(range(32, 64)).hex()


def test_comment_after_a_section_header_is_kept_as_a_comment():
    conf = wgconf.parse("[Peer] ; note\nPublicKey = x\n")
    assert conf.dropped == []
    assert len(conf.peers) == 1


def test_crlf_and_bom():
    conf = wgconf.parse(
        "﻿[Interface]\r\n"
        f"PrivateKey = {PRIV}\r\n"
        "\r\n"
        "[Peer]\r\n"
        f"PublicKey = {PUB_A}\r\n"
        "AllowedIPs = 10.0.0.0/8\r\n"
    )
    assert conf.private_key_hex == bytes(range(32)).hex()
    assert len(conf.peers) == 1


def test_keys_never_appear_in_repr():
    conf = wgconf.parse(f"[Interface]\nPrivateKey = {PRIV}\n")
    assert PRIV not in repr(conf)
    assert bytes(range(32)).hex() not in repr(conf)
    assert "WgConf(" in repr(conf)


def test_key_hex_is_the_only_way_to_see_a_key():
    conf = wgconf.parse(f"[Interface]\nPrivateKey = {PRIV}\n")
    assert conf.private_key_hex == bytes(range(32)).hex()
    assert wgconf.is_valid_key(PRIV)
    assert not wgconf.is_valid_key("short")


@pytest.mark.parametrize("bad", [
    "",
    "not-base64!!",
    base64.b64encode(bytes(16)).decode(),   # 16 bytes
    base64.b64encode(bytes(64)).decode(),   # 64 bytes
])
def test_bad_private_key_is_a_problem_not_a_crash(bad):
    conf = wgconf.parse(f"[Interface]\nPrivateKey = {bad}\n")
    assert conf.private_key_hex == ""
    assert any("32-byte base64 key" in p for p in conf.problems)


def test_bad_allowed_ip_and_endpoint_are_problems():
    conf = wgconf.parse(
        "[Interface]\n"
        f"PrivateKey = {PRIV}\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "Endpoint = 203.0.113.10\n"
        "AllowedIPs = 10.0.0.0/8, not-a-cidr\n"
    )
    assert any("has no port" in p for p in conf.problems)
    assert any("not-a-cidr" in p for p in conf.problems)
    assert wgconf.allowed_cidrs(conf, 0) == ["10.0.0.0/8"]


def test_duplicate_allowed_ips_collapse_but_keep_order():
    conf = wgconf.parse(
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "AllowedIPs = 10.0.0.0/8, 10.0.0.0/8, 192.168.0.0/16\n"
    )
    assert wgconf.allowed_cidrs(conf, 0) == ["10.0.0.0/8", "192.168.0.0/16"]


def test_duplicate_peer_public_key_is_reported():
    conf = wgconf.parse(
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "AllowedIPs = 10.0.0.0/8\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "AllowedIPs = 192.168.0.0/16\n"
    )
    assert len(conf.peers) == 2
    assert any("twice" in p for p in conf.problems)


def test_script_hooks_are_never_kept():
    conf = wgconf.parse(
        "[Interface]\n"
        f"PrivateKey = {PRIV}\n"
        "PostUp = ip route add 10.0.0.0/8 dev tun0\n"
        "PreUp = echo up\n"
        "PostDown = echo down\n"
        "PreDown = echo pre\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "PostUp = something\n"
    )
    hooks = [key for key, _reason in conf.dropped]
    assert hooks.count("PostUp") == 2
    assert "PreUp" in hooks and "PostDown" in hooks and "PreDown" in hooks
    assert all("script hook" in reason for _k, reason in conf.dropped)


def test_unknown_options_are_dropped_with_a_reason():
    conf = wgconf.parse(
        "[Interface]\n"
        f"PrivateKey = {PRIV}\n"
        "Something = 1\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "AlsoUnknown = yes\n"
    )
    assert ("Something", "unknown interface option") in conf.dropped
    assert ("AlsoUnknown", "unknown peer option") in conf.dropped


def test_unknown_section_is_dropped():
    conf = wgconf.parse("[Interface]\nSomething = 1\n\n[Other]\nX = y\n")
    assert ("other", "unknown section") in conf.dropped


def test_ipv6_endpoint_is_parsed():
    conf = wgconf.parse(
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "Endpoint = [2001:db8::1]:51820\n"
        "AllowedIPs = 2001:db8::/32\n"
    )
    peer = conf.peers[0]
    assert peer.endpoint_host == "2001:db8::1"
    assert peer.endpoint_port == 51820
    assert peer.allowed_ips == [ipaddress.ip_network("2001:db8::/32")]


def test_host_only_endpoint_keeps_the_host_and_no_port():
    conf = wgconf.parse(
        "[Peer]\n"
        f"PublicKey = {PUB_A}\n"
        "Endpoint = wg.example.com\n"
        "AllowedIPs = 10.0.0.0/8\n"
    )
    peer = conf.peers[0]
    assert peer.endpoint_host == "wg.example.com"
    assert peer.endpoint_port is None


def test_full_tunnel_matrix():
    def conf_for(allowed):
        return wgconf.parse(f"[Peer]\nPublicKey = {PUB_A}\nAllowedIPs = {allowed}\n")

    assert wgconf.is_full_tunnel(conf_for("0.0.0.0/0"))
    assert wgconf.is_full_tunnel(conf_for("::/0"))
    assert wgconf.is_full_tunnel(conf_for("10.0.0.0/8, 0.0.0.0/0"))
    assert not wgconf.is_full_tunnel(conf_for("10.0.0.0/8"))
    assert not wgconf.is_full_tunnel(conf_for("10.0.0.0/8, 192.168.0.0/16"))


def test_empty_file():
    conf = wgconf.parse("")
    assert conf.peers == []
    assert conf.private_key_hex == ""
    assert conf.problems == []


def test_line_without_equals_is_dropped():
    conf = wgconf.parse("[Interface]\nPrivateKey = \ngarbage line\n")
    assert ("garbage line", "no key = value") in conf.dropped


def test_allowed_cidrs_out_of_range():
    conf = wgconf.parse(f"[Peer]\nPublicKey = {PUB_A}\n")
    assert wgconf.allowed_cidrs(conf, 0) == []
    assert wgconf.allowed_cidrs(conf, -1) == []


def test_mtu_and_keepalive_of_the_wrong_type_are_problems():
    conf = wgconf.parse(
        "[Interface]\nPrivateKey = x\nMTU = big\n\n[Peer]\n"
        f"PublicKey = {PUB_A}\nPersistentKeepalive = soon\n")
    assert conf.mtu is None
    assert conf.peers[0].keepalive is None
    assert any("MTU" in p for p in conf.problems)
    assert any("PersistentKeepalive" in p for p in conf.problems)


def test_ipv6_address_only_lane():
    conf = wgconf.parse(
        "[Interface]\nPrivateKey = x\nAddress = fd00::2/128\n\n[Peer]\n"
        f"PublicKey = {PUB_A}\nAllowedIPs = fd00::/64\n")
    assert conf.address[0].version == 6
    assert conf.peers[0].allowed_ips[0].version == 6
    assert not wgconf.is_full_tunnel(conf)


def test_parse_never_raises_on_a_file_of_junk():
    junk = "\n".join([
        "[Interface]", "PrivateKey = %%%", "Address = zzz", "MTU = -x",
        "[Peer]", "PublicKey = ", "Endpoint = =", "AllowedIPs = ,,,",
        "PostUp = ", "[Nope]", "= bare",
    ])
    conf = wgconf.parse(junk)
    assert isinstance(conf, wgconf.WgConf)
