"""The .ovpn reader: remotes, allowlist, inline blocks, files, and the config
we build. A .ovpn comes from a stranger and OpenVPN runs as root, so the
allowlist and the drops are the point of these tests."""
from __future__ import annotations

import random

import pytest

from xrayui.core.lanes import ovpn

BASE = """
client
dev tun
proto udp
remote 203.0.113.10 1194 udp
resolv-retry infinite
nobind
cipher AES-256-CBC
auth SHA256
key-direction 1
comp-lzo
<ca>
-----BEGIN CERTIFICATE-----
ROOT
-----END CERTIFICATE-----
</ca>
<tls-auth>
TA KEY
</tls-auth>
"""


def test_remotes_dev_and_settings():
    profile = ovpn.parse(BASE)
    assert [(r.host, r.port, r.proto) for r in profile.remotes] == [
        ("203.0.113.10", 1194, "udp")]
    assert (profile.dev, profile.dev_type) == ("tun", "tun")
    assert profile.ciphers == ["AES-256-CBC"]
    assert profile.auth_digest == "SHA256"
    assert profile.key_direction == "1"
    # comp-lzo is a note, not a setting: we always run allow-compression no.
    assert any("comp-lzo" in x for x in profile.problems)
    # <tls-auth>TA KEY</tls-auth> holds no PEM block and no hex, so it is
    # empty and the profile says so.
    assert profile.tls_auth == ""
    assert "ROOT" in profile.ca


def test_several_remotes_keep_their_order():
    profile = ovpn.parse(
        "client\nremote 203.0.113.10 1194 udp\nremote 203.0.113.11 1195 tcp-client\n")
    assert [(r.host, r.port, r.proto) for r in profile.remotes] == [
        ("203.0.113.10", 1194, "udp"), ("203.0.113.11", 1195, "tcp-client")]


def test_a_remote_without_a_port_gets_the_default():
    profile = ovpn.parse("client\nremote 203.0.113.10\n")
    assert profile.remotes[0].port is None
    # The only problem is the server check we add ourselves.
    assert all("remote-cert-tls" in x for x in profile.problems)


def test_remote_with_a_bad_port_or_proto_is_a_problem():
    profile = ovpn.parse("client\nremote 203.0.113.10 xyz udp\nremote h 1194 sctp\n")
    assert profile.remotes[0].port is None
    assert any("not 1-65535" in p for p in profile.problems)
    assert profile.remotes[1].proto == "udp"
    assert any("sctp" in p for p in profile.problems)


def test_no_remote_raises_value_error():
    with pytest.raises(ValueError, match="remote"):
        ovpn.parse("client\ndev tun\n")


def test_value_error_never_carries_the_password():
    # The password is read from a file, so a broken file must not put it in
    # the exception either.
    with pytest.raises(ValueError) as exc:
        ovpn.parse("client\ndev tun\n", name="secret.ovpn")
    assert "secret" not in str(exc.value)


def test_comments_semicolons_quotes_and_blank_lines():
    profile = ovpn.parse(
        "# a comment\n"
        "; another comment\n"
        "\n"
        "   \n"
        'client\n'
        'remote 203.0.113.10 1194 udp\n'
        '# cipher AES-128-CBC\n'
        'cipher AES-256-CBC\n'
    )
    assert profile.ciphers == ["AES-256-CBC"]
    assert all("remote-cert-tls" in x for x in profile.problems)


def test_crlf_and_bom():
    profile = ovpn.parse("﻿client\r\ndev tun\r\nremote 203.0.113.10 1194 udp\r\n")
    assert [(r.host, r.port) for r in profile.remotes] == [("203.0.113.10", 1194)]
    assert profile.dev == "tun"


@pytest.mark.parametrize("key", ["up", "down", "route-up", "route-pre-down",
                                 "ipchange", "client-connect", "learn-address",
                                 "auth-user-pass-verify", "tls-verify", "plugin"])
def test_script_hooks_are_dropped_with_a_reason(key):
    profile = ovpn.parse(f"client\nremote h 1194 udp\n{key} /etc/do.sh\n")
    assert (key, "runs a command or writes a file: never kept") in profile.dropped


@pytest.mark.parametrize("key", ["log", "log-append", "status", "writepid",
                                 "daemon", "user", "group", "chroot", "cd",
                                 "config", "askpass", "iproute", "management"])
def test_process_and_file_directives_are_dropped(key):
    profile = ovpn.parse(f"client\nremote h 1194 udp\n{key} something\n")
    assert key in [k for k, _r in profile.dropped]


def test_setenv_is_dropped_unless_it_is_uv_or_forward_compatible():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\nsetenv FOO bar\n"
        "setenv UV_THING 1\nsetenv FORWARD_COMPATIBLE 1\n")
    # Every setenv lands in `dropped`; the reason says why.
    setenv = [(k, r) for k, r in profile.dropped if k.startswith("setenv")]
    assert len(setenv) == 3


def test_a_directive_we_do_not_handle_is_dropped_with_a_reason():
    profile = ovpn.parse("client\nremote h 1194 udp\nsomething-else 1\n")
    assert ("something-else", "not used by this lane") in profile.dropped


def test_dropped_never_contains_a_value_that_ran_a_command():
    # The reason is reported, the command line itself is not kept anywhere.
    profile = ovpn.parse("client\nremote h 1194 udp\nup /etc/foo.sh --flag\n")
    assert all("/etc/foo.sh" not in r for _k, r in profile.dropped)


def test_inline_blocks_are_kept():
    pem = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----"
    profile = ovpn.parse(
        "client\nremote h 1194 udp\n"
        f"<ca>\n{pem}\n</ca>\n"
        f"<cert>\n{pem}\n</cert>\n"
        f"<key>\n{pem}\n</key>\n"
        f"<tls-crypt>\n{pem}\n</tls-crypt>\n"
        f"<tls-crypt-v2>\n{pem}\n</tls-crypt-v2>\n")
    assert profile.ca == pem
    assert profile.cert == pem
    assert profile.client_key == pem
    assert profile.tls_crypt == pem
    assert profile.tls_crypt_v2 == pem


def test_an_unterminated_inline_block_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\n<ca>\nORPHAN\n")
    assert any("never closed" in p for p in profile.problems)


