"""Render a runtime Xray config by injecting a Profile into the template.

Only the `proxy` outbound is rewritten; every other part of
config.template.json (inbounds, dns-out/direct/block, routing) is preserved
verbatim, and the __IFACE__ / __INTERFACE__ placeholders are substituted only
in the template/code-owned sockopt.interface bindings, never in profile data.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import unicodedata
from pathlib import Path

from .. import paths
from . import ai_lock, chains, coreopts, fsio, outbounds, xraycore
from . import dns as dns_mod
from . import exits as exits_mod
from . import forwards as forwards_mod
from . import localproxies as localproxies_mod
from . import routing as routing_mod
from . import serverless as serverless_mod
from . import settings as app_settings
from . import siteroutes as siteroutes_mod
from . import strict as strict_mod
from . import warp as warp_mod
from .lanes import xraywg as xraywg_mod
from .metrics import STATS_API_PORT
from .profiles import Profile

logger = logging.getLogger(__name__)


def _apply_iface_alias(cfg: dict, iface_alias: str) -> None:
    # The placeholders live only in sockopt.interface bindings (the
    # template's three, plus the proxy outbound the builders create with the
    # same placeholder). Substituting anywhere else rewrites profile data: a
    # subscription-supplied ws path, SNI or host containing __IFACE__ would
    # silently become the local interface alias.
    def visit(node) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "interface" and isinstance(value, str):
                    if "__INTERFACE__" in value or "__IFACE__" in value:
                        node[key] = value.replace("__INTERFACE__", iface_alias).replace(
                            "__IFACE__", iface_alias)
                else:
                    visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(cfg)


def _apply_dns_routing(cfg: dict, dns_rules: list[dict]) -> None:
    """Insert DNS-related routing rules (domestic DNS / remote-via-tunnel)
    right after the template's own rules and before any user rule. Called
    before _apply_routing appends user rules, so "extend now" already
    means "insert at the right index" -- routing.rules only holds the
    template's own rules at this point. Without this, a user catch-all
    ("port 0-65535 -> proxy") could capture a DNS query these rules exist
    specifically to steer around it.
    """
    cfg.setdefault("routing", {}).setdefault("rules", []).extend(dns_rules)


def _apply_routing(cfg: dict, rules: list[dict], domain_strategy: str | None,
                   before: int | None = None) -> None:
    """The user's own rules. *before* is the index the site routes start at:
    their block rules go ahead of them (a blocked site stays blocked) and the
    rest after them, so a chosen server still beats Iran-direct.

    Otherwise user rules go after the template's own (dns-in / port-53 rules)
    and any DNS routing rules _apply_dns_routing already added, so a custom
    rule can never intercept a DNS query before it reaches dns-out.
    """
    routing = cfg.setdefault("routing", {})
    existing = routing.setdefault("rules", [])
    if before is None:
        existing.extend(rules)
    else:
        # A blocked site stays blocked; everything else of the user's goes
        # after the site routes, so a chosen server still beats Iran-direct.
        blocks = [r for r in rules if r.get("outboundTag") == "block"]
        others = [r for r in rules if r.get("outboundTag") != "block"]
        existing[before:before] = blocks
        existing[before + len(blocks):] = existing[before + len(blocks):] + others
    strategy = domain_strategy if domain_strategy in routing_mod.DOMAIN_STRATEGIES else None
    routing["domainStrategy"] = strategy or "IPIfNonMatch"


def _punycode(rule: str) -> str:
    prefix, sep, name = rule.partition(":")
    if rule.isascii() or prefix not in ("domain", "full"):
        return rule
    labels = unicodedata.normalize("NFKC", name).split(".")
    return prefix + sep + ".".join(
        x if x.isascii() else "xn--" + x.encode("punycode").decode() for x in labels)


def _ascii_domains(cfg: dict) -> None:
    """Browsers ask for an international name as xn--..., and Xray compares
    what was asked with the rule as written."""
    for rule in cfg.get("routing", {}).get("rules", []):
        if "domain" in rule:
            rule["domain"] = [_punycode(d) for d in rule["domain"]]
    for server in cfg.get("dns", {}).get("servers", []):
        if isinstance(server, dict) and "domains" in server:
            server["domains"] = [_punycode(d) for d in server["domains"]]


def _drop_tun_inbound(cfg: dict) -> None:
    # Xray has no native TUN inbound on macOS; there we bridge socks-in to a
    # real TUN device with tun2socks instead, so the tun-in entry is unused.
    cfg["inbounds"] = [i for i in cfg.get("inbounds", []) if i.get("tag") != "tun-in"]


def _apply_log_level(cfg: dict, level: str) -> None:
    if level not in app_settings.LOG_LEVELS:
        return
    cfg.setdefault("log", {})["loglevel"] = level


def _apply_dns_block(cfg: dict, block: dict) -> None:
    """Overlay an already-built dns block. Untouched keys keep the
    template's values."""
    if not block:
        return
    cfg.setdefault("dns", {}).update(block)


