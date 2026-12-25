"""Site routes: sites that always leave through one chosen server."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from xrayui import paths
from xrayui.core import connection, render, routing, settings, siteroutes, xraycheck
from xrayui.core.profiles import Profile

TEMPLATE = Path(__file__).resolve().parent.parent / "config.template.json"
GOLDEN = Path(__file__).resolve().parent / "fixtures" / "golden_main.json"

MAIN = Profile(uid="main", name="Main", protocol="vless", address="m.example", port=443,
               id="11111111-1111-1111-1111-111111111111", network="tcp", security="tls",
               sni="m.example")
DE = Profile(uid="de1", name="Germany", protocol="vless", address="de.example", port=443,
             id="22222222-2222-2222-2222-222222222222", network="tcp", security="reality",
             sni="www.example.com", pbk="Z84J2IelR9ch3k8VtlVhhs5ycBUlXA7wHBWcBrjqnAw",
             sid="ab")
# A plaintext server on a public address: the newer core refuses it.
PLAIN = Profile(uid="pl1", name="Plaintext", protocol="vless", address="pl.example",
                port=443, id="33333333-3333-3333-3333-333333333333", network="tcp",
                security="none")
PROFILES = {p.uid: p for p in (MAIN, DE, PLAIN)}


def _core() -> dict:
    return copy.deepcopy(settings.DEFAULTS["core"])


def _prepare(items):
    return siteroutes.prepare(items, PROFILES.get)


def _render(profile=MAIN, items=(), core=None, **kw):
    """(the rendered config, every warning the user would see, in order).

    prepare()'s per-item warnings and render's logger, joined the way the app
    joins them: a dropped extra is reported by whichever of the two owns it,
    and the user hears it once either way.
    """
    routes, prepared = _prepare(items)
    r = settings.DEFAULTS["routing"]
    logged: list[str] = list(prepared)
    real = render.logger.warning
    render.logger.warning = lambda fmt, *a, **k: logged.append(fmt % a if a else fmt)
    try:
        text = render.build_text(
            profile=profile, iface_alias="eth0", template_path=TEMPLATE,
            routing_rules=routing.build_rules(r),
            domain_strategy=routing.domain_strategy_for(r),
            stats=True, dns_cfg=settings.DEFAULTS["dns"], server_ip="203.0.113.7",
            core_cfg=core or _core(), site_routes=routes, **kw)
    finally:
        render.logger.warning = real
    return json.loads(text), prepared, logged


# -- off means untouched ---------------------------------------------------------
def test_off_by_default():
    assert settings.DEFAULTS["site_routes"] == []
    assert _prepare([]) == ([], [])


def test_off_renders_main_branch_golden_configs_byte_for_byte():
    from tests.test_golden_main import _profiles, _variants
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["configs"]
    for pname, profile in _profiles().items():
        for vname, v in _variants().items():
            text = render.build_text(
                profile=profile, iface_alias="eth0", template_path=TEMPLATE,
                routing_rules=routing.build_rules(v["routing"]),
                domain_strategy=routing.domain_strategy_for(v["routing"]),
                stats=v["stats"], include_tun=v["include_tun"], log_level="warning",
                dns_cfg=v["dns"], tun_mtu=1420, server_ip="203.0.113.7",
                core_cfg=v["core"], site_routes=[])
            assert text == golden[f"{pname}/{vname}"], f"{pname}/{vname}"


# -- normalising a pasted list ------------------------------------------------------
@pytest.mark.parametrize("entry,expected", [
    ("example.com", "domain:example.com"),
    ("  Example.COM ", "domain:example.com"),
    ("*.example.com", "domain:example.com"),
    ("domain:example.com", "domain:example.com"),
    ("full:exact.example.com", "full:exact.example.com"),
    ("geosite:category-ir", "geosite:category-ir"),
    ("regexp:^www\\.", "regexp:^www\\."),
    ("https://example.com/page?a=1", "domain:example.com"),
    ("http://user:pass@example.com:8443/x", "domain:example.com"),
    ("https://192.0.2.4/x", "domain:192.0.2.4"),
    # A pasted link keeps only its host, so the two spellings of one site are
    # the same site and collapse into one.
    ("https://news.example.com/a", "domain:news.example.com"),
    ("# a comment", None),
    ("", None),
    ("   ", None),
    ("https://", None),
    (3, None),
    (None, None),
])
def test_every_line_shape_normalises_the_same_way(entry, expected):
    assert siteroutes.normalise_domains([entry]) == ([expected] if expected else [])


def test_the_routing_page_normalises_the_same_way():
    # The same helper the routing page's own entries go through, so the two
    # dialogs cannot disagree about what "example.com" means.
    from xrayui.core import routing as routing_mod
    for entry in ("example.com", "*.example.com", "domain:example.com",
                  "geosite:category-ir", "full:exact.example.com"):
        assert siteroutes.normalise_domains([entry]) == \
            [routing_mod._sanitize_simple_domain(entry)]
    # A URL is not something the routing page accepts, so it keeps only its host.
    assert siteroutes.normalise_domains(["https://example.com/x"]) == ["domain:example.com"]


def test_duplicates_inside_one_item_collapse():
    assert siteroutes.normalise_domains(
        ["example.com", "https://example.com/x", "*.example.com"]) == ["domain:example.com"]


# -- prepare -------------------------------------------------------------------------
def test_one_route_per_server():
    routes, warnings = _prepare([{"profile_uid": "de1", "domains": ["a.example"]}])
    assert warnings == []
    assert [(r.profile.uid, r.domains) for r in routes] == [("de1", ["domain:a.example"])]


@pytest.mark.parametrize("item,reason", [
    ("not a dict", "not a site route"),
    ({"profile_uid": "de1", "domains": []}, "at least one site"),
    ({"profile_uid": "de1", "domains": ["", None]}, "at least one site"),
])
def test_a_bad_item_drops_itself_only(item, reason):
    routes, warnings = _prepare([item, {"profile_uid": "de1", "domains": ["b.example"]}])
    assert [r.profile.uid for r in routes] == ["de1"]
    assert len(warnings) == 1 and reason in warnings[0]


def test_a_switched_off_item_is_skipped_silently():
    routes, warnings = _prepare([{"profile_uid": "de1", "domains": ["a.example"],
                                  "enabled": False}])
    assert routes == [] and warnings == []


def test_a_site_belongs_to_one_server_and_says_who_has_it():
    routes, warnings = _prepare([
        {"profile_uid": "main", "domains": ["b.example"]},
        {"profile_uid": "de1", "domains": ["a.example", "b.example"]},
    ])
    assert [(r.profile.uid, r.domains) for r in routes] == \
        [("main", ["domain:b.example"]), ("de1", ["domain:a.example"])]
    assert len(warnings) == 1
    assert "b.example" in warnings[0] and "Main" in warnings[0]


def test_one_taken_site_drops_only_that_site():
    """Nine sites of one server stay, and only the tenth that another
    server already has is dropped."""
    # The item that already owns the shared site comes first, so the second
    # one is the one that loses it.
    sites = ["shared.example"] + [f"s{i}.example" for i in range(9)]
    routes, warnings = _prepare([
        {"profile_uid": "main", "domains": ["shared.example"]},
        {"profile_uid": "de1", "domains": sites},
    ])
    assert [(r.profile.uid, r.domains) for r in routes] == [
        ("main", ["domain:shared.example"]),
        ("de1", [f"domain:s{i}.example" for i in range(9)]),
    ]
    assert len(warnings) == 1
    assert "shared.example" in warnings[0] and "Main" in warnings[0]


def test_an_item_whose_every_site_is_taken_drops_itself():
    routes, warnings = _prepare([
        {"profile_uid": "main", "domains": ["a.example"]},
        {"profile_uid": "de1", "domains": ["a.example"]},
    ])
    assert [(r.profile.uid, r.domains) for r in routes] == [
        ("main", ["domain:a.example"])]
    assert len(warnings) == 1 and "a.example" in warnings[0]


def test_the_dialog_is_told_who_owns_each_site():
    routes, _warnings = _prepare([
        {"profile_uid": "de1", "domains": ["a.example"]},
        {"profile_uid": "main", "domains": ["b.example"]},
    ])
    owners = {d: route.profile for route in routes for d in route.domains}
    assert owners == {"domain:a.example": DE, "domain:b.example": MAIN}


# -- apply / render --------------------------------------------------------------------
def test_the_rule_goes_after_the_exits_and_before_the_user_rules():
    out, _prepared, logged = _render(items=[{"profile_uid": "de1",
                                             "domains": ["a.example"]}])
    assert logged == []
    rules = out["routing"]["rules"]
    mine = [i for i, r in enumerate(rules) if r.get("outboundTag") == "sites-de1"]
    # The user's own rules are the ads block and the direct rules; the site
    # rule sits between the user's block rules and their direct ones.
    first_user = next(i for i, r in enumerate(rules)
                      if r.get("outboundTag") in ("block", "direct")
                      and r.get("domain"))
    last_direct = max(i for i, r in enumerate(rules)
                      if r.get("outboundTag") == "direct")
    assert mine and max(mine) < last_direct
    assert rules[mine[0]] == {"type": "field", "domain": ["domain:a.example"],
                              "outboundTag": "sites-de1"}
    assert first_user < max(mine)  # a user block rule is ahead of it


def test_the_chosen_server_beats_a_direct_rule_for_the_same_site():
    routing_cfg = copy.deepcopy(settings.DEFAULTS["routing"])
    routing_cfg["direct_iran"] = True
    routing_cfg["bypass_domains"] = ["a.example"]  # would go direct
    routes, _warnings = _prepare([{"profile_uid": "de1", "domains": ["a.example"]}])
    text = render.build_text(
        profile=MAIN, iface_alias="eth0", template_path=TEMPLATE,
        routing_rules=routing.build_rules(routing_cfg),
        domain_strategy="IPIfNonMatch", dns_cfg=settings.DEFAULTS["dns"],
        server_ip="203.0.113.7", core_cfg=_core(), site_routes=routes)
    out = json.loads(text)
    rules = out["routing"]["rules"]
    site = next(i for i, r in enumerate(rules) if r.get("outboundTag") == "sites-de1")
    direct = next(i for i, r in enumerate(rules) if r.get("outboundTag") == "direct")
    assert site < direct  # the chosen server wins over Iran-direct


def _rule_order(routing_cfg, routes):
    text = render.build_text(
        profile=MAIN, iface_alias="eth0", template_path=TEMPLATE,
        routing_rules=routing.build_rules(routing_cfg),
        domain_strategy="IPIfNonMatch", dns_cfg=settings.DEFAULTS["dns"],
        server_ip="203.0.113.7", core_cfg=_core(), site_routes=routes)
    return json.loads(text)["routing"]["rules"]


def test_the_users_block_rules_come_before_the_site_routes():
    """The comments claimed a `block` rule still wins, but the site
    routes are placed before the user rules -- so it did not. Now the user's
    own block rules go first and the rest of them after."""
    routing_cfg = copy.deepcopy(settings.DEFAULTS["routing"])
    routing_cfg["block_ads"] = True
    routing_cfg["bypass_domains"] = ["blocked.example", "direct.example"]
    routes, _warnings = _prepare([{"profile_uid": "de1",
                                   "domains": ["a.example"]}])
    rules = _rule_order(routing_cfg, routes)
    site = next(i for i, r in enumerate(rules) if r.get("outboundTag") == "sites-de1")
    blocks = [i for i, r in enumerate(rules)
              if r.get("outboundTag") == "block" and i < site]
    directs = [i for i, r in enumerate(rules) if r.get("outboundTag") == "direct"]
    assert blocks, "the user's block rules must be ahead of the site routes"
    assert directs and min(directs) > site


def test_a_custom_block_rule_still_beats_a_site_route():
    """A rule set of the user's own: its block rules come first too."""
    routing_cfg = copy.deepcopy(settings.DEFAULTS["routing"])
    routing_cfg.update(mode="s1", sets=[{"id": "s1", "name": "S1", "rules": [
        {"outbound": "block", "domain": ["blocked.example"]},
        {"outbound": "direct", "domain": ["direct.example"]}]}])
    routes, _warnings = _prepare([{"profile_uid": "de1",
                                   "domains": ["a.example"]}])
    rules = _rule_order(routing_cfg, routes)
    site = next(i for i, r in enumerate(rules) if r.get("outboundTag") == "sites-de1")
    block = next(i for i, r in enumerate(rules)
                 if r.get("outboundTag") == "block"
                 and any("blocked.example" in d for d in r.get("domain") or []))
    direct = next(i for i, r in enumerate(rules)
                  if r.get("outboundTag") == "direct"
                  and any("direct.example" in d for d in r.get("domain") or []))
    assert block < site < direct


