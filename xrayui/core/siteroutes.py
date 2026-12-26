"""Site routes: sites and apps that always leave through one chosen server.

Off by default (an empty list). Each item is a list of sites and the server
they belong to; its routing rules go after the exits' and the local proxies',
and ahead of the user's own direct rules, so a chosen server beats "direct
your own country". The user's `block` rules go ahead of these, so a blocked
site stays blocked. Everything else is untouched.

A site belongs to one server only: the first item that claims it keeps it and
the later ones lose that site alone, each with a warning saying whose it
already was. A server the running core cannot carry sends its sites to `block`
rather than silently sending them somewhere else: the user chose that exit on
purpose.

Optional keys, all ignored by an item that has none:

- `presets`: ready-made groups (core/sitepresets.py). One item owns a group
  like a site; its rules render after every hand-typed site rule, the github
  group last, because the AI group holds some GitHub Copilot hosts.
- `target`: "server" (the default), "direct", "block" or "auto". The last three
  need no profile_uid and never count as a deleted server. "auto" sites share
  one balancer over the route's candidates (core/autoroute.py).
- `apps`: [{"key", "name", "matchers"}], stored whole so a config is built
  without scanning the disk. One item owns a key; an item may hold only apps.
"""
from __future__ import annotations

import ipaddress
import re
import sys
from dataclasses import dataclass, field

from .. import paths
from . import exits as exits_mod
from . import localproxies as localproxies_mod
from . import sitepresets
from .autoroute import BALANCER_TAG
from .profiles import Profile
from .routing import PROCESS_SOURCE, _sanitize_simple_domain

# Where an item's sites leave, when it says so. "server" is the default: the
# item's own profile_uid, exactly what an item without the key has always
# meant.
TARGETS = ("server", "direct", "block", "auto")

# Matched by prefix in both places, so only exact outbound tags go in.
PROBE_URL = "https://www.gstatic.com/generate_204"
PROBE_INTERVAL = "60s"


@dataclass
class SiteRoute:
    """One item's sites to render.

    *domains* is the hand-typed sites; *groups* is one (key, domains, ips)
    tuple per group, in the stored order. The two never share a rule: a
    hand-typed site rule always comes first, then every group rule with the
    github group last. *target* is where they leave: "direct", "block" and
    "auto" need no server (*candidates* are the servers "auto" picks among); a *profile* of None is a deleted server, which goes to
    block like the sites of today.
    """

    profile: Profile | None
    domains: list[str]
    blocked: bool = False
    target: str = "server"
    groups: list[tuple[str, list[str], list[str]]] = field(default_factory=list)
    apps: list[dict] = field(default_factory=list)
    candidates: list[Profile] = field(default_factory=list)


def outbound_tag(profile: Profile) -> str:
    return f"sites-{profile.uid}"


def _normalise(entry) -> str | None:
    """One pasted line -> an Xray domain matcher, or None.

    A pasted URL keeps its host (the user, a path and a port are dropped);
    everything else goes through the same normalisation the routing page's own
    entries do, so "example.com" and "domain:example.com" mean the same thing
    here as they do there.
    """
    if not isinstance(entry, str):
        return None
    text = entry.strip()
    if not text or text.startswith("#"):
        return None
    if "://" in text:
        # A pasted link keeps its host: the user, the port, the path and the
        # query are all dropped.
        netloc = text.split("://", 1)[1].split("/", 1)[0]
        host = netloc.rsplit("@", 1)[-1]
        # An IPv6 host is bracketed, and its own colons are not a port.
        text = host[1:].partition("]")[0] if host.startswith("[") else host.rsplit(":", 1)[0]
        if not text.strip():
            return None
    # "example.com:443" would be saved as a name no request ever has.
    text = re.sub(r"^((?:domain:|full:)?[^:/]+):\d+$", r"\1", text)
    return _sanitize_simple_domain(text)


def normalise_domains(entries) -> list[str]:
    """Every site of one item, de-duplicated in the order given."""
    out: list[str] = []
    for entry in entries or []:
        normed = _normalise(entry)
        if normed and normed not in out:
            out.append(normed)
    return out


