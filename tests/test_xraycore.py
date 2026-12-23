"""The core choice: which Xray binary a config needs, and which one runs it.

Verified against the two real bundled binaries (v26.11.9 main, v26.3.27
legacy) where they are present: the newer core refuses plaintext VLESS/Trojan
and Shadowsocks method "none" on a non-private address; the legacy core
accepts all of them.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import speedtest, xraycheck, xraycore
from xrayui.core.profiles import Profile

ROOT = Path(__file__).resolve().parent.parent


def _vless(address: str = "a.example.com", security: str = "none",
           encryption: str = "none") -> dict:
    return {"tag": "proxy", "protocol": "vless",
            "settings": {"vnext": [{"address": address, "port": 443,
                                    "users": [{"id": "u", "encryption": encryption}]}]},
            "streamSettings": {"network": "tcp", "security": security}}


def _trojan(address: str = "a.example.com", security: str = "none") -> dict:
    return {"tag": "proxy", "protocol": "trojan",
            "settings": {"servers": [{"address": address, "port": 443,
                                      "password": "pw"}]},
            "streamSettings": {"network": "tcp", "security": security}}


def _ss(address: str = "a.example.com", method: str = "aes-256-gcm") -> dict:
    return {"tag": "proxy", "protocol": "shadowsocks",
            "settings": {"servers": [{"address": address, "port": 8388,
                                      "method": method, "password": "pw"}]},
            "streamSettings": {"network": "tcp", "security": "none"}}


def _cfg(*outbounds: dict) -> dict:
    return {"outbounds": list(outbounds)}


# -- needs_legacy: every protocol/security combination -----------------------
@pytest.mark.parametrize("outbound,expected", [
    # Plaintext VLESS on a public address: the newer core refuses it.
    (_vless(), True),
    (_vless(security=""), True),
    (_vless(encryption=""), True),
    # A VLESS encryption the core understands needs no legacy core.
    (_vless(encryption="mlkem768x25519kyber768"), False),
    # TLS / REALITY need no legacy core.
    (_vless(security="tls"), False),
    (_vless(security="reality"), False),
    # Plaintext Trojan on a public address.
    (_trojan(), True),
    (_trojan(security=""), True),
    (_trojan(security="tls"), False),
    # Shadowsocks: the method decides, not the security.
    (_ss(), False),
    (_ss(method="none"), True),
    (_ss(method="plain"), True),
    (_ss(method="NONE"), True),
])
def test_needs_legacy_per_outbound(outbound, expected):
    assert xraycore.needs_legacy(_cfg(outbound)) is expected


def test_needs_legacy_is_any_outbound():
    cfg = _cfg(_vless(security="tls"), _trojan())
    assert xraycore.needs_legacy(cfg) is True


def test_needs_legacy_private_ip_literal_never_needs_the_legacy_core():
    for outbound in (_vless(address="127.0.0.1"), _vless(address="10.0.0.5"),
                     _vless(address="192.168.1.2"), _vless(address="::1"),
                     _vless(address="fd00::1"), _trojan(address="10.1.2.3"),
                     _ss(address="192.168.0.9", method="none")):
        assert xraycore.needs_legacy(_cfg(outbound)) is False, outbound


@pytest.mark.parametrize("address,private", [
    # Xray's own private networks.
    ("10.0.0.1", True), ("172.16.3.4", True), ("192.168.1.1", True),
    ("127.0.0.1", True), ("fd00::1", True), ("::1", True),
    # ipaddress.is_private is wider; the new core refuses plaintext here,
    # so these must NOT count as private.
    ("198.18.0.5", False), ("198.51.100.11", False), ("192.0.0.5", False),
    ("240.0.0.1", False), ("2001:db8::1", False),
    ("169.254.1.1", False), ("100.64.0.1", False),
    # Not literals at all.
    ("example.com", False), ("", False),
])
def test_private_matches_xrays_own_list(address, private):
    assert xraycore._private(address) is private


@pytest.mark.parametrize("security,encryption", [
    ("", ""), ("", "none"), (None, ""), ("none", "none"),
])
def test_needs_legacy_missing_keys_count_as_plaintext(security, encryption):
    out = _vless()
    if security is None:
        del out["streamSettings"]["security"]
    else:
        out["streamSettings"]["security"] = security
    if encryption is None:
        del out["settings"]["vnext"][0]["users"][0]["encryption"]
    else:
        out["settings"]["vnext"][0]["users"][0]["encryption"] = encryption
    assert xraycore.needs_legacy(_cfg(out)) is True


def test_needs_legacy_missing_security_key_is_plaintext():
    out = _vless()
    del out["streamSettings"]["security"]
    assert xraycore.needs_legacy(_cfg(out)) is True


def test_needs_legacy_missing_encryption_key_is_plaintext():
    out = _vless()
    del out["settings"]["vnext"][0]["users"][0]["encryption"]
    assert xraycore.needs_legacy(_cfg(out)) is True


def test_one_plaintext_user_among_encrypted_ones_needs_legacy():
    # The core refuses the whole outbound if any one user is plaintext.
    encrypted = {"id": "u", "encryption": "mlkem768x25519kyber768"}
    plain = {"id": "v", "encryption": "none"}
    for users in ([encrypted, plain], [plain, encrypted]):
        out = {"tag": "proxy", "protocol": "vless",
               "settings": {"vnext": [{"address": "a.example.com", "port": 443,
                                       "users": users}]},
               "streamSettings": {"network": "tcp", "security": "none"}}
        assert xraycore.needs_legacy(_cfg(out)) is True


def test_every_user_encrypted_needs_no_legacy():
    users = [{"id": "u", "encryption": "mlkem768x25519kyber768"},
             {"id": "v", "encryption": "mlkem768x25519kyber1024"}]
    out = {"tag": "proxy", "protocol": "vless",
           "settings": {"vnext": [{"address": "a.example.com", "port": 443,
                                   "users": users}]},
           "streamSettings": {"network": "tcp", "security": "none"}}
    assert xraycore.needs_legacy(_cfg(out)) is False


def test_needs_legacy_flat_settings_shape():
    # A flat {"address", "port", "users"} settings block (no vnext wrapper).
    flat = {"tag": "proxy", "protocol": "vless",
            "settings": {"address": "a.example.com", "port": 443,
                         "users": [{"id": "u", "encryption": "none"}]},
            "streamSettings": {"network": "tcp", "security": "none"}}
    assert xraycore.needs_legacy(_cfg(flat)) is True
    flat["settings"]["users"][0]["encryption"] = "mlkem768x25519kyber768"
    assert xraycore.needs_legacy(_cfg(flat)) is False


@pytest.mark.parametrize("cfg", [
    {}, {"outbounds": []}, {"outbounds": "not-a-list"}, {"outbounds": [None, 3]},
    {"outbounds": [{"protocol": "vless", "settings": None}]},
    {"outbounds": [{"protocol": "vless", "settings": {"vnext": "no"}}]},
    {"outbounds": [{"protocol": "vless", "settings": {"vnext": [None]}}]},
    {"outbounds": [{"protocol": "trojan", "settings": {"servers": [None]}}]},
    {"outbounds": [{"protocol": "shadowsocks", "settings": {"servers": "x"}}]},
    {"outbounds": [{"protocol": "vless", "streamSettings": None}]},
    "not-a-dict", None, 3,
])
def test_malformed_cfg_never_raises(cfg):
    assert xraycore.needs_legacy(cfg) is False


def test_needs_legacy_ignores_other_protocols():
    # vmess, hysteria and masque carry their own rules; none needs legacy.
    others = [
        {"tag": "proxy", "protocol": "vmess",
         "settings": {"vnext": [{"address": "a.example.com", "port": 443,
                                 "users": [{"id": "u"}]}]},
         "streamSettings": {"network": "tcp", "security": "none"}},
        {"tag": "proxy", "protocol": "hysteria",
         "settings": {"address": "a.example.com", "port": 443},
         "streamSettings": {"network": "hysteria", "security": "tls"}},
        {"tag": "proxy", "protocol": "masque",
         "settings": {"address": "a.example.com", "port": 443},
         "streamSettings": {"network": "masque", "security": "tls"}},
        {"tag": "direct", "protocol": "freedom"},
    ]
    for out in others:
        assert xraycore.needs_legacy(_cfg(out)) is False, out


# -- binary_for ---------------------------------------------------------------
@pytest.fixture
def cores(monkeypatch, tmp_path):
    """A fake main core and a fake legacy core under tmp_path."""
    return cores_for(monkeypatch, tmp_path)


def test_binary_for_picks_legacy_when_needed(cores):
    main, legacy = cores
    assert xraycore.binary_for(_cfg(_trojan())) == legacy


def test_binary_for_picks_main_when_not_needed(cores):
    main, legacy = cores
    assert xraycore.binary_for(_cfg(_vless(security="tls"))) == main


def test_binary_for_falls_back_when_legacy_is_missing(monkeypatch, tmp_path):
    main = tmp_path / "xray"
    main.write_text("#!/bin/sh\n")
    monkeypatch.setattr(paths, "xray_exe", lambda: main)
    monkeypatch.setattr(paths, "legacy_xray_exe", lambda: tmp_path / "legacy" / "xray")
    assert xraycore.binary_for(_cfg(_trojan())) == main


def test_binary_for_keeps_masque_on_the_main_core(monkeypatch, tmp_path):
    # The legacy core has no masque transport: a config carrying one stays on
    # the main core even when another hop needs the legacy one.
    main, legacy = cores_for(monkeypatch, tmp_path)
    masque = {"tag": "proxy", "protocol": "masque",
              "settings": {"address": "1.2.3.4", "port": 443},
              "streamSettings": {"network": "masque", "security": "tls"}}
    mixed = {"outbounds": [masque, _trojan()]}
    assert xraycore.needs_legacy(mixed) is True
    assert xraycore.binary_for(mixed) == main
    assert xraycore.binary_for({"outbounds": [masque]}) == main


def cores_for(monkeypatch, tmp_path):
    main = tmp_path / "xray"
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    legacy = legacy_dir / "xray"
    for path in (main, legacy):
        path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(0o755)
    monkeypatch.setattr(paths, "xray_exe", lambda: main)
    monkeypatch.setattr(paths, "legacy_xray_exe", lambda: legacy)
    return main, legacy


def test_binary_for_file_reads_the_config(monkeypatch, tmp_path, cores):
    main, legacy = cores
    cfg_path = tmp_path / "runtime.json"
    cfg_path.write_text(json.dumps(_cfg(_trojan())))
    assert xraycore.binary_for_file(cfg_path) == legacy
    cfg_path.write_text(json.dumps(_cfg(_vless(security="tls"))))
    assert xraycore.binary_for_file(cfg_path) == main


def test_binary_for_file_falls_back_on_any_error(monkeypatch, tmp_path, cores):
    main, legacy = cores
    assert xraycore.binary_for_file(tmp_path / "missing.json") == main
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert xraycore.binary_for_file(broken) == main
    assert xraycore.binary_for_file(tmp_path) == main  # a directory


# -- speedtest partition: mixed list never shares a batch ---------------------
def test_mixed_profiles_are_split_by_core():
    plaintext = Profile(name="p", protocol="vless", address="pub.example.com",
                        port=443, id="u", uid="plain")
    tls = Profile(name="t", protocol="vless", address="pub.example.com", port=443,
                  id="u", security="tls", sni="pub.example.com", uid="tlsv")
    main, legacy = [], []

    def fake_run_batch(batch, ports, *, url, timeout, iface_alias, on_result,
                       cancel, core_cfg=None):
        batch_uids = [p.uid for p in batch]
        if "plain" in batch_uids and "tlsv" in batch_uids:
            pytest.fail(f"one batch mixed both cores: {batch_uids}")
        (legacy if "plain" in batch_uids else main).extend(batch_uids)
        for p in batch:
            on_result(p.uid, 1.0, None)
        return True

    import threading
    speedtest.real_delay_all(
        [tls, plaintext], lambda *a: None, threading.Event(),
        url="http://x", timeout=1, batch_size=50, iface_alias="Wi-Fi",
        run_batch=fake_run_batch,
    )
    assert main == ["tlsv"]
    assert legacy == ["plain"]


def test_split_by_core_preserves_the_input_order():
    profiles = [
        Profile(protocol="vless", address="a.example.com", port=443, id="u", uid="a"),
        Profile(protocol="vless", address="b.example.com", port=443, id="u",
                security="tls", sni="b.example.com", uid="b"),
        Profile(protocol="trojan", address="c.example.com", port=443, id="u", uid="c"),
        Profile(protocol="vless", address="d.example.com", port=443, id="u",
                security="reality", sni="d.example.com", uid="d"),
        Profile(protocol="vless", address="e.example.com", port=443, id="u", uid="e"),
    ]
    main, legacy = speedtest._split_by_core(profiles)
    assert [p.uid for p in main] == ["b", "d"]
    assert [p.uid for p in legacy] == ["a", "c", "e"]


def test_split_by_core_keeps_a_profile_the_builder_rejects_on_the_main_side():
    # A profile no outbound builder accepts (a bad MASQUE identity) must not
    # crash the split; it rides the main core like everything else.
    bad = Profile(protocol="masque", address="m.example.com", port=443, uid="bad")
    good = Profile(protocol="vless", address="g.example.com", port=443, id="u", uid="g")
    main, legacy = speedtest._split_by_core([bad, good])
    # The builder rejects the bad profile, so the split cannot tell which
    # core it wants; it keeps the profile on the main side (the builder's
    # own ValueError then surfaces through the batch as it always did).
    assert [p.uid for p in main] == ["bad"]
    assert [p.uid for p in legacy] == ["g"]


def test_speedtest_batch_uses_the_core_the_config_needs(monkeypatch, tmp_path, cores):
    # _run_batch launches the core binary_for picks for the config it built.
    main, legacy = cores
    plain = Profile(protocol="vless", address="pub.example.com", port=443, id="u")
    seen = {}

    class _Popen:
        def __init__(self, args, **kw):
            seen["binary"] = Path(args[0])

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(speedtest.paths, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(speedtest.subprocess, "Popen", _Popen)
    monkeypatch.setattr(speedtest, "_wait_ready", lambda *a, **k: True)
    monkeypatch.setattr(speedtest, "_measure_group", lambda *a, **k: None)
    import threading
    speedtest._run_batch([plain], [11000], url="http://x", timeout=1,
                         iface_alias="lo", on_result=lambda *a: None,
                         cancel=threading.Event())
    assert seen["binary"] == legacy


def test_speedtest_batch_with_tls_profiles_uses_the_main_core(monkeypatch, tmp_path, cores):
    main, legacy = cores
    tls = Profile(protocol="vless", address="pub.example.com", port=443, id="u",
                  security="tls", sni="pub.example.com")
    seen = {}

    class _Popen:
        def __init__(self, args, **kw):
            seen["binary"] = Path(args[0])

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(speedtest.paths, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(speedtest.subprocess, "Popen", _Popen)
    monkeypatch.setattr(speedtest, "_wait_ready", lambda *a, **k: True)
    monkeypatch.setattr(speedtest, "_measure_group", lambda *a, **k: None)
    import threading
    speedtest._run_batch([tls], [11000], url="http://x", timeout=1,
                         iface_alias="lo", on_result=lambda *a: None,
                         cancel=threading.Event())
    assert seen["binary"] == main


# -- real binaries ------------------------------------------------------------
def _skip_if_no_binaries():
    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")
    if not paths.legacy_xray_exe().exists():
        pytest.skip("bundled legacy xray binary not present")


def test_plaintext_vless_and_trojan_validate_with_the_legacy_core(tmp_path, monkeypatch):
    _skip_if_no_binaries()
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    from xrayui.core import render
    from xrayui.core.importer import parse_trojan, parse_vless

    for text in (render.build_text(parse_vless("vless://u@a.example.com:443"
                                               "?type=tcp&security=none#x"),
                                   "lo", include_tun=False),
                 render.build_text(parse_trojan("trojan://pw@a.example.com:443"
                                                "?type=tcp&security=none#x"),
                                   "lo", include_tun=False)):
        # The newer core refuses both; the legacy one accepts them.
        assert xraycore.needs_legacy(json.loads(text)) is True
        assert xraycheck.check_config(text) is None, text[:80]


def test_the_same_vless_with_tls_uses_the_main_core(tmp_path, monkeypatch):
    _skip_if_no_binaries()
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    from xrayui.core import render
    from xrayui.core.importer import parse_vless

    text = render.build_text(parse_vless("vless://u@a.example.com:443"
                                         "?type=tcp&security=tls&sni=a.example.com#x"),
                             "lo", include_tun=False)
    assert xraycore.needs_legacy(json.loads(text)) is False
    assert xraycheck.check_config(text) is None


def test_the_newer_core_refuses_what_the_legacy_core_accepts():
    _skip_if_no_binaries()
    import subprocess
    import tempfile
    cfg = {"log": {"loglevel": "warning"}, "inbounds": [], "outbounds": [_trojan()]}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(cfg, fh)
        name = fh.name
    for exe, expect_ok in ((paths.xray_exe(), False),
                           (paths.legacy_xray_exe(), True)):
        result = subprocess.run([str(exe), "run", "-test", "-c", name],
                                capture_output=True, text=True, timeout=20)
        assert (result.returncode == 0) is expect_ok, exe


ADDRESSES = ["10.0.0.1", "172.16.3.4", "192.168.1.1", "127.0.0.1", "fd00::1",
             "::1", "198.18.0.5", "198.51.100.11", "192.0.0.5", "240.0.0.1",
             "169.254.1.1", "100.64.0.1", "example.com"]


def _run_config(exe, cfg):
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(cfg, fh)
        name = fh.name
    return subprocess.run([str(exe), "run", "-test", "-c", name],
                          capture_output=True, text=True, timeout=20)


def test_the_main_core_accepts_every_config_needs_legacy_spares():
    """For every address where needs_legacy is False, the real main core
    must accept the config -- the choice is only safe if the core it picks
    really runs it. And for the addresses it spares, the legacy core must
    NOT be needed: the main core is the one that runs them."""
    _skip_if_no_binaries()
    for address in ADDRESSES:
        cfg = {"log": {"loglevel": "warning"}, "inbounds": [],
               "outbounds": [_vless(address=address)]}
        needs = xraycore.needs_legacy(cfg)
        if not needs:
            result = _run_config(paths.xray_exe(), cfg)
            assert result.returncode == 0, f"{address}: {result.stderr[-200:]}"
        else:
            # The main core refused it (198.18.0.5 and friends: private in
            # Python, not in Xray) -- the legacy core must accept it.
            result = _run_config(paths.legacy_xray_exe(), cfg)
            assert result.returncode == 0, f"{address}: {result.stderr[-200:]}"


def test_the_legacy_core_accepts_every_address():
    """The other half: the legacy core runs plaintext on every address in
    the list, so a too-narrow private list is always safe."""
    _skip_if_no_binaries()
    for address in ADDRESSES:
        cfg = {"log": {"loglevel": "warning"}, "inbounds": [],
               "outbounds": [_vless(address=address)]}
        result = _run_config(paths.legacy_xray_exe(), cfg)
        assert result.returncode == 0, f"{address}: {result.stderr[-200:]}"