def test_the_live_server_is_reused_and_an_extra_gets_its_own():
    out, _prepared, logged = _render(
        profile=DE,
        items=[{"profile_uid": "de1", "domains": ["a.example"]},
               {"profile_uid": "main", "domains": ["b.example"]}])
    assert logged == []
    tags = [o["tag"] for o in out["outbounds"]]
    assert "sites-de1" not in tags  # the live server already has "proxy"
    assert "sites-main" in tags
    def rule_for(tag):
        return next(r for r in out["routing"]["rules"]
                    if r.get("outboundTag") == tag and r.get("domain"))

    assert rule_for("proxy")["domain"] == ["domain:a.example"]
    assert rule_for("sites-main")["domain"] == ["domain:b.example"]


def test_the_extra_gets_its_own_outbound_bound_to_the_interface():
    out, _prepared, _logged = _render(
        items=[{"profile_uid": "de1", "domains": ["a.example"]}])
    ob = next(o for o in out["outbounds"] if o["tag"] == "sites-de1")
    assert ob["streamSettings"]["sockopt"]["interface"] == "eth0"


# -- the two cores ------------------------------------------------------------------------
def test_a_server_the_core_cannot_carry_sends_its_sites_nowhere():
    out, _prepared, warnings = _render(
        items=[{"profile_uid": "pl1", "domains": ["a.example", "b.example"]}])
    assert [o["tag"] for o in out["outbounds"]].count("sites-pl1") == 0
    rule = next(r for r in out["routing"]["rules"]
                if r.get("outboundTag") == "block" and "domain:a.example" in r.get("domain", []))
    assert rule["domain"] == ["domain:a.example", "domain:b.example"]
    assert len(warnings) == 1
    # The user chose that exit on purpose: the sites go nowhere until it can,
    # and the warning says which server and why.
    assert "Plaintext has no encryption" in warnings[0]
    assert "nowhere" in warnings[0]