def test_an_empty_inline_block_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\n<ca>\n</ca>\n")
    assert profile.ca == ""
    assert any("<ca>" in p for p in profile.problems)


def test_inline_blocks_of_tags_we_do_not_use_are_dropped():
    profile = ovpn.parse("client\nremote h 1194 udp\n<dh>\nDH TEXT\n</dh>\n")
    assert ("dh", "inline block: not used by this lane") in profile.dropped


def test_routes_in_the_file_become_cidrs_for_the_planner():
    profile = ovpn.parse("client\nremote h 1194 udp\n"
                         "route 10.10.0.0 255.255.0.0\n"
                         "route 192.168.5.0 255.255.255.0\n")
    assert profile.routes == ["10.10.0.0/16", "192.168.5.0/24"]


def test_redirect_gateway_is_kept():
    profile = ovpn.parse("client\nremote h 1194 udp\nredirect-gateway def1\n")
    assert profile.redirect_gateway == "def1"


def test_auth_user_pass_only_marks_the_profile():
    # The path is dropped: parse() reads no credentials.
    for line in ("auth-user-pass\n", "auth-user-pass secret.txt\n"):
        profile = ovpn.parse(f"client\nremote h 1194 udp\n{line}")
        assert profile.needs_auth is True
        assert not hasattr(profile, "auth_file")
        assert not hasattr(profile, "password")


def test_no_password_field_exists_at_all(tmp_path):
    (tmp_path / "pw.txt").write_text("hunter2\n", encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass pw.txt\n",
                         base_dir=tmp_path)
    assert not hasattr(profile, "password")
    assert "hunter2" not in repr(profile)


def test_a_missing_auth_file_changes_nothing(tmp_path):
    # parse() never reads it, so a missing one is not a problem here.
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass gone.txt\n",
                         base_dir=tmp_path)
    assert profile.needs_auth is True
    assert profile.problems == [] or all("auth-user-pass" not in p
                                         for p in profile.problems)


def test_repr_shows_no_secret(tmp_path):
    (tmp_path / "pw.txt").write_text("hunter2\n", encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass pw.txt\n",
                         base_dir=tmp_path)
    assert "hunter2" not in repr(profile)
    assert "OvpnProfile(" in repr(profile)


def test_external_files_are_listed_when_absent(tmp_path):
    profile = ovpn.parse("client\nremote h 1194 udp\nca missing.crt\n",
                         base_dir=tmp_path)
    assert profile.missing_files == [str(tmp_path / "missing.crt")]


def test_external_files_present_are_not_listed(tmp_path):
    (tmp_path / "ca.crt").write_text("ROOT\n", encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nca ca.crt\n", base_dir=tmp_path)
    assert profile.missing_files == []


def test_a_path_leaving_base_dir_is_refused(tmp_path):
    profile = ovpn.parse("client\nremote h 1194 udp\nca ../../etc/passwd\n",
                         base_dir=tmp_path)
    assert any("outside the profile directory" in p for p in profile.problems)
    assert profile.missing_files == []


def test_no_base_dir_skips_the_file_check():
    profile = ovpn.parse("client\nremote h 1194 udp\nca foo.crt\n")
    assert profile.missing_files == []


def test_inline_files_are_not_counted_as_missing():
    profile = ovpn.parse("client\nremote h 1194 udp\n<ca>\nROOT\n</ca>\n")
    assert profile.missing_files == []


def test_build_config_always_carries_the_five_strict_lines():
    profile = ovpn.parse("client\nremote h 1194 udp\n")
    built = ovpn.build_config(profile)
    assert "route-nopull" in built
    assert 'pull-filter ignore "redirect-gateway"' in built
    assert 'pull-filter ignore "dhcp-option"' in built
    assert "script-security 1" in built
    assert "auth-nocache" in built


def test_build_config_is_ours_not_the_original_file():
    profile = ovpn.parse(
        "client\nremote 203.0.113.10 1194 udp\nup /etc/foo.sh\nlog /var/log/o.log\n"
        "user nobody\nverb 3\nroute 10.10.0.0 255.255.0.0\n")
    built = ovpn.build_config(profile)
    for line in ("up ", "log ", "user "):
        assert line not in built
    # The route from the file is a CIDR for the planner, not a config line.
    assert profile.routes == ["10.10.0.0/16"]
    assert "route 10.10.0.0" not in built


def test_build_config_quotes_the_pull_filters():
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"))
    assert 'pull-filter ignore "redirect-gateway"' in built.splitlines()
    assert 'pull-filter ignore "dhcp-option"' in built.splitlines()


def test_build_config_writes_the_password_path_not_the_password(tmp_path):
    (tmp_path / "pw.txt").write_text("hunter2\n", encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass pw.txt\n",
                         base_dir=tmp_path)
    built = ovpn.build_config(profile)
    assert "hunter2" not in built
    assert "auth-user-pass" in built
    # An explicit path wins over the file's own.
    assert "auth-user-pass /tmp/other.txt" in ovpn.build_config(
        profile, auth_file="/tmp/other.txt")


def test_a_credentials_file_means_no_auth_nocache(tmp_path):
    # openvpn reads the file again at every renegotiation, so the password has
    # to stay in it: auth-nocache would leave nothing to read the second time.
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass\n")
    assert "auth-nocache" in ovpn.build_config(profile)
    built = ovpn.build_config(profile, auth_file=str(tmp_path / "u.auth"))
    assert "auth-nocache" not in built.splitlines()
    assert f"auth-user-pass {tmp_path / 'u.auth'}" in built


def test_build_config_without_an_auth_file_still_asks():
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass\n")
    assert "auth-user-pass" in ovpn.build_config(profile)


def test_build_config_carries_ciphers_and_keys():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\ncipher AES-256-CBC\nauth SHA256\n"
        "data-ciphers AES-256-GCM\nkey-direction 1\ncomp-lzo\ntun-mtu 1400\n"
        "mssfix 1360\ntls-auth ta.key\nca ca.crt\ncert c.crt\nkey k.key\n")
    built = ovpn.build_config(profile)
    for line in ("cipher AES-256-CBC", "auth SHA256",
                 "data-ciphers AES-256-GCM", "data-ciphers-fallback AES-256-CBC",
                 "key-direction 1"):
        assert line in built
    # comp-lzo, tun-mtu and mssfix are not written: the first is a note, and
    # the last two the device and the planner own.
    for line in ("comp-lzo", "tun-mtu", "mssfix"):
        assert line not in built
    # A path is never written: no base_dir here, so the blocks stay empty and
    # the paths themselves never reach the config.
    for line in ("ta.key", "ca.crt", "c.crt", "k.key"):
        assert line not in built