def _apply_tun_name(cfg: dict, name: str) -> None:
    # macOS only accepts utunN names; the template's xray0 is for Linux/Windows.
    for inbound in cfg.get("inbounds", []):
        if inbound.get("tag") == "tun-in":
            inbound.setdefault("settings", {})["name"] = name


def _apply_mtu(cfg: dict, mtu: int) -> None:
    # Below 576 breaks IPv4 minimum reassembly; above 9000 exceeds jumbo frames.
    if not isinstance(mtu, int) or isinstance(mtu, bool) or not 576 <= mtu <= 9000:
        return
    for inbound in cfg.get("inbounds", []):
        if inbound.get("tag") == "tun-in":
            inbound.setdefault("settings", {})["mtu"] = mtu


def _apply_stats(cfg: dict, metrics_port: int | None = None) -> None:
    cfg["stats"] = {}
    services = ["StatsService"]
    if cfg.get("routing", {}).get("balancers"):
        services.append("RoutingService")   # `api bo` steers the automatic line
    cfg["api"] = {"tag": "api", "services": services}
    cfg["policy"] = {"system": {
        "statsInboundUplink": True, "statsInboundDownlink": True,
        "statsOutboundUplink": True, "statsOutboundDownlink": True,
    }}
    cfg.setdefault("inbounds", []).append({
        "tag": "api", "listen": "127.0.0.1", "port": STATS_API_PORT,
        "protocol": "dokodemo-door", "settings": {"address": "127.0.0.1"},
    })
    if metrics_port is not None:
        # The same numbers over HTTP instead of a process per read; the app
        # keeps the connection open (core/telemetry.py).
        cfg["metrics"] = {"listen": f"127.0.0.1:{metrics_port}"}
    rules = cfg.setdefault("routing", {}).setdefault("rules", [])
    rules.insert(0, {"type": "field", "inboundTag": ["api"], "outboundTag": "api"})