def test_a_deleted_server_blocks_its_sites_too():
    """Skipping the item would send its sites out through the main server."""
    out, _prepared, warnings = _render(
        items=[{"profile_uid": "gone", "domains": ["a.example"]}])
    assert [o["tag"] for o in out["outbounds"]].count("sites-gone") == 0
    rule = next(r for r in out["routing"]["rules"]
                if r.get("outboundTag") == "block" and "domain:a.example" in r.get("domain", []))
    assert rule["domain"] == ["domain:a.example"]
    assert len(warnings) == 1
    assert "no longer exists" in warnings[0]
    assert "nowhere" in warnings[0]


def test_a_site_route_s_blocked_flag_marks_a_dropped_server():
    """`blocked` says the site goes nowhere because its server was dropped,
    and the rule is rendered with `block`.

    The warning is `prepare`'s to give, once. `apply` renders the rule
    and stays quiet, so a dropped server is not reported twice.
    """
    route = siteroutes.SiteRoute(None, ["domain:a.example"], blocked=True)
    cfg = {"outbounds": [], "routing": {"rules": []}}
    rules, warnings = siteroutes.apply(cfg, [route], _core(), MAIN, on_legacy=False)
    assert rules == [{"type": "field", "domain": ["domain:a.example"],
                      "outboundTag": "block"}]
    assert cfg["outbounds"] == []  # nothing to build for a blocked route
    assert warnings == []