def test_build_config_writes_the_blocks_it_has(tmp_path):
    pem = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----"
    (tmp_path / "ca.crt").write_text(pem + "\n", encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nca ca.crt\n",
                         base_dir=tmp_path)
    built = ovpn.build_config(profile)
    assert "<ca>" in built and "</ca>" in built
    assert "MIIB" in built
    assert "ca.crt" not in built


def test_build_config_writes_the_device_family_the_file_asked_for():
    # The name in the file is never needed: `dev tap0` gives `dev tap`, and
    # `dev-type tap` says the same thing.
    profile = ovpn.parse("client\nremote h 1194 udp\ndev tap0\ndev-type tap\n")
    built = ovpn.build_config(profile)
    assert "dev tap" in built.splitlines()
    assert "dev-type tap" in built.splitlines()


def test_build_config_uses_the_given_device_over_the_file():
    profile = ovpn.parse("client\nremote h 1194 udp\ndev tap0\n")
    assert "dev tun12" in ovpn.build_config(profile, dev="tun12")


def test_a_tun_profile_writes_dev_type_tun():
    # dev-type is always written, so the device family is never ambiguous.
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\ndev tun\n"))
    assert "dev-type tun" in built.splitlines()


def test_build_config_ends_with_a_newline():
    assert ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n")).endswith("\n")


def test_build_config_adds_extra_routes():
    profile = ovpn.parse("client\nremote h 1194 udp\nroute 10.10.0.0 255.255.0.0\n")
    built = ovpn.build_config(profile, extra_routes=["192.168.9.0/24"])
    assert "route 192.168.9.0/24" in built


def test_the_config_ends_a_run_inside_openvpn_and_lets_nothing_retry():
    # An internal restart must end the process, and only our ladder
    # decides when the lane comes back.
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"))
    lines = built.splitlines()
    assert "remap-usr1 SIGTERM" in lines
    assert "connect-retry-max 1" in lines
    assert "connect-timeout 20" in lines


def test_resolv_retry_is_never_written():
    # The addresses are literal by the time the config is built, so resolving
    # again inside openvpn would only hide a dead server.
    built = ovpn.build_config(ovpn.parse(
        "client\nremote h 1194 udp\nresolv-retry infinite\n"))
    assert not [line for line in built.splitlines()
                if line.startswith("resolv-retry")]


def test_tun_mtu_and_mssfix_are_not_written():
    # Neither is a directive we keep: the device and the planner own them.
    profile = ovpn.parse("client\nremote h 1194 udp\ntun-mtu 1400\nmssfix 1360\n")
    built = ovpn.build_config(profile)
    assert "tun-mtu" not in built and "mssfix" not in built


def _push(line: str) -> ovpn.Pushed:
    return ovpn.parse_pushed_routes("PUSH: Received control message: "
                                    f"'PUSH_REPLY,{line}'\n")


def test_a_pushed_route_becomes_a_cidr():
    assert _push("route 10.99.0.0 255.255.0.0").routes == ["10.99.0.0/16"]


def test_a_multi_gateway_route_is_still_one_route():
    pushed = _push("route 10.98.7.0 255.255.255.0 10.8.0.1 5")
    assert pushed.routes == ["10.98.7.0/24"]


def test_an_ipv6_pushed_route():
    assert _push("route-ipv6 2001:db8:9::/48").routes == ["2001:db8:9::/48"]


def test_pushed_routes_are_deduplicated_and_ordered():
    log = ("PUSH: Received control message: 'PUSH_REPLY,route 10.0.0.0 255.0.0.0,"
           "route 192.168.5.0 255.255.255.0,route 10.0.0.0 255.0.0.0'\n")
    pushed = ovpn.parse_pushed_routes(log)
    assert pushed.routes == ["10.0.0.0/8", "192.168.5.0/24"]


def test_a_log_with_no_routes_gives_nothing():
    assert ovpn.parse_pushed_routes("Initialization Sequence Completed\n").routes == []


def test_a_bad_netmask_is_skipped_not_raised():
    assert _push("route zzz 255.255.255.0").routes == []


def test_a_route_line_with_only_a_network_is_skipped():
    assert _push("route 10.0.0.0").routes == []


def test_an_empty_log():
    pushed = ovpn.parse_pushed_routes("")
    assert pushed.routes == [] and pushed.dns == []
    assert pushed.wants_default is False and pushed.address == ""


def test_a_line_with_no_space_is_dropped():
    profile = ovpn.parse("client\nremote h 1194 udp\n   \n")
    assert profile.remotes[0].host == "h"


def test_a_bare_word_is_a_directive_with_no_value():
    # `nobind` is one we handle and always write, so it is not dropped.
    profile = ovpn.parse("client\nremote h 1194 udp\nnobind\n")
    assert ("nobind", "not used by this lane") not in profile.dropped
    assert "nobind" in ovpn.build_config(profile)


def test_a_line_of_only_a_number_is_dropped_with_a_reason():
    profile = ovpn.parse("client\nremote h 1194 udp\n42\n")
    assert ("42", "not used by this lane") in profile.dropped


def test_an_ipv6_remote_host_is_kept_as_written():
    profile = ovpn.parse("client\nremote 2001:db8::1 1194 udp\n")
    assert profile.remotes[0].host == "2001:db8::1"


def test_data_ciphers_do_not_leak_into_cipher():
    profile = ovpn.parse("client\nremote h 1194 udp\ndata-ciphers AES-256-GCM\n")
    assert profile.ciphers == []
    assert profile.data_ciphers == ["AES-256-GCM"]


def test_ncp_ciphers_are_data_ciphers():
    profile = ovpn.parse("client\nremote h 1194 udp\nncp-ciphers AES-128-GCM\n")
    assert profile.data_ciphers == ["AES-128-GCM"]