def _address(matcher: str) -> str | None:
    """The IP or CIDR a domain matcher holds, or None for a real name."""
    kind, _, value = matcher.partition(":")
    if kind not in ("domain", "full"):
        return None
    # Xray reads no zone and no netmask, though ipaddress takes both.
    address, slash, prefix = value.partition("/")
    if "%" in address or (slash and not prefix.isdigit()):
        return None
    try:
        ipaddress.ip_network(value, strict=False)
    except ValueError:
        return None
    return value


# -- apps ----------------------------------------------------------------------

_ABSOLUTE = re.compile(r"^(/|[A-Za-z]:/)[^/]")
_OWN_NAMES = ("sushtun", "xray", "tun2socks")


def _own_programs() -> list[str]:
    own = [paths.xray_exe(), paths.tun2socks_bin()]
    if getattr(sys, "frozen", False):
        own.append(sys.executable)
    return [str(p).replace("\\", "/") for p in own]


def _usable(matcher) -> bool:
    """An absolute path or folder that is not one of sushTun's own programs."""
    if not isinstance(matcher, str) or not _ABSOLUTE.match(matcher):
        return False
    last = matcher.rstrip("/").rsplit("/", 1)[-1].casefold()
    if last.removesuffix(".exe").removesuffix(".app") in _OWN_NAMES:
        return False
    return not (matcher.endswith("/")
                and any(own.startswith(matcher) for own in _own_programs()))


def clean_app(entry) -> dict | None:
    """One saved app with only its usable matchers, or None. O(matchers)."""
    if not isinstance(entry, dict):
        return None
    key, name, matchers = entry.get("key"), entry.get("name"), entry.get("matchers")
    if not (isinstance(key, str) and key and isinstance(name, str)
            and isinstance(matchers, (list, tuple))):
        return None
    good = [m for m in matchers if _usable(m)]
    return {"key": key, "name": name or key, "matchers": good} if good else None


def apps_of(item) -> list[dict]:
    """One item's usable apps, each key once."""
    entries = item.get("apps") if isinstance(item, dict) else None
    out: dict[str, dict] = {}
    for entry in entries if isinstance(entries, list) else []:
        app = clean_app(entry)
        if app is not None:
            out.setdefault(app["key"], app)
    return list(out.values())


def _stored_apps(item) -> list:
    """The raw list, so a move never rewrites what it does not touch."""
    entries = item.get("apps")
    return list(entries) if isinstance(entries, list) else []


def _without_app(entries: list, key: str) -> list:
    return [e for e in entries if not (isinstance(e, dict) and e.get("key") == key)]


def _app_key(app) -> str:
    return app.get("key") if isinstance(app, dict) else app


# -- the saved items' new keys -------------------------------------------------

_TARGET_DEFAULT = "server"


def _target_of(item) -> str:
    """One item's target. An unknown one reads as the default: prepare()
    reports it (and skips the item) where the target is really read."""
    target = item.get("target", _TARGET_DEFAULT)
    return target if target in TARGETS else str(target)


def _preset_keys(item) -> list:
    """One item's preset keys, in order. A non-string key stays in the list
    so prepare() can warn about it instead of dropping it in silence."""
    keys = item.get("presets")
    if not isinstance(keys, list):
        return []
    return [k for k in keys if isinstance(k, str)]


def _emptied(item, domains=None, presets=None, apps=None) -> bool:
    """Whether an item is left with no site, group or app."""
    return not (
        (normalise_domains(item.get("domains")) if domains is None else domains)
        or (_preset_keys(item) if presets is None else presets)
        or (_stored_apps(item) if apps is None else apps))


def _one_of(who: str, site, preset, app) -> None:
    if sum(x is not None for x in (site, preset, app)) != 1:
        raise ValueError(f"{who}() takes one of site=, preset= or app=")


def _strip(item: dict, site, preset, app) -> dict | None:
    """*item* without the thing: itself when it never had it, None when that
    empties it."""
    if app is not None:
        had = _stored_apps(item)
        rest = _without_app(had, _app_key(app))
        if len(rest) == len(had):
            return item
        return None if _emptied(item, apps=rest) else {**item, "apps": rest}
    if preset is not None:
        keys = _preset_keys(item)
        if preset not in keys:
            return item
        rest = [k for k in keys if k != preset]
        return None if _emptied(item, presets=rest) else {**item, "presets": rest}
    domains = normalise_domains(item.get("domains"))
    rest = [d for d in domains if d != site]
    if len(rest) == len(domains):
        return item
    return None if _emptied(item, domains=rest) else {**item, "domains": rest}