def test_prepare_says_once_that_a_deleted_server_s_sites_go_nowhere():
    routes, warnings = _prepare([{"profile_uid": "gone",
                                  "domains": ["a.example"]}])
    assert [(r.profile, r.domains, r.blocked) for r in routes] == \
        [(None, ["domain:a.example"], True)]
    assert len(warnings) == 1 and "no longer exists" in warnings[0]


def test_a_plaintext_main_server_keeps_a_route_that_works_there():
    out, _prepared, logged = _render(profile=PLAIN,
                                     items=[{"profile_uid": "de1",
                                             "domains": ["a.example"]}])
    assert logged == []
    assert "sites-de1" in [o["tag"] for o in out["outbounds"]]


# -- the real cores ------------------------------------------------------------------------
def test_xray_test_accepts_the_site_routes_config(tmp_path, monkeypatch):
    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    out, _prepared, _logged = _render(
        items=[{"profile_uid": "de1", "domains": ["a.example"]},
               {"profile_uid": "main", "domains": ["b.example"]}], include_tun=False)
    assert xraycheck.check_config(json.dumps(out)) is None


def test_connection_logs_the_warnings_and_keeps_going(monkeypatch):
    monkeypatch.setattr(connection.ProfileStore, "get",
                        lambda self, uid: PROFILES.get(uid))
    steps: list[str] = []
    conn = connection.Connection(on_step=steps.append)
    assert conn._site_routes({"site_routes": [{"profile_uid": "de1"}]}) == []
    assert steps and steps[0].startswith("WARNING: Site route skipped")