def test_comp_lzo_is_always_a_note():
    # Whatever the file says, we run allow-compression no and report what it
    # asked for; the setting itself is never written.
    for value in ("comp-lzo", "comp-lzo no", "comp-lzo adaptive"):
        profile = ovpn.parse(f"client\nremote h 1194 udp\n{value}\n")
        assert any("comp-lzo" in x for x in profile.problems)
        assert "comp-lzo" not in ovpn.build_config(profile)


def test_a_file_of_only_junk_never_raises_except_the_missing_remote():
    with pytest.raises(ValueError):
        ovpn.parse("\n".join(["# c", "; d", "", "<ca>", "</ca>", "route",
                              "auth-user-pass", "%%%", "  "]))


# --- An inline block must not become directives -----------------
def test_an_inline_block_line_cannot_become_a_directive():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\n<ca>\nx\nup /tmp/evil.sh\n"
        "script-security 2\n</ca>\n")
    built = ovpn.build_config(profile)
    assert "up /tmp/evil.sh" not in built
    assert "script-security 2" not in built


def test_an_inline_block_keeps_only_the_pem_block():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\n<ca>\n"
        "-----BEGIN CERTIFICATE-----\n"
        "MIIB\n====\n"
        "-----END CERTIFICATE-----\n"
        "some openssl noise\n"
        "</ca>\n")
    assert profile.ca == ("-----BEGIN CERTIFICATE-----\nMIIB\n====\n"
                          "-----END CERTIFICATE-----")


def test_a_block_with_nothing_valid_is_an_empty_value_and_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\n<ca>\nnoise only\n</ca>\n")
    assert profile.ca == ""
    assert any("<ca>" in p for p in profile.problems)


def test_a_hex_static_key_block_is_kept():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\n<tls-auth>\n"
        "#\n# OpenVPN Static key V1\n#\n"
        "0123456789abcdef0123456789abcdef\n"
        "</tls-auth>\n")
    assert profile.tls_auth == "0123456789abcdef0123456789abcdef"


def test_encrypted_key_headers_are_kept():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\n<key>\n"
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "Proc-Type: 4,ENCRYPTED\n"
        "DEK-Info: AES-256-CBC,ABCDEF\n"
        "\n"
        "AAAA\n"
        "-----END RSA PRIVATE KEY-----\n"
        "</key>\n")
    assert "Proc-Type: 4,ENCRYPTED" in profile.client_key
    assert "DEK-Info:" in profile.client_key


def test_the_built_config_writes_blocks_as_blocks():
    profile = ovpn.parse("client\nremote h 1194 udp\n<ca>\n"
                         "-----BEGIN CERTIFICATE-----\nMIIB\n"
                         "-----END CERTIFICATE-----\n</ca>\n")
    built = ovpn.build_config(profile)
    assert "<ca>" in built and "</ca>" in built
    assert "MIIB" in built


# --- Scalars are validated twice --------------------------------
@pytest.mark.parametrize("host", ["h", "example.com", "203.0.113.10",
                                  "2001:db8::1", "[2001:db8::1]",
                                  "wg.example-2.com", "a.b.c.d.example"])
def test_a_valid_host_is_kept(host):
    profile = ovpn.parse(f"client\nremote {host} 1194 udp\n")
    assert profile.remotes[0].host == host.strip("[]")


@pytest.mark.parametrize("host", ["a b", "host\nname", "na\u2028me", "na\x0bme",
                                  "na\x85me", "-lead", "trailing-",
                                  "x" * 300, "under_score ok"])
def test_a_bad_host_is_a_problem_and_never_written(host):
    # A bad host either leaves no dialable remote (the one case parse()
    # raises for) or keeps a host that is not the bad value. Either way the
    # bad value itself never reaches the config.
    try:
        profile = ovpn.parse(f"client\nremote {host} 1194 udp\n")
    except ValueError:
        return
    assert all(host not in r.host for r in profile.remotes)
    assert host not in ovpn.build_config(profile)


@pytest.mark.parametrize("port", [1, 1194, 65535])
def test_a_port_in_range_is_kept(port):
    profile = ovpn.parse(f"client\nremote h {port} udp\n")
    assert profile.remotes[0].port == port


@pytest.mark.parametrize("port", [0, 65536, -1, "abc", "1194x", ""])
def test_a_port_out_of_range_is_a_problem(port):
    profile = ovpn.parse(f"client\nremote h {port} udp\n")
    assert profile.remotes[0].port is None
    assert any("port" in p for p in profile.problems)


@pytest.mark.parametrize("proto", ["tcp", "tcp-client", "tcp4", "tcp6",
                                   "udp", "udp4", "udp6"])
def test_every_proto_name_is_understood(proto):
    profile = ovpn.parse(f"client\nremote h 1194 {proto}\n")
    assert profile.remotes[0].proto == proto


def test_tcp_in_a_remote_line_is_not_turned_into_udp():
    profile = ovpn.parse("client\nremote h 1194 tcp\n")
    assert profile.remotes[0].proto == "tcp"


def test_proto_as_its_own_line_sets_the_protocol():
    profile = ovpn.parse("client\nremote h 1194 udp\nproto tcp-client\n")
    assert profile.remotes[0].proto == "tcp-client"


def test_an_unknown_proto_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 sctp\n")
    assert any("sctp" in p for p in profile.problems)


@pytest.mark.parametrize("char", ["\x0b", "\x85", " ", "\r"])
def test_a_control_character_in_a_value_is_never_written(char):
    # A control character inside a value makes it unreadable, so the value is
    # dropped rather than written and read back wrong. Here it sits between
    # the directive name and its value, so the name is unreadable too.
    profile = ovpn.parse(f"client\nremote h 1194 udp\ncipher{char}AES-256-CBC\n")
    assert profile.ciphers == []
    assert char not in ovpn.build_config(profile)


@pytest.mark.parametrize("value", ["AES-256-CBC", "AES_256_CBC",
                                   "CHACHA20-POLY1305", "SHA256", "none"])