def build_text(
    profile: Profile | chains.ResolvedChain,
    iface_alias: str,
    template_path: Path | None = None,
    routing_rules: list[dict] | None = None,
    domain_strategy: str | None = None,
    stats: bool = False,
    include_tun: bool = True,
    log_level: str | None = None,
    dns_cfg: dict | None = None,
    tun_mtu: int | None = None,
    server_ip: str | None = None,
    core_cfg: dict | None = None,
    exits: list[exits_mod.Exit] | None = None,
    exits_cfg: dict | None = None,
    forwards: list[forwards_mod.Forward] | None = None,
    tun_name: str | None = None,
    system_dns: list[str] | None = None,
    serverless_cfg: dict | None = None,
    serverless_bootstrap: list[str] | None = None,
    strict_cfg: dict | None = None,
    local_proxies: list[localproxies_mod.LocalProxy] | None = None,
    site_routes: list[siteroutes_mod.SiteRoute] | None = None,
    lanes: list[xraywg_mod.Lane] | None = None,
    metrics_port: int | None = None,
    warp_identity: warp_mod.Identity | None = None,
) -> str:
    tmpl_path = template_path or paths.config_template()
    cfg = json.loads(tmpl_path.read_text(encoding="utf-8"))
    profile_entry = profile
    plan = profile if isinstance(profile, chains.ResolvedChain) else None

    # Strict mode. Serverless-only makes the "proxy" outbound a fragmenting
    # *direct* one, so routing protected domains to "proxy" would still use the
    # real IP -- that combination is reported as incompatible (strict.problem)
    # and must not be silently rendered as if it protected anything.
    # The AI lock routes the same protected names through the tunnel, so it
    # rides the strict rule even when strict itself is off.
    if ai_lock.is_enabled():
        strict_cfg = {**(strict_cfg or {}), "enabled": True, "ai_protect": True}
    strict_on = strict_cfg is not None and not serverless_mod.is_only(profile_entry)
    if (strict_cfg is not None and strict_cfg.get("enabled") is True
            and serverless_mod.is_only(profile_entry)):
        # Strict is on but this mode sends everything direct, so it cannot
        # protect. Log it (never claim protection that is not active) and
        # continue -- the connection itself still works.
        logger.warning("strict: %s", strict_mod.problem(profile_entry))
    if strict_on and strict_mod.no_direct(strict_cfg):
        # No-direct: drop every rule that sends traffic with the real IP, so
        # nothing at all can leak. DNS/own-server pins are not "direct" rules
        # and survive.
        routing_rules = strict_mod.strip_direct(routing_rules)
    if strict_on and strict_mod.build_rule(strict_cfg):
        # The protected-domains rule must beat every user/forwards/exits rule,
        # so it goes ahead of all of them. But it must stay AFTER the
        # template's own dns-in / tun-in:53 rules -- those match on inboundTag
        # and must catch DNS queries first, or a DNS lookup for a protected
        # name would be misrouted to "proxy" instead of "dns-out". At this
        # point the list holds only the template's rules, so appending puts it
        # exactly there. Off by default: build_rule returns None, a no-op.
        cfg.setdefault("routing", {}).setdefault("rules", []).append(
            strict_mod.build_rule(strict_cfg))
    if plan:
        chains.apply(cfg, plan, core_cfg)
        profile = plan.exit
    elif serverless_mod.is_only(profile):
        serverless_mod.apply_only_outbound(cfg)
    else:
        outbounds.apply_profile(cfg, profile)
    if not include_tun:
        _drop_tun_inbound(cfg)
    elif tun_name:
        _apply_tun_name(cfg, tun_name)
    if core_cfg:
        if plan:
            coreopts.apply_sniffing(cfg, core_cfg)
            coreopts.apply_local_proxy(cfg, core_cfg)
        else:
            coreopts.apply_all(cfg, core_cfg, profile)

    dns_block: dict = {}
    if dns_cfg:
        direct_domains = routing_mod.direct_domains(routing_rules or [])
        if strict_on and strict_mod.is_active(strict_cfg):
            # A protected name must not be resolved by the domestic (Iranian)
            # DNS server: that resolver would answer it via the local resolver
            # (a leak and a poisoning risk). Dropping the matcher here makes
            # the name fall through to the tunnel DNS instead. Guarded on
            # is_active so an untouched install (strict off) is unchanged.
            direct_domains = strict_mod.filter_direct_domains(
                direct_domains, strict_mod.protected_domains(strict_cfg))
        dns_block, dns_routing_rules = dns_mod.build_dns_and_rules(
            dns_cfg, direct_domains, plan.entry.address if plan else profile.address,
            server_ip=server_ip, system_dns=system_dns)
        if any(r.get("outboundTag") == dns_mod.INTERNAL_OUTBOUND for r in dns_routing_rules):
            # No interface binding: the OS must route these into the company VPN.
            cfg.setdefault("outbounds", []).append(
                {"tag": dns_mod.INTERNAL_OUTBOUND, "protocol": "freedom"})
        if dns_routing_rules:
            # Before _apply_routing: routing.rules only holds the
            # template's own rules right now, so this is where "after the
            # template's rules, before any user rule" actually happens.
            _apply_dns_routing(cfg, dns_routing_rules)

    if exits:
        # Same slot as the DNS rules: after the template's own rules and
        # before every user rule, so a chosen exit beats Iran-direct.
        cfg.setdefault("routing", {}).setdefault("rules", []).extend(
            exits_mod.apply(cfg, exits, exits_cfg or {}, core_cfg, None if plan else profile))
    # The main server is already in `cfg`, so this is the core the finished
    # config really runs on; the extras are judged against it and never move
    # the connection to the older core for one of them.
    on_legacy = (local_proxies or site_routes) and xraycore.runs_on_legacy(cfg)
    if local_proxies:
        # Before every user rule, like the exits' rules, so a local proxy's
        # server beats Iran-direct.
        rules, warnings = localproxies_mod.apply(
            cfg, local_proxies, core_cfg, None if plan else profile,
            main_tag="proxy", on_legacy=on_legacy)
        cfg.setdefault("routing", {}).setdefault("rules", []).extend(rules)
        for warning in warnings:
            logger.warning("%s", warning)
    if forwards:
        # Same slot: a forward's "through the tunnel / direct" choice must
        # hold whatever the user's routing rules say.
        cfg.setdefault("routing", {}).setdefault("rules", []).extend(
            forwards_mod.apply(cfg, forwards))
    site_start: int | None = None
    if site_routes or lanes:
        # The user's own `block` rules go ahead of both (see _apply_routing).
        site_start = len(cfg.setdefault("routing", {}).setdefault("rules", []))
    if site_routes:
        # After the exits' and the local proxies', before every user rule: a
        # chosen server beats Iran-direct.
        rules, warnings = siteroutes_mod.apply(
            cfg, site_routes, core_cfg, None if plan else profile, on_legacy=on_legacy)
        cfg.setdefault("routing", {}).setdefault("rules", []).extend(rules)
        for warning in warnings:
            logger.warning("%s", warning)
    if lanes:
        # Same slot again, and the last of them: a lane's range must beat the
        # user's direct rules, or "private ranges go direct" would take
        # 192.168.50.0/24 away from the lane that owns it. Both kinds in one
        # call, so their rules are sorted together.
        xraywg_mod.apply_all(cfg, lanes)

    if routing_rules:
        _apply_routing(cfg, routing_rules, domain_strategy, before=site_start)
    if profile.protocol == "http":
        cfg.setdefault("routing", {}).setdefault("rules", []).append(
            {"type": "field", "network": "udp", "outboundTag": "block"}
        )
    if stats:
        _apply_stats(cfg, metrics_port)
    if log_level:
        _apply_log_level(cfg, log_level)
    if dns_block:
        _apply_dns_block(cfg, dns_block)
    if plan and server_ip:
        try:
            ipaddress.ip_address(plan.entry.address)
        except ValueError:
            # Raw DNS overrides return before dns.py's normal hosts pin.
            # The entry must still use the exact IP protected by our host route.
            dns = cfg.setdefault("dns", {})
            hosts = dict(dns.get("hosts") or {})
            hosts[plan.entry.address] = server_ip
            dns["hosts"] = hosts
            # v26.3.27 transport/internet/dialer.go:252-279 consults Xray's
            # hosts map only with a domain strategy. Later hops must keep
            # AsIs so their hostnames are resolved by the preceding server.
            entry = next(o for o in cfg["outbounds"] if o.get("tag") == "chain-1")
            entry["streamSettings"]["sockopt"]["domainStrategy"] = \
                serverless_mod.force_family(server_ip)
    if serverless_mod.is_only(profile_entry):
        serverless_mod.apply_only_network(cfg, serverless_bootstrap)
    elif serverless_mod.enabled(serverless_cfg):
        entry = plan.entry if plan else profile_entry
        if serverless_mod.problem(entry) is None:
            serverless_mod.apply(cfg, entry.address, server_ip)
    if warp_identity:
        # After every rule and outbound is in: it moves all that is left on "proxy".
        why = warp_mod.problem(cfg, serverless_mod.is_only(profile_entry))
        if why:
            raise ValueError(why)
        warp_mod.apply(cfg, warp_identity)
    if tun_mtu:
        _apply_mtu(cfg, tun_mtu)
    _apply_iface_alias(cfg, iface_alias)
    _ascii_domains(cfg)
    return json.dumps(cfg, indent=2, ensure_ascii=False)