def _add(item: dict, site, preset, app) -> dict:
    """*item* with the thing on it."""
    if app is not None:
        return {**item, "apps": [*_without_app(_stored_apps(item), app["key"]), app]}
    key, value = ("presets", preset) if preset is not None else ("domains", site)
    have = (list(item.get("presets") or []) if preset is not None
            else normalise_domains(item.get("domains")))
    return {**item, key: have if value in have else [*have, value]}


def _site(site) -> str:
    normed = normalise_domains([site])
    if not normed:
        raise ValueError(f"invalid site {site!r}")
    return normed[0]


def assign(items, *, site=None, preset=None, app=None, target=_TARGET_DEFAULT,
           profile_uid: str = "") -> list:
    """Move one site, preset or app to one place. New list, input untouched.

    It leaves every other item (sites compared normalised, apps by key), an
    item left empty is dropped, and it joins the enabled item of that target
    or makes a new one. ValueError for an invalid or unknown thing. O(items).
    """
    _one_of("assign", site, preset, app)
    if target not in TARGETS:
        raise ValueError(f"unknown target {target!r}")
    if preset is not None and sitepresets.get(preset) is None:
        raise ValueError(f"unknown preset {preset!r}")
    if site is not None:
        site = _site(site)
    if app is not None:
        app = clean_app(app)
        if app is None:
            raise ValueError("invalid app")

    out: list = []
    for item in items:
        if isinstance(item, dict):
            item = _strip(item, site, preset, app)
        if item is not None:
            out.append(item)

    for index, item in enumerate(out):
        if not isinstance(item, dict):
            continue
        if item.get("enabled", True) is False or _target_of(item) != target:
            continue
        if target == "server" and (item.get("profile_uid") or "") != profile_uid:
            continue
        out[index] = _add(item, site, preset, app)
        return out
    join = {"profile_uid": profile_uid, "domains": [], "enabled": True,
            "target": target}
    return [*out, _add(join, site, preset, app)]


def release(items, *, site=None, preset=None, app=None) -> list:
    """Remove one thing everywhere: it follows the main line again. New list,
    input untouched. O(items)."""
    _one_of("release", site, preset, app)
    if site is not None:
        site = _site(site)
    out = []
    for item in items:
        if isinstance(item, dict):
            item = _strip(item, site, preset, app)
        if item is not None:
            out.append(item)
    return out


def owner(items, *, site=None, preset=None, app=None) -> tuple[str, str] | None:
    """(target, profile_uid) of the enabled item that holds the thing, or None."""
    wanted = normalise_domains([site]) if site is not None else []
    for item in items:
        if not isinstance(item, dict) or item.get("enabled", True) is False:
            continue
        if ((preset is not None and preset in _preset_keys(item))
                or (wanted and wanted[0] in normalise_domains(item.get("domains")))
                or (app is not None
                    and any(a["key"] == _app_key(app) for a in apps_of(item)))):
            return (_target_of(item), item.get("profile_uid") or "")
    return None