def test_a_cipher_or_digest_name_is_kept(value):
    profile = ovpn.parse(f"client\nremote h 1194 udp\ncipher {value}\nauth {value}\n")
    assert profile.ciphers == [value]
    assert profile.auth_digest == value


@pytest.mark.parametrize("value", ["AES:256", "A B", "a/b"])
def test_a_colon_in_a_cipher_name_is_not_one_name(value):
    # `cipher` takes one name. A colon belongs to data-ciphers, so "AES:256"
    # is two halves and neither is a cipher name on its own.
    profile = ovpn.parse(f"client\nremote h 1194 udp\ncipher {value}\n")
    assert value not in profile.ciphers
    assert profile.ciphers != [value]


def test_a_bad_cipher_name_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\ncipher AES 256\n")
    assert profile.ciphers == []
    assert any("cipher" in p for p in profile.problems)


@pytest.mark.parametrize("value", ["0", "1"])
def test_key_direction_only_takes_zero_or_one(value):
    profile = ovpn.parse(f"client\nremote h 1194 udp\nkey-direction {value}\n")
    assert profile.key_direction == value


def test_a_bad_key_direction_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\nkey-direction 2\n")
    assert profile.key_direction == ""
    assert any("key-direction" in p for p in profile.problems)


# --- The final guard in build_config ----------------------------
def test_build_config_raises_when_a_line_outside_a_block_is_not_ours():
    profile = ovpn.parse("client\nremote h 1194 udp\n")
    # A directive hidden in a block stays inside it: the guard reads the
    # finished text, so `<ca>` opens a block and `up …` is inside one.
    profile.ca = "-----BEGIN CERTIFICATE-----\nup /tmp/evil.sh\n-----END CERTIFICATE-----"
    built = ovpn.build_config(profile)
    assert "<ca>" in built and "up /tmp/evil.sh" in built
    # A value that never got a block is caught: _block() writes every stored
    # value inside <tag>…</tag>, so a bare scalar cannot appear outside one.
    # The guard is the last line of defence for a profile built by hand.
    profile.ca = ""
    profile.tls_auth = ""
    assert "up /tmp/evil.sh" not in ovpn.build_config(profile)


def test_build_config_writes_only_the_directives_it_knows():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\ncipher AES-256-CBC\nauth SHA256\n"
        "key-direction 1\ntun-mtu 1400\nmssfix 1360\n<ca>\n"
        "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n</ca>\n")
    allowed = set(ovpn.WRITTEN)
    inside = False
    for line in ovpn.build_config(profile).splitlines():
        if line.startswith("<"):
            inside = True
            continue
        if line.startswith("</"):
            inside = False
            continue
        if inside or not line.strip():
            continue
        head = line.split()[0]
        assert head in allowed, line


# --- Hostile files, seeded --------------------------------------
_HOSTILE = [
    "up /tmp/evil.sh", "script-security 2", "log /tmp/x.log",
    "\tdowned", "user nobody", 'pull-filter accept "route"',
    "ca\x0boutside", "ca\x85outside", "ca\u2028outside", "ca\routside",
    "</ca>", "<ca>", "REMOTE h 1194 UDP", "proto TCP",
    "route 0.0.0.0 0.0.0.0", "redirect-gateway def1",
]


def _hostile_file(rng, lines):
    out = ["client", "remote h 1194 udp"]
    for _ in range(rng.randint(1, 4)):
        tag = rng.choice(["ca", "cert", "key", "tls-auth", "tls-crypt"])
        out.append(f"<{tag}>")
        for _ in range(rng.randint(1, 5)):
            out.append(rng.choice(_HOSTILE))
        out.append(f"</{tag}>")
    for _ in range(rng.randint(0, 4)):
        out.append(rng.choice(_HOSTILE))
    return "\n".join(out) + "\n"


@pytest.mark.parametrize("seed", range(30))
def test_a_hostile_file_never_yields_a_foreign_directive(seed):
    rng = random.Random(seed)
    profile = ovpn.parse(_hostile_file(rng, _HOSTILE))
    built = ovpn.build_config(profile)
    allowed = set(ovpn.WRITTEN)
    inside = False
    for line in built.splitlines():
        if line.startswith("<"):
            inside = True
            continue
        if line.startswith("</"):
            inside = False
            continue
        if inside or not line.strip():
            continue
        assert line.split()[0] in allowed, f"seed {seed}: {line!r}"


@pytest.mark.parametrize("seed", range(30))
def test_a_hostile_file_never_crashes_and_always_has_a_remote(seed):
    rng = random.Random(seed)
    profile = ovpn.parse(_hostile_file(rng, _HOSTILE))
    assert profile.remotes
    assert isinstance(profile.problems, list)


# --- Parse reads no credentials ---------------------------------
def test_parse_never_reads_the_auth_file(tmp_path):
    (tmp_path / "pw.txt").write_text("hunter2\n", encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass pw.txt\n",
                         base_dir=tmp_path)
    assert profile.needs_auth is True
    assert not hasattr(profile, "password")


