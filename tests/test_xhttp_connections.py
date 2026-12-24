"""How many connections an xhttp server may keep open: the Profile field, the
rendered `xmux.maxConnections`, the editor row and the subscription refresh.

Measured with the bundled core over TLS + HTTP/2: with nothing set, 24
downloads at once share 3 connections; `xmux.maxConnections = 6` gives 6;
maxConnections and maxConcurrency together make the core refuse the whole
config. Every test here drives the real code -- render/outbounds for the
config, ProfileEditDialog for the form, subscription.refresh for the carry
over.
"""
from __future__ import annotations

import copy
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QSpinBox  # noqa: E402

from xrayui import paths  # noqa: E402
from xrayui.core import coreopts, outbounds, render, settings, subscription, xraycheck  # noqa: E402
from xrayui.core.profiles import Profile, ProfileStore  # noqa: E402
from xrayui.core.share import share_link  # noqa: E402
from xrayui.core.subscription import Subscription, SubscriptionStore, Usage  # noqa: E402
from xrayui.ui.dialogs import ProfileEditDialog  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"


def _skip_if_no_binary():
    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _xhttp(**over) -> Profile:
    base = dict(name="x", protocol="vless", address="a.example.com", port=443,
                id="11111111-1111-1111-1111-111111111111", encryption="none",
                network="xhttp", security="tls", sni="a.example.com", path="/x")
    base.update(over)
    return Profile(**base)


def _extra(outbound: dict) -> dict:
    """The rendered `xhttpSettings.extra` of one rendered outbound."""
    return outbound["streamSettings"]["xhttpSettings"]["extra"]


def _proxy(out: dict) -> dict:
    return next(o for o in out["outbounds"] if o["tag"] == "proxy")


def _render(p: Profile, **kw) -> str:
    return render.build_text(p, "lo", TEMPLATE, include_tun=False, **kw)


def _rendered(p: Profile, **kw) -> dict:
    return json.loads(_render(p, **kw))


