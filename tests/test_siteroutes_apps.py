"""Apps on a line: the saved data, the rules and the path where they cannot work."""
from __future__ import annotations

import json

import pytest

from tests.test_siteroutes import DE, MAIN, _core, _prepare, _render
from xrayui import paths
from xrayui.core import connection, siteroutes, xraycheck

TG = {"key": "/Applications/Telegram.app", "name": "Telegram",
      "matchers": ["/Applications/Telegram.app/"]}
BANK = {"key": "C:/Bank/bank.exe", "name": "Bank", "matchers": ["C:/Bank/bank.exe"]}


def test_an_app_moves_between_lines_and_one_item_owns_it():
    items = siteroutes.assign([], app=TG, target="server", profile_uid="de1")
    assert items == [{"profile_uid": "de1", "domains": [], "enabled": True,
                      "target": "server", "apps": [TG]}]
    assert siteroutes.owner(items, app=TG["key"]) == ("server", "de1")
    moved = siteroutes.assign(items, app=TG, target="direct")
    assert siteroutes.owner(moved, app=TG) == ("direct", "")
    assert len(moved) == 1
    assert siteroutes.release(moved, app=TG["key"]) == []
    assert items[0]["apps"] == [TG]  # the input is untouched


def test_an_item_with_apps_survives_losing_its_last_site():
    items = siteroutes.assign([], site="a.com", target="direct")
    items = siteroutes.assign(items, app=TG, target="direct")
    left = siteroutes.release(items, site="a.com")
    assert left[0]["apps"] == [TG] and left[0]["domains"] == []
    assert siteroutes.release(items, app=TG)[0]["domains"] == ["domain:a.com"]


@pytest.mark.parametrize("bad", [
    "text", {"key": 3, "name": "x", "matchers": ["/a/b"]},
    {"key": "k", "name": "x", "matchers": "/a/b"},
    {"key": "k", "name": "x", "matchers": []},
    {"key": "k", "name": "x", "matchers": ["", "Telegram", "./a", "/", "C:/", 4]},
    {"key": "k", "name": "x", "matchers": ["/Applications/sushTun.app/", "/opt/x/xray",
                                           "C:/v/Xray.exe", "/usr/lib/tun2socks"]},
])
def test_nonsense_is_dropped_with_a_warning(bad):
    routes, warnings = _prepare([{"target": "direct", "domains": ["a.com"], "apps": [bad]}])
    assert routes[0].apps == [] and any("app entry" in w for w in warnings)
    with pytest.raises(ValueError):
        siteroutes.assign([], app=bad, target="direct")


def test_a_folder_holding_sushtuns_core_is_dropped():
    folder = f"{paths.xray_exe().parent}/".replace("\\", "/")
    assert siteroutes.clean_app({"key": "k", "name": "x", "matchers": [folder]}) is None


def test_apps_that_are_not_a_list_do_not_raise():
    routes, warnings = _prepare([{"target": "direct", "domains": ["a.com"], "apps": 7}])
    assert routes[0].apps == [] and warnings


def test_the_first_item_keeps_an_app():
    routes, warnings = _prepare([{"target": "direct", "apps": [TG]},
                                 {"profile_uid": "de1", "apps": [TG]}])
    assert [r.apps for r in routes] == [[TG]]
    assert any("Telegram" in w for w in warnings)


def _app_rules(cfg):
    return [r for r in cfg["routing"]["rules"] if "process" in r]


def test_one_rule_per_item_for_every_target_in_order():
    items = [{"profile_uid": "de1", "domains": ["a.com"], "presets": ["telegram"],
              "apps": [TG, BANK]},
             {"target": "direct", "apps": [dict(TG, key="d", matchers=["/d/"])]},
             {"target": "block", "apps": [dict(TG, key="b", matchers=["/b/"])]},
             {"target": "auto", "apps": [dict(TG, key="a", matchers=["/a/"])]}]
    routes, _ = _prepare(items)
    routes[-1].candidates = [DE]
    cfg = {"outbounds": [{"tag": "proxy"}], "routing": {}}
    rules, _ = siteroutes.apply(cfg, routes, _core(), MAIN)
    got = [(r.get("outboundTag") or r.get("balancerTag"), r["process"])
           for r in rules if "process" in r]
    assert got == [("sites-de1", TG["matchers"] + BANK["matchers"]), ("direct", ["/d/"]),
                   ("block", ["/b/"]), (siteroutes.BALANCER_TAG, ["/a/"])]
    kinds = ["process" if "process" in r else "typed" if r.get("domain") == ["domain:a.com"]
             else "group" for r in rules]
    assert kinds == sorted(kinds, key=["typed", "process", "group"].index)


def test_a_deleted_server_blocks_its_apps():
    cfg, _, _ = _render(items=[{"profile_uid": "gone", "apps": [TG]}])
    assert _app_rules(cfg) == [{"type": "field", "source": ["0.0.0.0/0"], "process": TG["matchers"],
                                "outboundTag": "block"}]


def test_without_apps_the_config_is_byte_identical():
    plain = [{"profile_uid": "de1", "domains": ["a.com"], "enabled": True}]
    a = json.dumps(_render(items=plain)[0])
    assert json.dumps(_render(items=[dict(plain[0], apps=[])])[0]) == a
    assert '"process"' not in a


def test_the_bridge_leaves_the_app_rules_out_and_says_so(monkeypatch):
    said, built = [], []
    conn = connection.Connection(on_step=said.append)
    routes, _ = _prepare([{"profile_uid": "de1", "domains": ["a.com"], "apps": [TG]}])
    monkeypatch.setattr(conn, "_start_xray", lambda *a: None)
    monkeypatch.setattr(conn, "_retry_without_extras", lambda *a: None)
    monkeypatch.setattr(connection, "_wait_port", lambda *a, **k: True)
    monkeypatch.setattr(conn.tun2socks, "start", lambda *a: None)
    monkeypatch.setattr(connection.t2s, "bring_up_device", lambda **k: True)
    conn._start_macos_bridge(lambda e, f, p, r: built.append(r), [], [], {}, "",
                             routes=routes)
    assert built[0][0].apps == [] and built[0][0].domains == ["domain:a.com"]
    assert routes[0].apps == [TG] and conn.apps_off
    assert said.count(f"WARNING: {connection.APPS_OFF_WARNING}") == 1


def test_xray_accepts_app_rules(tmp_path, monkeypatch):
    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    cfg, _, _ = _render(items=[{"profile_uid": "de1", "apps": [TG, BANK]}],
                        include_tun=False)
    assert _app_rules(cfg)
    assert xraycheck.check_config(json.dumps(cfg)) is None


def test_every_process_rule_waits_for_an_ipv4_source():
    """Without it the first IPv6 packet hides every app for a minute (Linux)."""
    from xrayui.core import routing

    mine = routing.convert_user_rule({"process": ["/opt/x/"], "outbound": "direct"})
    routes, _ = siteroutes.prepare(
        [{"profile_uid": "", "domains": [], "enabled": True, "target": "block",
          "apps": [{"key": "/opt/x", "name": "X", "matchers": ["/opt/x/"]}]}], lambda _uid: None)
    rules, _ = siteroutes.apply({"outbounds": []}, routes, None, None)
    for rule in [*mine, *rules]:
        assert rule["process"] and rule["source"] == ["0.0.0.0/0"]