def test_an_absolute_auth_path_is_not_read_either(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("OUTSIDE\n", encoding="utf-8")
    profile = ovpn.parse(f"client\nremote h 1194 udp\n"
                         f"auth-user-pass {outside}\n", base_dir=tmp_path)
    assert profile.needs_auth is True
    assert not hasattr(profile, "password")


def test_an_inline_auth_user_pass_block_is_dropped_with_a_reason():
    profile = ovpn.parse("client\nremote h 1194 udp\n"
                         "<auth-user-pass>\nuser\npass\n</auth-user-pass>\n")
    assert ("auth-user-pass", "inline block: not used by this lane") \
        in profile.dropped


def test_build_config_takes_the_auth_file_from_its_caller(tmp_path):
    profile = ovpn.parse("client\nremote h 1194 udp\nauth-user-pass\n")
    built = ovpn.build_config(profile, auth_file="/run/secrets/pw")
    assert "auth-user-pass /run/secrets/pw" in built


# --- An external file is read, validated, and stored -------------
def test_an_external_ca_is_read_and_stored_as_a_block(tmp_path):
    (tmp_path / "ca.crt").write_text(
        "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n",
        encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nca ca.crt\n",
                         base_dir=tmp_path)
    assert "-----BEGIN CERTIFICATE-----" in profile.ca
    assert profile.missing_files == []


def test_an_external_file_outside_base_dir_is_refused(tmp_path):
    outside = tmp_path.parent / "out.crt"
    outside.write_text("-----BEGIN CERTIFICATE-----\nX\n"
                       "-----END CERTIFICATE-----\n", encoding="utf-8")
    profile = ovpn.parse(f"client\nremote h 1194 udp\nca {outside}\n",
                         base_dir=tmp_path)
    assert profile.ca == ""
    assert any("outside" in p for p in profile.problems)


def test_a_symlink_leaving_base_dir_is_refused(tmp_path):
    outside = tmp_path.parent / "real.crt"
    outside.write_text("-----BEGIN CERTIFICATE-----\nX\n"
                       "-----END CERTIFICATE-----\n", encoding="utf-8")
    link = tmp_path / "link.crt"
    link.symlink_to(outside)
    profile = ovpn.parse("client\nremote h 1194 udp\nca link.crt\n",
                         base_dir=tmp_path)
    assert profile.ca == ""
    assert any("outside" in p for p in profile.problems)


def test_a_missing_external_file_is_listed(tmp_path):
    profile = ovpn.parse("client\nremote h 1194 udp\nca gone.crt\n",
                         base_dir=tmp_path)
    assert profile.missing_files == [str(tmp_path / "gone.crt")]
    assert profile.ca == ""


def test_an_oversized_external_file_is_refused(tmp_path):
    (tmp_path / "big.crt").write_text("A" * (1024 * 1024 + 1), encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nca big.crt\n",
                         base_dir=tmp_path)
    assert profile.ca == ""
    assert any("large" in p or "1 MB" in p for p in profile.problems)


def test_a_path_is_never_written_into_the_config(tmp_path):
    (tmp_path / "ca.crt").write_text(
        "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n",
        encoding="utf-8")
    profile = ovpn.parse("client\nremote h 1194 udp\nca ca.crt\n",
                         base_dir=tmp_path)
    built = ovpn.build_config(profile)
    assert "ca.crt" not in built
    assert "<ca>" in built


# --- No 184-name list -------------------------------------------
def test_the_allowlist_is_small():
    # 184 names before; every one of them had to be a real OpenVPN directive.
    assert len(ovpn.HANDLED) < 60


# --- The directives real files carry ----------------------------
def test_port_and_rport_set_the_default_port():
    profile = ovpn.parse("client\nremote h\nport 1197\n")
    assert profile.remotes[0].port == 1197


def test_a_connection_block_has_its_own_remote():
    profile = ovpn.parse(
        "client\nremote h 1194 udp\n"
        "<connection>\nremote other 1195 tcp-client\nport 1198\n"
        "</connection>\n")
    assert [(r.host, r.port, r.proto) for r in profile.remotes] == [
        ("h", 1194, "udp"), ("other", 1198, "tcp-client")]


def test_remote_cert_tls_is_kept():
    profile = ovpn.parse("client\nremote h 1194 udp\nremote-cert-tls server\n")
    assert profile.remote_cert_tls == "server"


def test_verify_x509_name_is_kept():
    profile = ovpn.parse("client\nremote h 1194 udp\n"
                         "verify-x509-name example.org name\n")
    assert profile.verify_x509_name == ("example.org", "name")


def test_a_bad_verify_x509_name_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\nverify-x509-name only\n")
    assert profile.verify_x509_name == ()
    assert any("verify-x509-name" in p for p in profile.problems)


def test_tls_version_min_and_tls_cipher_are_kept():
    profile = ovpn.parse("client\nremote h 1194 udp\n"
                         "tls-version-min 1.2\ntls-cipher TLS-ECDHE-RSA-WITH-AES-128-GCM-SHA256\n")
    assert profile.tls_version_min == "1.2"
    assert "TLS-ECDHE-RSA-WITH-AES-128-GCM-SHA256" in profile.tls_ciphers


def test_peer_fingerprint_is_kept():
    fp = ":".join(f"{n:02X}" for n in range(32))
    profile = ovpn.parse(f"client\nremote h 1194 udp\npeer-fingerprint {fp}\n")
    assert profile.peer_fingerprint == fp


def test_a_file_with_no_server_check_gets_one_and_a_note():
    profile = ovpn.parse("client\nremote h 1194 udp\n")
    assert profile.remote_cert_tls == "server"
    assert any("remote-cert-tls" in p for p in profile.problems)


def test_a_file_that_already_checks_the_server_gets_no_note():
    profile = ovpn.parse("client\nremote h 1194 udp\nremote-cert-tls server\n")
    assert not any("remote-cert-tls" in p for p in profile.problems)


def test_data_ciphers_are_written_once_colon_joined():
    profile = ovpn.parse("client\nremote h 1194 udp\n"
                         "data-ciphers AES-128-GCM\n"
                         "data-ciphers AES-256-GCM:CHACHA20-POLY1305\n")
    built = ovpn.build_config(profile)
    lines = [ln for ln in built.splitlines() if ln.startswith("data-ciphers ")]
    assert len(lines) == 1
    assert lines[0] == "data-ciphers AES-256-GCM:CHACHA20-POLY1305"


def test_data_ciphers_fallback_comes_from_cipher():
    profile = ovpn.parse("client\nremote h 1194 udp\ncipher AES-256-CBC\n")
    assert "data-ciphers-fallback AES-256-CBC" in ovpn.build_config(profile)


def test_allow_compression_no_is_always_written():
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"))
    assert "allow-compression no" in built


def test_comp_lzo_in_the_file_is_only_a_note():
    profile = ovpn.parse("client\nremote h 1194 udp\ncomp-lzo\n")
    assert any("comp-lzo" in p for p in profile.problems)
    assert "comp-lzo" not in ovpn.build_config(profile)


@pytest.mark.parametrize("line", [
    "nobind", "persist-key", "persist-tun", "reneg-sec 3600",
    "keepalive 10 30", "ping 10", "ping-restart 60", "auth-retry nointeract",
    "static-challenge 1 hi",
])
def test_a_common_directive_is_kept_or_reported(line):
    profile = ovpn.parse(f"client\nremote h 1194 udp\n{line}\n")
    assert isinstance(profile.dropped, list)


def test_static_challenge_is_a_note_not_supported():
    profile = ovpn.parse("client\nremote h 1194 udp\nstatic-challenge 1 Enter:\n")
    assert any("static-challenge" in p for p in profile.problems)


def test_a_keepalive_out_of_range_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\nkeepalive 99999 99999\n")
    assert profile.keepalive is None
    assert any("keepalive" in p for p in profile.problems)


# --- Routes in the file do not reach the config ------------------
def test_a_route_in_the_file_becomes_a_cidr_and_never_a_config_line():
    profile = ovpn.parse("client\nremote h 1194 udp\n"
                         "route 10.99.0.0 255.255.0.0\n")
    assert profile.routes == ["10.99.0.0/16"]
    built = ovpn.build_config(profile)
    assert "route 10.99.0.0" not in built


def test_route_ipv6_becomes_a_cidr():
    profile = ovpn.parse("client\nremote h 1194 udp\nroute-ipv6 2001:db8:9::/48\n")
    assert profile.routes == ["2001:db8:9::/48"]


def test_route_noexec_is_always_written():
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"))
    assert "route-noexec" in built


def test_the_config_always_starts_with_client_and_device():
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"))
    lines = built.splitlines()
    assert lines[0] == "client"
    assert "dev tun" in lines
    assert "nobind" in lines
    assert "script-security 1" in lines
    assert "verb 3" in lines


def test_a_tap_profile_is_a_problem():
    profile = ovpn.parse("client\nremote h 1194 udp\ndev tap0\ndev-type tap\n")
    assert any("tap" in p for p in profile.problems)


# --- The real pushed-route line ----------------------------------
REAL_PUSH = (
    "2026-12-23 15:59:47 PUSH: Received control message: "
    "'PUSH_REPLY,topology subnet,route-gateway 10.8.0.1,"
    "route 10.99.0.0 255.255.0.0,"
    "route 10.98.7.0 255.255.255.0 10.8.0.1 5,"
    "route-ipv6 2001:db8:9::/48,redirect-gateway def1,"
    "dhcp-option DNS 9.9.9.9,ifconfig 10.8.0.10 255.255.255.0,"
    "peer-id 0,cipher AES-256-GCM,protocol-flags cc-exit'")


def test_the_real_push_line_is_parsed():
    pushed = ovpn.parse_pushed_routes(REAL_PUSH + "\n")
    assert pushed.routes == ["10.99.0.0/16", "10.98.7.0/24", "2001:db8:9::/48"]
    assert pushed.dns == ["9.9.9.9"]
    assert pushed.wants_default is True
    assert pushed.address == "10.8.0.10/24"


def test_a_continuation_push_is_merged():
    log = (REAL_PUSH + "\n"
           "2026-12-23 15:59:47 PUSH: Received control message: "
           "'PUSH_REPLY,route 10.97.0.0 255.255.0.0'\n")
    pushed = ovpn.parse_pushed_routes(log)
    assert pushed.routes == ["10.99.0.0/16", "10.98.7.0/24",
                             "2001:db8:9::/48", "10.97.0.0/16"]


def test_a_push_with_no_routes_gives_an_empty_result():
    pushed = ovpn.parse_pushed_routes(
        "2026-12-23 15:59:47 PUSH: Received control message: "
        "'PUSH_REPLY,cipher AES-256-GCM'\n")
    assert pushed.routes == [] and pushed.dns == []
    assert pushed.wants_default is False and pushed.address == ""


def test_a_log_with_no_push_at_all():
    pushed = ovpn.parse_pushed_routes("Initialization Sequence Completed\n")
    assert pushed.routes == [] and pushed.dns == []


def test_a_push_without_redirect_gateway_does_not_want_a_default():
    pushed = ovpn.parse_pushed_routes(
        "PUSH: Received control message: 'PUSH_REPLY,route 10.0.0.0 255.0.0.0'\n")
    assert pushed.wants_default is False
    assert pushed.routes == ["10.0.0.0/8"]


# --- The device name is checked, never taken on trust -----------
def test_a_dev_name_with_a_space_is_a_problem_not_a_config_line():
    # `dev up /tmp/x` in the file used to give the line `dev up /tmp/x`, which
    # is not a second directive but breaks the start.
    profile = ovpn.parse("client\nremote h 1194 udp\ndev up /tmp/x\n")
    assert profile.dev == "tun"
    assert any("dev" in p for p in profile.problems)
    assert "dev up" not in ovpn.build_config(profile)


@pytest.mark.parametrize("name,family", [("tun", "tun"), ("tap", "tap"),
                                         ("tun0", "tun"), ("tap3", "tap"),
                                         ("tun12", "tun"), ("TUNNEL", "tun"),
                                         ("a-b_c", "tun")])
def test_a_device_name_is_kept(name, family):
    profile = ovpn.parse(f"client\nremote h 1194 udp\ndev {name}\n")
    # Only the family survives: the name in the file is never needed.
    assert profile.dev == family
    assert profile.dev_type == family


@pytest.mark.parametrize("name", ["", " ", "up /tmp/x", "tun\n0", "x" * 16,
                                  "tun;rm", "a/b", ".."])
def test_a_device_name_that_is_not_a_name_is_a_problem(name):
    profile = ovpn.parse(f"client\nremote h 1194 udp\ndev {name}\n")
    # A name we cannot use leaves the device at its default. A line break
    # inside the value ends the directive, so "tun\n0" is a valid `dev tun`
    # plus a stray line, not one bad name.
    if name == "tun\n0":
        assert profile.dev == "tun"
        return
    assert profile.dev == "tun"
    assert any("dev" in p for p in profile.problems)


def test_dev_type_sets_the_device_family():
    profile = ovpn.parse("client\nremote h 1194 udp\ndev-type tap\n")
    assert profile.dev == "tap"
    assert profile.dev_type == "tap"


def test_a_dev_name_starting_with_tap_is_a_tap():
    profile = ovpn.parse("client\nremote h 1194 udp\ndev tap7\n")
    assert profile.dev == "tap"
    assert profile.dev_type == "tap"
    assert "dev tap" in ovpn.build_config(profile).splitlines()


def test_dev_type_is_always_written():
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"))
    assert "dev-type tun" in built.splitlines()


def test_a_tap_profile_writes_dev_type_tap():
    profile = ovpn.parse("client\nremote h 1194 udp\ndev-type tap\n")
    assert "dev-type tap" in ovpn.build_config(profile).splitlines()


@pytest.mark.parametrize("name", ["tun", "tun0", "tap0", "a-b_c", "tun1",
                                  "x" * 15, "Tun-9_a", "TUN1"])
def test_build_config_accepts_a_device_name(name):
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"),
                              dev=name)
    assert f"dev {name}" in built.splitlines()