# -- the field and its stored form -------------------------------------------
def test_the_default_is_zero_and_round_trips_through_a_profile_file(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    store = ProfileStore()

    assert Profile().xhttp_connections == 0

    p = store.save(_xhttp(xhttp_connections=6))
    assert ProfileStore().get(p.uid).xhttp_connections == 6
    # A field that is not a number keeps the default, like every other one.
    bad = Profile.from_dict({"xhttp_connections": "six"})
    assert bad.xhttp_connections == 0


# -- automatic (0) leaves the config exactly as it was -----------------------
def test_automatic_renders_byte_identical_to_a_profile_that_never_set_it():
    plain = _xhttp(xhttp_extra='{"xmux": {"maxConcurrency": "16-32"}}')
    set_to_zero = replace(plain, xhttp_connections=0)
    assert _render(set_to_zero) == _render(plain)


def test_automatic_renders_byte_identical_without_any_extra():
    plain = _xhttp()
    assert _render(replace(plain, xhttp_connections=0)) == _render(plain)


@pytest.mark.parametrize("bad", [0, -1, 129, 1000, True, False, 6.5, "6", None])
def test_a_value_outside_1_to_128_renders_as_automatic(bad):
    p = _xhttp(xhttp_extra='{"xmux": {"maxConcurrency": "16-32"}}',
               xhttp_connections=bad)
    assert _rendered(p) == _rendered(_xhttp(xhttp_extra='{"xmux": {"maxConcurrency": "16-32"}}'))


@pytest.mark.parametrize("value", [1, 6, 128])
def test_a_value_in_range_is_written_as_a_number(value):
    extra = _extra(_proxy(_rendered(_xhttp(xhttp_connections=value))))
    assert extra["xmux"] == {"maxConnections": value}


# -- the user's own xmux ------------------------------------------------------
@pytest.mark.parametrize("spelled", ["maxConcurrency", "MaxConcurrency", "MAXCONCURRENCY",
                                     "maxconcurrency"])
def test_the_pasted_max_concurrency_goes_in_any_letter_case(spelled):
    p = _xhttp(xhttp_extra=json.dumps({"xmux": {spelled: "16-32"}}),
               xhttp_connections=6)
    assert _extra(_proxy(_rendered(p)))["xmux"] == {"maxConnections": 6}


def test_the_other_xmux_keys_are_kept():
    p = _xhttp(xhttp_extra=json.dumps(
                   {"xmux": {"maxConcurrency": "16-32", "hKeepAlivePeriod": 16,
                             "cMaxReuseTimes": "64-128", "hMaxRequestTimes": "32-64"}}),
               xhttp_connections=6)
    assert _extra(_proxy(_rendered(p)))["xmux"] == {
        "hKeepAlivePeriod": 16, "cMaxReuseTimes": "64-128", "hMaxRequestTimes": "32-64",
        "maxConnections": 6,
    }


def test_an_xmux_that_is_not_an_object_does_not_crash_the_render():
    for xmux in ("16-32", None, 7, ["maxConcurrency"]):
        p = _xhttp(xhttp_extra=json.dumps({"xmux": xmux, "headers": {"X": "1"}}),
                   xhttp_connections=6)
        extra = _extra(_proxy(_rendered(p)))
        assert extra["xmux"] == {"maxConnections": 6}
        assert extra["headers"] == {"X": "1"}


def test_the_stored_extra_text_is_never_touched():
    p = _xhttp(xhttp_extra='{"xmux": {"maxConcurrency": "16-32"}}', xhttp_connections=6)
    before = p.xhttp_extra
    outbounds.build(p, "proxy")
    assert p.xhttp_extra == before
    assert p.xhttp_connections == 6


def test_the_session_keys_still_get_their_twins():
    p = _xhttp(xhttp_extra='{"sessionPlacement": "path", "sessionKey": "abc"}',
               xhttp_connections=6)
    extra = _extra(_proxy(_rendered(p)))
    assert extra["sessionIDPlacement"] == "path"
    assert extra["sessionIDKey"] == "abc"
    assert extra["xmux"] == {"maxConnections": 6}


# -- the separate download path ----------------------------------------------
_DOWNLOAD = {"address": "cdn.example.com", "port": 443, "network": "xhttp",
             "security": "tls", "xhttpSettings": {"path": "/down"}}


def _downloaded(**over) -> Profile:
    extra = {"downloadSettings": {**_DOWNLOAD, **over}}
    return _xhttp(xhttp_extra=json.dumps(extra))


def _bare_download() -> Profile:
    """A download half with no xhttpSettings of its own."""
    bare = {k: v for k, v in _DOWNLOAD.items() if k != "xhttpSettings"}
    return _xhttp(xhttp_extra=json.dumps({"downloadSettings": bare}))


def _download_xhttp(out: dict) -> dict:
    return _extra(_proxy(out))["downloadSettings"]["xhttpSettings"]


def _downloaded_with_pasted_xmux(**xhttp_settings) -> Profile:
    download_xhttp = {**_DOWNLOAD["xhttpSettings"], **xhttp_settings}
    return replace(_downloaded(xhttpSettings=download_xhttp), xhttp_connections=6)


def test_the_download_path_gets_the_same_number():
    out = _rendered(_downloaded_with_pasted_xmux(
        extra={"xmux": {"maxConcurrency": "16-32"}}))
    assert _extra(_proxy(out))["xmux"] == {"maxConnections": 6}
    assert _download_xhttp(out)["extra"]["xmux"] == {"maxConnections": 6}


def test_the_download_number_also_drops_a_pasted_max_concurrency():
    out = _rendered(_downloaded_with_pasted_xmux(
        extra={"xmux": {"MaxConcurrency": "16-32"}}))
    assert _download_xhttp(out)["extra"]["xmux"] == {"maxConnections": 6}


def test_a_download_without_xhttp_settings_is_left_alone():
    # The download half has no xhttpSettings of its own, so there is no second
    # xmux to write into; inventing one would change the render.
    out = _rendered(replace(_bare_download(), xhttp_connections=6))
    assert _extra(_proxy(out))["xmux"] == {"maxConnections": 6}
    assert "xhttpSettings" not in _extra(_proxy(out))["downloadSettings"]


def test_a_download_without_an_xmux_gets_one():
    out = _rendered(_downloaded_with_pasted_xmux(path="/down"))
    assert _download_xhttp(out)["xmux"] == {"maxConnections": 6}


def test_the_download_path_is_still_bound_to_the_interface():
    out = _rendered(_downloaded_with_pasted_xmux(
        extra={"xmux": {"maxConcurrency": "16-32"}}))
    download = _extra(_proxy(out))["downloadSettings"]
    assert download["sockopt"]["interface"] == "lo"


def test_the_number_goes_into_a_download_extra_that_is_already_there():
    # Xray reads only that extra (all but path/host/mode), so a headers block
    # beside it would be dropped; the number has to go inside it.
    out = _rendered(_downloaded_with_pasted_xmux(
        extra={"headers": {"X-Down": "1"}, "xmux": {"maxConcurrency": "16-32"}}))
    download_xhttp = _download_xhttp(out)
    assert download_xhttp["extra"] == {"headers": {"X-Down": "1"},
                                       "xmux": {"maxConnections": 6}}


def test_a_download_without_an_extra_keeps_its_own_settings():
    # An empty extra would hide everything else on that path, so with none at
    # all the number goes on the settings themselves and no extra is invented.
    out = _rendered(_downloaded_with_pasted_xmux(
        headers={"X-Down": "1"}, xmux={"hKeepAlivePeriod": 16}))
    download_xhttp = _download_xhttp(out)
    assert download_xhttp == {"path": "/down", "headers": {"X-Down": "1"},
                              "xmux": {"hKeepAlivePeriod": 16, "maxConnections": 6}}
    assert "extra" not in download_xhttp


@pytest.mark.parametrize("pasted_extra", ["not-an-object", 7, ["a"], True])
def test_a_download_extra_that_is_neither_an_object_nor_missing_is_left_alone(pasted_extra):
    # Not ours to write into, and not ours to replace either.
    out = _rendered(_downloaded_with_pasted_xmux(extra=pasted_extra))
    assert _download_xhttp(out) == {"path": "/down", "extra": pasted_extra}


# -- other networks and other paths -------------------------------------------
@pytest.mark.parametrize("network", ["tcp", "ws", "grpc", "httpupgrade", "h2", ""])
def test_another_network_ignores_the_field(network):
    p = _xhttp(network=network, xhttp_connections=6)
    assert _rendered(p) == _rendered(replace(p, network=network, xhttp_connections=0))


def test_an_http_or_socks_server_forces_tcp_and_ignores_the_field():
    p = Profile(protocol="http", name="h", address="a.example.com", port=8080,
                id="pw", network="xhttp", xhttp_connections=6)
    stream = outbounds.build(p, "proxy")["streamSettings"]
    assert stream["network"] == "tcp"
    assert "xhttpSettings" not in stream


def test_a_chain_hop_renders_the_number_too():
    from xrayui.core import chains as chains_mod

    items = [_xhttp(uid="h0", address="hop0.example.com", sni="hop0.example.com",
                    xhttp_connections=6),
             _xhttp(uid="h1", address="hop1.example.com", sni="hop1.example.com",
                    xhttp_connections=8)]
    plan = chains_mod.resolve(chains_mod.Chain(uid="c", name="c", hops=["h0", "h1"]), items)
    built = chains_mod.build(plan, copy.deepcopy(settings.DEFAULTS["core"]))
    counts = [_extra(o)["xmux"]["maxConnections"] for o in built]
    assert [o["tag"] for o in built] == ["chain-1", "proxy"]
    assert counts == [6, 8]


def test_the_speed_test_config_renders_it_too():
    from xrayui.core import speedtest

    p = _xhttp(xhttp_connections=6)
    cfg = speedtest.build_test_config([p], [11700], "lo")
    outbound = next(o for o in cfg["outbounds"] if o["tag"] == f"out-{p.uid}")
    extra = outbound["streamSettings"]["xhttpSettings"]["extra"]
    assert extra["xmux"] == {"maxConnections": 6}


# -- share links ----------------------------------------------------------------
def test_the_share_link_does_not_carry_it():
    from xrayui.core.importer import parse_vless

    p = _xhttp(xhttp_connections=6)
    link = share_link(p)
    assert "maxConnections" not in link
    assert "connections" not in link
    # Everything the link does carry still round-trips; the number does not,
    # because it is this computer's own choice.
    back = parse_vless(link)
    expected = replace(p, uid=back.uid, sub_uid=back.sub_uid, xhttp_connections=0)
    assert back.to_dict() == expected.to_dict()


def test_a_profile_json_import_keeps_the_number():
    from xrayui.core import importer

    # The JSON tab of the editor and a profile file are Profile dicts, so the
    # field rides along there -- unlike a share link.
    data = _xhttp(xhttp_connections=6).to_dict()
    assert importer.parse_json(json.dumps(data)).xhttp_connections == 6


# -- Mux on xhttp ---------------------------------------------------------------
@pytest.mark.parametrize("protocol", ["vless", "vmess", "trojan", "shadowsocks"])
def test_mux_is_skipped_on_xhttp_for_every_protocol(protocol):
    assert coreopts.mux_eligible(_xhttp(protocol=protocol)) is False


@pytest.mark.parametrize("protocol", ["vless", "vmess", "trojan", "shadowsocks"])
def test_mux_is_still_applied_over_tcp(protocol):
    p = _xhttp(protocol=protocol, network="tcp")
    assert coreopts.mux_eligible(p) is True


def test_mux_is_still_written_over_tcp():
    core = copy.deepcopy(settings.DEFAULTS["core"])
    core["mux"]["enabled"] = True
    out = _rendered(_xhttp(network="tcp"), core_cfg=core)
    proxy = next(o for o in out["outbounds"] if o["tag"] == "proxy")
    assert proxy["mux"]["enabled"] is True


def test_mux_is_not_written_on_xhttp():
    core = copy.deepcopy(settings.DEFAULTS["core"])
    core["mux"]["enabled"] = True
    out = _rendered(_xhttp(), core_cfg=core)
    proxy = next(o for o in out["outbounds"] if o["tag"] == "proxy")
    assert "mux" not in proxy


# -- the editor -------------------------------------------------------------------
def test_the_row_is_shown_only_on_xhttp(qapp):
    on = ProfileEditDialog(_xhttp())
    try:
        assert isinstance(on.f_xhttp_connections, QSpinBox)
        assert (on.f_xhttp_connections.minimum(), on.f_xhttp_connections.maximum()) == (0, 128)
        assert not on.f_xhttp_connections.isHidden()
        assert on.f_xhttp_connections.specialValueText() == "Automatic"
    finally:
        on.close()

    off = ProfileEditDialog(_xhttp(network="ws"))
    try:
        assert off.f_xhttp_connections.isHidden()
        assert off._field_labels[off.f_xhttp_connections].isHidden()
    finally:
        off.close()


def test_the_row_follows_the_network_choice(qapp):
    dlg = ProfileEditDialog(_xhttp(network="ws"))
    try:
        assert dlg.f_xhttp_connections.isHidden()
        dlg.f_network.setCurrentText("xhttp")
        assert not dlg.f_xhttp_connections.isHidden()
        assert not dlg._field_labels[dlg.f_xhttp_connections].isHidden()
    finally:
        dlg.close()


def test_the_editor_round_trips_the_number(qapp):
    dlg = ProfileEditDialog(_xhttp(xhttp_connections=6))
    try:
        assert dlg.f_xhttp_connections.value() == 6
        dlg.f_xhttp_connections.setValue(16)
        dlg._save()
        assert dlg.result_profile().xhttp_connections == 16
    finally:
        dlg.close()


def test_automatic_saves_back_as_zero(qapp):
    dlg = ProfileEditDialog(_xhttp(xhttp_connections=6))
    try:
        dlg.f_xhttp_connections.setValue(0)
        dlg._save()
        assert dlg.result_profile().xhttp_connections == 0
    finally:
        dlg.close()


def test_a_number_on_another_network_is_not_lost_by_a_save(qapp):
    # The row is hidden, so Save must keep the stored value rather than write
    # the spin box's 0 over it.
    p = _xhttp(network="ws", xhttp_connections=6)
    dlg = ProfileEditDialog(p)
    try:
        dlg._save()
        assert dlg.result_profile().xhttp_connections == 6
    finally:
        dlg.close()


# -- a subscription refresh -------------------------------------------------------
def _stores(tmp_path, monkeypatch):
    monkeypatch.setattr(subscription.paths, "base_dir", lambda: tmp_path)
    return ProfileStore(), SubscriptionStore()


def test_a_refresh_keeps_the_number_of_a_server_that_keeps_its_uid(tmp_path, monkeypatch):
    profiles, store = _stores(tmp_path, monkeypatch)
    old = profiles.save(_xhttp(name="Same", xhttp_connections=6))
    sub = Subscription(url="https://sub.example/x", profile_uids=[old.uid])
    refetched = _xhttp(name="Same")  # a fresh parse: no number of its own
    monkeypatch.setattr(subscription, "fetch",
                        lambda url, timeout=20.0, user_agent="": (Usage(), [refetched]))

    result = subscription.refresh(sub, profiles, store)

    assert result.profile_uids == [old.uid]
    kept = profiles.get(old.uid)
    assert kept.xhttp_connections == 6


def test_a_refresh_carries_over_nothing_else(tmp_path, monkeypatch):
    profiles, store = _stores(tmp_path, monkeypatch)
    old = profiles.save(_xhttp(name="Same", xhttp_mode="packet-up", path="/kept",
                               xhttp_connections=6))
    sub = Subscription(url="https://sub.example/x", profile_uids=[old.uid])
    refetched = _xhttp(name="Same", xhttp_mode="", path="")
    monkeypatch.setattr(subscription, "fetch",
                        lambda url, timeout=20.0, user_agent="": (Usage(), [refetched]))

    subscription.refresh(sub, profiles, store)

    kept = profiles.get(old.uid)
    assert kept.xhttp_connections == 6
    assert kept.xhttp_mode == "" and kept.path == ""


def test_a_server_the_refresh_drops_leaves_its_number_behind(tmp_path, monkeypatch):
    profiles, store = _stores(tmp_path, monkeypatch)
    old = profiles.save(_xhttp(name="Old", address="a.example.com", xhttp_connections=6))
    sub = Subscription(url="https://sub.example/x", profile_uids=[old.uid])
    # A different address is a different server: the old uid goes, and the new
    # one starts from automatic with no number of its own.
    refetched = _xhttp(name="New", address="b.example.com")
    monkeypatch.setattr(subscription, "fetch",
                        lambda url, timeout=20.0, user_agent="": (Usage(), [refetched]))

    result = subscription.refresh(sub, profiles, store)

    assert result.profile_uids != [old.uid]
    assert profiles.get(old.uid) is None
    assert profiles.get(result.profile_uids[0]).xhttp_connections == 0


# -- xray -test on the rendered config ---------------------------------------------
def test_xray_test_accepts_the_number(tmp_path, monkeypatch):
    _skip_if_no_binary()
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    p = _xhttp(xhttp_extra='{"xmux": {"maxConcurrency": "16-32"}}', xhttp_connections=6)
    assert '"maxConnections": 6' in _render(p)
    assert xraycheck.check_config(_render(p)) is None


def test_xray_test_accepts_the_number_on_the_download_path_too(tmp_path, monkeypatch):
    _skip_if_no_binary()
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    p = _downloaded_with_pasted_xmux(extra={"xmux": {"maxConcurrency": "16-32"}})
    assert xraycheck.check_config(_render(p)) is None