# -- the ready-made groups and the direct/block targets --------------------------------

def _rules(out):
    return out["routing"]["rules"]


def test_moving_the_last_site_away_keeps_the_item_s_groups():
    """An item with one hand-typed site and one group. Moving the
    site away leaves the group where it was: only an item with neither
    domains nor groups is dropped."""
    items = [{"profile_uid": "de1", "domains": ["a.example"],
              "presets": ["telegram"], "enabled": True}]
    out = siteroutes.assign(items, site="a.example", target="server",
                            profile_uid="main")
    kept = [i for i in out if i.get("profile_uid") == "de1"]
    assert kept == [{"profile_uid": "de1", "domains": [],
                     "presets": ["telegram"], "enabled": True}]
    # The rendered rules still carry the group, through Germany.
    routes, _w = _prepare(out)
    rules, _w2 = siteroutes.apply({"outbounds": [], "routing": {"rules": []}},
                                  routes, _core(), MAIN)
    assert any("domain:telegram.org" in (r.get("domain") or [])
               for r in rules)
    assert any(r.get("outboundTag") == "sites-de1" for r in rules)


def test_release_of_the_last_site_keeps_the_item_s_groups():
    items = [{"profile_uid": "de1", "domains": ["a.example"],
              "presets": ["telegram"], "enabled": True}]
    out = siteroutes.release(items, site="a.example")
    assert out == [{"profile_uid": "de1", "domains": [],
                    "presets": ["telegram"], "enabled": True}]
    # And with neither left, the item goes.
    out = siteroutes.release(out, preset="telegram")
    assert out == []


def test_a_direct_target_renders_direct_and_a_block_target_renders_block():
    """Both need no server, and neither may turn into "block"."""
    out, _prepared, logged = _render(items=[
        {"domains": ["a.example"], "target": "direct", "enabled": True},
        {"presets": ["ai"], "target": "block", "enabled": True},
    ])
    assert logged == []
    tags = [o["tag"] for o in out["outbounds"]]
    assert not any(t.startswith("sites-") for t in tags)
    rules = _rules(out)
    direct = next(r for r in rules if "domain:a.example" in (r.get("domain") or []))
    assert direct["outboundTag"] == "direct"
    # A whole group as one rule of its own: its first domain is the marker.
    ai = next(r for r in rules if "domain:chatgpt.com" in (r.get("domain") or []))
    assert ai["outboundTag"] == "block"