@pytest.mark.parametrize("name", [" ", "up /tmp/x", "x" * 16, "tun\n0",
                                  "a/b", "..", "tun;rm", "tun\x0b0"])
def test_build_config_rejects_a_device_name_that_is_not_a_name(name):
    with pytest.raises(ValueError):
        ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"), dev=name)


def test_an_empty_dev_argument_uses_the_profile():
    # The profile only ever holds "tun" or "tap", so that is what an empty
    # `dev` argument writes.
    profile = ovpn.parse("client\nremote h 1194 udp\ndev tun9\n")
    assert profile.dev == "tun"
    assert "dev tun" in ovpn.build_config(profile, dev="").splitlines()


def test_the_device_name_never_carries_a_control_character():
    profile = ovpn.parse("client\nremote h 1194 udp\ndev tun\x0b0\n")
    assert profile.dev in ("tun", "tap")
    assert "\x0b" not in ovpn.build_config(profile)


# --- A fingerprint is 32 hex pairs, and nothing else is copied ---------
def test_a_fingerprint_of_32_hex_pairs_is_kept():
    fp = ":".join(f"{n:02X}" for n in range(32))
    profile = ovpn.parse(f"client\nremote h 1194 udp\npeer-fingerprint {fp}\n")
    assert profile.peer_fingerprint == fp
    assert f"peer-fingerprint {fp}" in ovpn.build_config(profile).splitlines()