def build(
    profile: Profile | chains.ResolvedChain,
    iface_alias: str,
    template_path: Path | None = None,
    routing_rules: list[dict] | None = None,
    domain_strategy: str | None = None,
    stats: bool = False,
    include_tun: bool = True,
    log_level: str | None = None,
    dns_cfg: dict | None = None,
    tun_mtu: int | None = None,
    server_ip: str | None = None,
    core_cfg: dict | None = None,
    exits: list[exits_mod.Exit] | None = None,
    exits_cfg: dict | None = None,
    forwards: list[forwards_mod.Forward] | None = None,
    tun_name: str | None = None,
    system_dns: list[str] | None = None,
    serverless_cfg: dict | None = None,
    serverless_bootstrap: list[str] | None = None,
    strict_cfg: dict | None = None,
    local_proxies: list[localproxies_mod.LocalProxy] | None = None,
    site_routes: list[siteroutes_mod.SiteRoute] | None = None,
    lanes: list[xraywg_mod.Lane] | None = None,
    metrics_port: int | None = None,
    warp_identity: warp_mod.Identity | None = None,
) -> Path:
    out = paths.runtime_config()
    # Forward by keyword: a positional forward silently mis-binds the next time
    # a parameter is added in the middle.
    fsio.write_private(out, build_text(
        profile,
        iface_alias,
        template_path=template_path,
        routing_rules=routing_rules,
        domain_strategy=domain_strategy,
        stats=stats,
        include_tun=include_tun,
        log_level=log_level,
        dns_cfg=dns_cfg,
        tun_mtu=tun_mtu,
        server_ip=server_ip,
        core_cfg=core_cfg,
        exits=exits,
        exits_cfg=exits_cfg,
        forwards=forwards,
        tun_name=tun_name,
        system_dns=system_dns,
        serverless_cfg=serverless_cfg,
        serverless_bootstrap=serverless_bootstrap,
        strict_cfg=strict_cfg,
        local_proxies=local_proxies,
        site_routes=site_routes,
        lanes=lanes,
        metrics_port=metrics_port,
        warp_identity=warp_identity,
    ))
    return out