def test_typed_sites_render_before_every_group_and_github_last():
    """Over all items together -- every hand-typed rule first, then
    every group rule, the github group after all the others. One route must
    never mix typed sites and groups in one rule."""
    out, _prepared, logged = _render(items=[
        {"profile_uid": "de1", "presets": ["telegram"], "enabled": True},
        {"profile_uid": "main", "domains": ["typed.example"], "enabled": True},
        {"profile_uid": "de1", "presets": ["ai", "github"], "enabled": True},
    ])
    assert logged == []
    rules = _rules(out)
    # The one hand-typed rule is the first site rule of the whole set.
    typed = next(i for i, r in enumerate(rules)
                 if r.get("domain") == ["domain:typed.example"])
    group_sites = [i for i, r in enumerate(rules)
                   if r.get("domain") and "domain:telegram.org" in r["domain"]]
    ai_sites = [i for i, r in enumerate(rules)
                if r.get("domain") and "domain:chatgpt.com" in r["domain"]]
    github_sites = [i for i, r in enumerate(rules)
                    if r.get("domain") and "domain:github.com" in r["domain"]]
    assert group_sites and ai_sites and github_sites
    assert typed < min(group_sites)
    # github's own hosts come after every other group's, AI included.
    assert max(ai_sites) < min(github_sites)
    # No rule of the whole set holds a typed site and a group host at once.
    for rule in rules:
        domains = rule.get("domain") or []
        assert not ("domain:typed.example" in domains
                    and any(m in domains for m in
                            ("domain:telegram.org", "domain:chatgpt.com",
                             "domain:github.com"))), rule


def test_one_item_with_both_sites_and_groups_renders_two_rules():
    """One item with a
    hand-typed site AND a group. Two rules, the typed one first."""
    routes, _w = _prepare([
        {"profile_uid": "de1", "domains": ["typed.example"],
         "presets": ["ai"], "enabled": True},
    ])
    rules, _w2 = siteroutes.apply({"outbounds": [], "routing": {"rules": []}},
                                  routes, _core(), MAIN)
    assert rules[0]["domain"] == ["domain:typed.example"]
    assert "domain:chatgpt.com" in rules[1]["domain"]
    assert rules[0]["outboundTag"] == rules[1]["outboundTag"] == "sites-de1"


def test_github_goes_last_even_when_its_item_comes_first():
    """Item 1 holds github and item 2 holds ai. On the
    rendered rules the github rule still comes after the ai one, because the
    AI group holds some GitHub Copilot hosts."""
    out, _prepared, logged = _render(items=[
        {"profile_uid": "de1", "presets": ["github"], "enabled": True},
        {"profile_uid": "main", "presets": ["ai"], "enabled": True},
    ])
    assert logged == []
    rules = _rules(out)
    github = next(i for i, r in enumerate(rules)
                  if r.get("domain") and "domain:github.com" in r["domain"])
    ai = next(i for i, r in enumerate(rules)
              if r.get("domain") and "domain:chatgpt.com" in r["domain"])
    assert github > ai, (github, ai)
    # One outbound per server: Germany gets its own, the live main server
    # reuses "proxy".
    tags = [o["tag"] for o in out["outbounds"]]
    assert "sites-de1" in tags
    assert "sites-main" not in tags


def test_a_group_in_two_items_warns_once_and_keeps_it_whole_the_first_time():
    """The first enabled item keeps the group's domains and ips; the
    second loses it with one warning naming the group."""
    _out, _prepared, warnings = _render(items=[
        {"profile_uid": "de1", "presets": ["telegram"], "enabled": True},
        {"profile_uid": "main", "presets": ["telegram"],
         "domains": ["keep.example"], "enabled": True},
    ])
    assert warnings == ["Site route: the group 'telegram' already goes "
                        "through Germany."]