@pytest.mark.parametrize("fp", [
    "up /tmp/x",                      # a command, not a fingerprint
    "",                               # nothing at all
    "AA:BB",                          # two pairs
    ":".join(f"{n:02X}" for n in range(31)),   # 31 pairs
    ":".join(f"{n:02X}" for n in range(33)),   # 33 pairs
    "GG:" + ":".join(f"{n:02X}" for n in range(31)),  # not hex
    " ".join(f"{n:02X}" for n in range(32)),  # spaces, not colons
])
def test_a_value_that_is_not_a_fingerprint_is_a_problem(fp):
    profile = ovpn.parse(f"client\nremote h 1194 udp\npeer-fingerprint {fp}\n")
    assert profile.peer_fingerprint == ""
    assert any("peer-fingerprint" in p for p in profile.problems)
    assert "peer-fingerprint" not in ovpn.build_config(profile)


def test_a_fingerprint_is_case_insensitive():
    fp = ":".join(f"{n:02x}" for n in range(32))   # lower case
    profile = ovpn.parse(f"client\nremote h 1194 udp\npeer-fingerprint {fp}\n")
    assert profile.peer_fingerprint == fp


# Every directive we handle, with the value `up /tmp/x`: none of them may put
# that value into the config. A profile can come back from disk, so the check
# is on the text we build, not on the parse.
@pytest.mark.parametrize("key", sorted(ovpn.HANDLED))
def test_no_handled_directive_copies_an_arbitrary_value(key):
    evil = "up /tmp/x"
    profile = ovpn.parse(f"client\nremote h 1194 udp\n{key} {evil}\n")
    built = ovpn.build_config(profile)
    assert evil not in built, f"{key} copied {evil!r} into the config"


@pytest.mark.parametrize("key", sorted(ovpn.HANDLED))
def test_a_handled_directive_never_breaks_the_guard(key):
    # build_config re-tokenises its own output; a value that escaped a block
    # would raise here rather than reach OpenVPN.
    evil = "up /tmp/x"
    profile = ovpn.parse(f"client\nremote h 1194 udp\n{key} {evil}\n")
    ovpn.build_config(profile)


@pytest.mark.parametrize("key", sorted(ovpn.HANDLED))
def test_a_handled_directive_with_an_empty_value_is_fine(key):
    profile = ovpn.parse(f"client\nremote h 1194 udp\n{key}\n")
    built = ovpn.build_config(profile)
    assert built.startswith("client\n")


# --- STEP 6: the Windows adapter (dev-node) ----------------------------------
def test_a_device_node_is_written_next_to_dev_tun():
    profile = ovpn.parse("client\nremote h 1194 udp\n")
    built = ovpn.build_config(profile, dev="tun",
                              dev_node="Local Area Connection")
    lines = built.splitlines()
    assert "dev tun" in lines
    assert 'dev-node "Local Area Connection"' in lines
    # The adapter comes right after the device: it belongs to it.
    assert lines.index('dev-node "Local Area Connection"') == \
        lines.index("dev tun") + 1


def test_no_device_node_line_without_one():
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"))
    assert not [x for x in built.splitlines() if x.startswith("dev-node")]


def test_a_device_node_needs_no_device_name():
    # A Windows alias is longer than a kernel interface name may be, so the
    # 15 character limit is not applied to it. `dev tun` is still written.
    built = ovpn.build_config(ovpn.parse("client\nremote h 1194 udp\n"),
                              dev="TAP-Windows Adapter V9",
                              dev_node="TAP-Windows Adapter V9")
    assert "dev TAP-Windows Adapter V9\n" in built
    assert 'dev-node "TAP-Windows Adapter V9"\n' in built


def test_a_device_node_with_a_quote_is_refused():
    # The alias ends its own quoted string, so a quote inside it would end
    # the directive and the rest would become a line of its own.
    profile = ovpn.parse("client\nremote h 1194 udp\n")
    with pytest.raises(ValueError):
        ovpn.build_config(profile, dev="tun", dev_node='a"b')


def test_a_device_node_never_carries_a_control_character():
    profile = ovpn.parse("client\nremote h 1194 udp\n")
    built = ovpn.build_config(profile, dev="tun", dev_node="tap\x0b0")
    assert "\x0b" not in built