def prepare(items, get_profile) -> tuple[list[SiteRoute], list[str]]:
    """The site routes to render, and one warning per site, app or item dropped.

    A site belongs to one server only, so an item whose site another server
    already has keeps the rest of its sites and loses only that one. A route
    whose server is gone is kept with `blocked`: its sites still go nowhere,
    and dropping the item would answer a question the user already asked.

    A group belongs to one item too: the first enabled item that lists it
    keeps it whole -- domains and ips -- and a later one loses it with one
    warning naming the group. Hosts two different groups share stay in both:
    the rule order already decides between them. An unknown target skips the
    item with a warning; an unknown preset key warns and keeps the rest.
    """
    if not isinstance(items, list) or not items:
        return [], []
    kept: list[SiteRoute] = []
    warnings: list[str] = []
    owner: dict[str, Profile] = {}
    claimed: dict[str, str] = {}  # preset key -> who keeps it, by name
    taken: dict[str, str] = {}    # app key -> who keeps it, by name
    for item in items:
        if not isinstance(item, dict):
            warnings.append("Site route skipped: not a site route.")
            continue
        if item.get("enabled", True) is False:
            continue  # switched off: not an error, just skipped
        target = item.get("target", _TARGET_DEFAULT)
        if target not in TARGETS:
            warnings.append(f"Site route skipped: unknown target '{target}'.")
            continue
        uid = item.get("profile_uid")
        profile = get_profile(uid) if uid else None
        if target != "server":
            who = _SLOTS[target][1]
        elif profile is None:
            who = uid or "Nowhere"
        else:
            who = profile.name or profile.address
        all_domains = normalise_domains(item.get("domains"))
        groups: list[tuple[str, list[str], list[str]]] = []
        lost_groups: list[str] = []  # keys another item already kept
        for key in _preset_keys(item):
            preset = sitepresets.get(key)
            if preset is None:
                warnings.append(f"Site route: unknown group '{key}', skipped.")
                continue
            if key in claimed:
                warnings.append(
                    f"Site route: the group '{key}' already goes through "
                    f"{claimed[key]}.")
                lost_groups.append(key)
                continue  # the first enabled item keeps the group whole
            claimed[key] = who
            groups.append((key, list(preset.domains), list(preset.ips)))
        apps: list[dict] = []
        lost_apps = False
        raw = item.get("apps", [])
        usable = apps_of(item)
        entries = raw if isinstance(raw, list) else None
        if entries is None or any(clean_app(e) is None
                                  or len(clean_app(e)["matchers"]) != len(e["matchers"])
                                  for e in entries):
            warnings.append("Site route: an app entry that cannot be used was left out.")
        for app in usable:
            if app["key"] in taken:
                warnings.append(f"Site route: the app '{app['name']}' already goes "
                                f"through {taken[app['key']]}.")
                lost_apps = True
                continue
            taken[app["key"]] = who
            apps.append(app)
        if target != "server":
            # No server for these: the target is the whole answer.
            if not all_domains and not groups and not apps:
                warnings.append("Site route skipped: add at least one site.")
                continue
            domains = [d for d in all_domains if d not in owner]
            for d in all_domains:
                if d in owner:
                    state = ("goes direct" if owner[d] is _DIRECT else
                             "is automatic" if owner[d] is _AUTO else "is already blocked")
                    warnings.append(f"Site route: '{d}' {state} already.")
            for d in domains:
                owner[d] = _SLOTS[target][0]
            kept.append(SiteRoute(None, domains, target=target, groups=groups, apps=apps))
            continue
        if profile is None:
            warnings.append("Site route: its server no longer exists, so its "
                            "sites go nowhere until you pick another.")
            if all_domains or groups or apps:
                kept.append(SiteRoute(None, all_domains, blocked=True,
                                      groups=groups, apps=apps))
            continue
        if not (all_domains or groups or apps or lost_groups or lost_apps):
            warnings.append("Site route skipped: add at least one site.")
            continue
        domains = [d for d in all_domains if d not in owner]
        for d in all_domains:
            if d in owner:
                first = owner[d]
                warnings.append(
                    f"Site route: '{d}' already goes through "
                    f"{first.name or first.address}.")
        if not domains and not groups and not apps:
            continue  # the group warning above already said where it went
        for d in domains:
            owner[d] = profile
        kept.append(SiteRoute(profile, domains, groups=groups, apps=apps))
    return kept, warnings


# The ownership slots the serverless targets claim: a site belongs
# to one item, and these stand in for "the direct line" and "the blocked
# line" in prepare()'s map. Only their names in the warning matter.
_DIRECT = Profile(name="direct", protocol="", address="", port=0)
_BLOCKED = Profile(name="block", protocol="", address="", port=0)
_AUTO = Profile(name="the automatic line", protocol="", address="", port=0)
_SLOTS = {"direct": (_DIRECT, "the direct line"), "block": (_BLOCKED, "the blocked line"),
          "auto": (_AUTO, "the automatic line")}