def test_the_second_item_of_a_duplicated_group_keeps_its_own_sites():
    out, _prepared, _logged = _render(items=[
        {"profile_uid": "de1", "presets": ["telegram"], "enabled": True},
        {"profile_uid": "main", "presets": ["telegram"],
         "domains": ["keep.example"], "enabled": True},
    ])
    rules = _rules(out)
    assert any("domain:keep.example" in (r.get("domain") or [])
               for r in rules)
    assert not any(r.get("domain") and "domain:telegram.org" in r["domain"]
                   for r in rules
                   if r.get("outboundTag") == "proxy")
    # Telegram's ips went with the group, once, through Germany.
    ip_rules = [r for r in rules if r.get("ip") and "91.108.56.0/22" in r["ip"]]
    assert len(ip_rules) == 1
    assert ip_rules[0]["outboundTag"] == "sites-de1"


def test_hosts_two_groups_share_stay_in_both_without_a_warning():
    """The AI and the GitHub groups share a few Copilot hosts. That
    is normal: no warning, and nothing is removed from either group."""
    _out, _prepared, warnings = _render(items=[
        {"profile_uid": "de1", "presets": ["ai", "github"], "enabled": True},
    ])
    assert warnings == []
    routes, _w = _prepare([{"profile_uid": "de1",
                            "presets": ["ai", "github"], "enabled": True}])
    groups = {key: set(domains) for key, domains, _ips in routes[0].groups}
    shared = groups["ai"] & groups["github"]
    assert shared, "the two groups must share their Copilot hosts"
    assert shared <= set(routes[0].groups[0][1])


def test_the_direct_and_block_warnings_name_the_lines_not_an_empty_server():
    """No "already goes through ." with an empty name."""
    _out, warnings = _prepare([
        {"domains": ["a.example"], "target": "direct", "enabled": True},
        {"domains": ["a.example"], "target": "block", "enabled": True},
    ])
    assert warnings == ["Site route: 'domain:a.example' goes direct already."]


# -- the real xray, with all five groups on three different targets -----------------------
def test_xray_test_accepts_every_group_on_its_own_target(tmp_path, monkeypatch):
    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    out, _prepared, logged = _render(items=[
        {"profile_uid": "de1", "presets": ["ai", "youtube"], "enabled": True},
        {"profile_uid": "main", "presets": ["instagram", "github"],
         "domains": ["typed.example"], "enabled": True},
        {"presets": ["telegram"], "target": "block", "enabled": True},
        {"domains": ["a.example"], "target": "direct", "enabled": True},
    ], include_tun=False)
    assert logged == []
    assert xraycheck.check_config(json.dumps(out)) is None


# -- the automatic target -------------------------------------------------------------
def _auto_render(candidates, items=None, **kw):
    """Render the saved items with *candidates* on every automatic route."""
    real = siteroutes.prepare

    def filled(saved, get_profile):
        routes, warnings = real(saved, get_profile)
        for route in routes:
            if route.target == "auto":
                route.candidates = list(candidates)
        return routes, warnings

    siteroutes.prepare = filled
    try:
        return _render(items=items or AUTO_ITEMS, **kw)
    finally:
        siteroutes.prepare = real


def _server(uid, host):
    return Profile(**{**DE.__dict__, "uid": uid, "name": uid, "address": host})


AUTO_ITEMS = [{"target": "auto", "domains": ["youtube.com"], "presets": ["ai"]},
              {"profile_uid": "de1", "domains": ["example.org"]}]


def test_assign_release_and_owner_take_the_automatic_target():
    items = siteroutes.assign([], site="youtube.com", target="auto")
    items = siteroutes.assign(items, preset="ai", target="auto", profile_uid="ignored")
    assert len(items) == 1
    assert siteroutes.owner(items, site="youtube.com")[0] == "auto"
    assert siteroutes.release(siteroutes.release(items, site="youtube.com"),
                              preset="ai") == []
    routes, warnings = _prepare(items + [{"profile_uid": "de1",
                                          "domains": ["youtube.com"]}])
    assert routes[0].target == "auto" and routes[0].profile is None
    assert warnings == ["Site route: 'domain:youtube.com' already goes through "
                        "the automatic line."]