def apply(cfg: dict, routes: list[SiteRoute], core_cfg: dict | None,
          active: Profile | None, on_legacy: bool = False) -> tuple[list[dict], list[str]]:
    """One outbound per server the sites leave through, and their rules.

    A server the running core cannot carry sends its sites to `block`, with a
    warning. Rule order over all routes: hand-typed domains, then one process
    rule per item with apps, then group rules with github last: the user named
    a site by hand, and an app is more exact than a group. All "auto" routes share one balancer. O(sites + servers
    * outbounds).
    """
    rules: list[dict] = []
    warnings: list[str] = []
    typed: list[dict] = []
    app_rules: list[dict] = []
    group_rules: list[tuple[bool, int, dict]] = []  # (is github, order, rule)
    built: set[str] = set()
    auto = _auto_tags(cfg, routes, core_cfg, active, on_legacy, built)
    for route in routes:
        if route.target == "auto":
            tag = None
        elif route.target in ("direct", "block"):
            tag = route.target
        elif route.profile is None:
            # A dropped server's sites go nowhere rather than silently
            # somewhere else: the user chose that exit on purpose. prepare()
            # already said why, so this stays quiet.
            tag = "block"
        elif active is not None and route.profile.uid == active.uid:
            tag = "proxy"  # the live server already has its outbound
        else:
            why = localproxies_mod.core_problem(route.profile, core_cfg, on_legacy)
            if why is not None:
                tag = "block"
                warnings.append(f"Site route: {why}; its sites go nowhere until then.")
            else:
                tag = outbound_tag(route.profile)
                if tag not in built:
                    cfg.setdefault("outbounds", []).append(
                        exits_mod.exit_outbound(route.profile, tag, core_cfg))
                    built.add(tag)
        # A domain rule never matches a connection made to an address. The two
        # need separate rules: Xray requires every field of one rule to match.
        names = [d for d in route.domains if _address(d) is None]
        addresses = [a for d in route.domains if (a := _address(d)) is not None]
        for kind, values in (("domain", names), ("ip", addresses)):
            if values:
                typed.append({"type": "field", kind: values, **_leave_by(tag)})
        if route.apps:
            matchers = dict.fromkeys(m for app in route.apps for m in app["matchers"])
            app_rules.append({"type": "field", **PROCESS_SOURCE, "process": list(matchers),
                              **_leave_by(tag)})
        for order, (key, domains, ips) in enumerate(route.groups):
            for kind, values in (("domain", domains), ("ip", ips)):
                if values:
                    group_rules.append(
                        (key == "github", order,
                         {"type": "field", kind: list(values), **_leave_by(tag)}))
    group_rules.sort(key=lambda entry: (entry[0], entry[1]))
    rules.extend(typed)
    rules.extend(app_rules)
    rules.extend(rule for _github, _order, rule in group_rules)
    if any(r.target == "auto" for r in routes):
        warnings.extend(_apply_balancer(cfg, rules, auto))
    return rules, warnings


def _leave_by(tag: str | None) -> dict:
    """A rule's way out; None is the automatic balancer."""
    return {"balancerTag": BALANCER_TAG} if tag is None else {"outboundTag": tag}


def _auto_tags(cfg: dict, routes, core_cfg, active, on_legacy, built: set) -> list[str]:
    """Add one outbound per automatic candidate; their tags, each once."""
    tags: dict[str, None] = {}
    for route in routes:
        if route.target != "auto":
            continue
        for profile in route.candidates:
            if active is not None and profile.uid == active.uid:
                tags["proxy"] = None
                continue
            if localproxies_mod.core_problem(profile, core_cfg, on_legacy) is not None:
                continue
            tag = outbound_tag(profile)
            if tag not in built:
                cfg.setdefault("outbounds", []).append(
                    exits_mod.exit_outbound(profile, tag, core_cfg))
                built.add(tag)
            tags[tag] = None
    return list(tags)


def _apply_balancer(cfg: dict, rules: list[dict], tags: list[str]) -> list[str]:
    """The balancer and observatory over *tags*, or the main server when none
    is usable. Xray matches selectors by prefix, so a tag that is the start of
    a stranger's tag is left out."""
    others = [o.get("tag", "") for o in cfg.get("outbounds", []) if o.get("tag") not in tags]
    safe = [t for t in tags if not any(other.startswith(t) for other in others)]
    if not safe:
        for rule in rules:
            if rule.pop("balancerTag", None):
                rule["outboundTag"] = "proxy"
        return ["Site route: no server is ready for the automatic line, so its sites "
                "stay on the main server."]
    cfg.setdefault("routing", {})["balancers"] = [{
        "tag": BALANCER_TAG, "selector": safe,
        "strategy": {"type": "leastPing"}, "fallbackTag": "proxy"}]
    cfg["observatory"] = {"subjectSelector": list(safe), "probeURL": PROBE_URL,
                          "probeInterval": PROBE_INTERVAL, "enableConcurrency": True}
    return []