def test_automatic_sites_share_one_balancer_over_their_candidates():
    other = _server("nl1", "nl.example")
    cfg, _, logged = _auto_render([MAIN, DE, other])
    assert not logged
    tags = ["proxy", "sites-de1", "sites-nl1"]
    assert cfg["routing"]["balancers"] == [{
        "tag": "auto", "selector": tags, "strategy": {"type": "leastPing"},
        "fallbackTag": "proxy"}]
    assert cfg["observatory"] == {
        "subjectSelector": tags, "probeURL": siteroutes.PROBE_URL,
        "probeInterval": "60s", "enableConcurrency": True}
    assert cfg["api"]["services"] == ["StatsService", "RoutingService"]
    assert [o["tag"] for o in cfg["outbounds"]].count("sites-de1") == 1
    balanced = [r for r in cfg["routing"]["rules"] if r.get("balancerTag") == "auto"]
    assert len(balanced) >= 2 and not any("outboundTag" in r for r in balanced)


def test_no_automatic_item_leaves_the_config_without_any_balancer():
    cfg, _, _ = _render(items=AUTO_ITEMS[1:])
    assert "observatory" not in cfg and "balancers" not in cfg["routing"]
    assert cfg["api"]["services"] == ["StatsService"]


def test_no_candidate_keeps_the_sites_on_the_main_server():
    for candidates in ([], [PLAIN]):
        cfg, _, logged = _auto_render(candidates)
        assert "observatory" not in cfg and cfg["api"]["services"] == ["StatsService"]
        rule = next(r for r in cfg["routing"]["rules"]
                    if "domain:youtube.com" in r.get("domain", []))
        assert rule["outboundTag"] == "proxy" and "balancerTag" not in rule
        assert any("no server is ready" in line for line in logged)


def test_a_tag_that_starts_another_tag_never_pulls_in_a_stranger():
    short, long = _server("ab", "ab.example"), _server("abc", "abc.example")
    items = [AUTO_ITEMS[0], {"profile_uid": "abc", "domains": ["example.org"]}]
    PROFILES["abc"] = long
    try:
        cfg, _, _ = _auto_render([short, DE], items)
    finally:
        del PROFILES["abc"]
    tags = cfg["observatory"]["subjectSelector"]
    assert tags == cfg["routing"]["balancers"][0]["selector"] == ["sites-de1"]
    every = [o["tag"] for o in cfg["outbounds"]]
    assert [t for t in every if any(t.startswith(s) for s in tags)] == tags


def test_automatic_candidates_reach_the_firewall_list():
    routes, _ = _prepare(AUTO_ITEMS)
    routes[0].candidates = [MAIN, DE]
    assert connection._extra_profiles([], routes) == [MAIN, DE]


def test_the_connection_fills_the_automatic_candidates(monkeypatch):
    monkeypatch.setattr(connection.ProfileStore, "list", lambda _s: [DE, PLAIN])
    monkeypatch.setattr(connection.ProfileStore, "get", lambda _s, uid: PROFILES.get(uid))
    monkeypatch.setattr(connection.ResultStore, "load",
                        lambda _s: {"de1": {"delay_ms": 90}, "pl1": {"delay_ms": 10}})
    conn = connection.Connection()
    routes = conn._site_routes({"site_routes": AUTO_ITEMS, "core": _core()})
    assert routes[0].candidates == [DE] and routes[1].candidates == []


def test_xray_accepts_the_automatic_config(tmp_path, monkeypatch):
    if not paths.xray_exe().exists():
        pytest.skip("bundled xray binary not present")
    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    cfg, _, _ = _auto_render([MAIN, DE], include_tun=False)
    assert cfg["observatory"]
    assert xraycheck.check_config(json.dumps(cfg)) is None
