"""Site routes: sites that always leave through one chosen server.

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

A saved item may carry two more keys, both optional and both ignored by an
item that has neither (the item then renders exactly what it always has):

- `presets`: ready-made groups (core/sitepresets.py) the item also carries.
  A group belongs to one item, like a site: the first enabled item keeps it,
  domains and ips whole, and the later ones lose it with one warning naming
  the group. The rendered order is every hand-typed site rule first, then
  every group rule, the github group last of all -- one rule per kind, never
  one mixed rule -- because the AI group holds some GitHub Copilot hosts and
  a hand-typed site always beats a group. Hosts two groups share (the
  Copilot ones) are normal and stay in both: the rule order decides.
- `target`: "server" (through the item's own server), "direct" (no server
  needed) or "block". An item with either of the last two never needs a
  profile_uid, and never counts as a deleted server.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import exits as exits_mod
from . import localproxies as localproxies_mod
from . import sitepresets
from .profiles import Profile
from .routing import _sanitize_simple_domain

# Where an item's sites leave, when it says so. "server" is the default: the
# item's own profile_uid, exactly what an item without the key has always
# meant.
TARGETS = ("server", "direct", "block")


@dataclass
class SiteRoute:
    """One item's sites to render.

    *domains* is the hand-typed sites; *groups* is one (key, domains, ips)
    tuple per group, in the stored order. The two never share a rule: a
    hand-typed site rule always comes first, then every group rule with the
    github group last. *target* is where they leave: "direct" and "block"
    need no server; a *profile* of None is a deleted server, which goes to
    block like the sites of today.
    """

    profile: Profile | None
    domains: list[str]
    blocked: bool = False
    target: str = "server"
    groups: list[tuple[str, list[str], list[str]]] = field(default_factory=list)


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
        text = netloc.rsplit("@", 1)[-1].rsplit(":", 1)[0]
        if not text.strip():
            return None
    return _sanitize_simple_domain(text)


def normalise_domains(entries) -> list[str]:
    """Every site of one item, de-duplicated in the order given."""
    out: list[str] = []
    for entry in entries or []:
        normed = _normalise(entry)
        if normed and normed not in out:
            out.append(normed)
    return out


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


def _emptied(item, domains=None, presets=None) -> bool:
    """Whether an item left with neither sites nor groups."""
    return (not (domains if domains is not None
                 else normalise_domains(item.get("domains")))) \
        and not (presets if presets is not None else _preset_keys(item))


def assign(items, *, site=None, preset=None, target=_TARGET_DEFAULT,
           profile_uid: str = "") -> list:
    """Move one site or one preset to one place. New list, input untouched.

    The site or preset leaves every other item (compared as normalised
    domains, so "example.com" and "domain:example.com" are the same site),
    everything else keeps its order, an item left with neither sites nor
    groups is dropped, and the moved thing joins the existing enabled item of
    that target or makes a new one. ValueError for an invalid site, an
    unknown preset, or both (or neither) given.
    """
    if (site is None) == (preset is None):
        raise ValueError("assign() takes one of site= or preset=, not both")
    if target not in TARGETS:
        raise ValueError(f"unknown target {target!r}")
    if preset is not None:
        if sitepresets.get(preset) is None:
            raise ValueError(f"unknown preset {preset!r}")
        wanted = None

        def match(item):
            return preset in _preset_keys(item)
    else:
        normed = normalise_domains([site])
        if not normed:
            raise ValueError(f"invalid site {site!r}")
        site = normed[0]
        wanted = site

        def match(item):
            return site in normalise_domains(item.get("domains"))

    moved_out: list = []
    for item in items:
        if not isinstance(item, dict):
            moved_out.append(item)
            continue
        if match(item):
            if preset is None:
                rest = [d for d in normalise_domains(item.get("domains"))
                        if d != wanted]
                if not _emptied(item, domains=rest):
                    moved_out.append({**item, "domains": rest})
                continue
            keys = [k for k in _preset_keys(item) if k != preset]
            if not _emptied(item, presets=keys):
                moved_out.append({**item, "presets": keys})
            continue
        moved_out.append(item)

    # The item to join: enabled, of this target and server (or, for
    # direct/block, of that target at all).
    for index, item in enumerate(moved_out):
        if not isinstance(item, dict):
            continue
        if item.get("enabled", True) is False or _target_of(item) != target:
            continue
        if target == "server" and (item.get("profile_uid") or "") != profile_uid:
            continue
        if preset is None:
            domains = normalise_domains(item.get("domains"))
            if site not in domains:
                domains.append(site)
            moved_out[index] = {**item, "domains": domains}
        else:
            keys = list(item.get("presets") or [])
            if preset not in keys:
                keys.append(preset)
            moved_out[index] = {**item, "presets": keys}
        return moved_out
    join = {"profile_uid": profile_uid, "domains": [], "enabled": True,
            "target": target}
    if preset is not None:
        join["presets"] = [preset]
    else:
        join["domains"] = [site]
    moved_out.append(join)
    return moved_out


def release(items, *, site=None, preset=None) -> list:
    """Remove one site or one preset everywhere: it follows the main line
    again. New list, input untouched."""
    if (site is None) == (preset is None):
        raise ValueError("release() takes one of site= or preset=, not both")
    out = []
    for item in items:
        if not isinstance(item, dict):
            out.append(item)
            continue
        if preset is None:
            normed = normalise_domains([site])
            if not normed:
                raise ValueError(f"invalid site {site!r}")
            rest = [d for d in normalise_domains(item.get("domains"))
                    if d != normed[0]]
            if len(rest) == len(normalise_domains(item.get("domains"))):
                out.append(item)  # the item never had it: keep it as it is
                continue
            if not _emptied(item, domains=rest):
                out.append({**item, "domains": rest})
            continue
        keys = _preset_keys(item)
        if preset not in keys:
            out.append(item)
            continue
        rest = [k for k in keys if k != preset]
        if not _emptied(item, presets=rest):
            out.append({**item, "presets": rest})
        continue
    return out


def owner(items, *, site=None, preset=None) -> tuple[str, str] | None:
    """(target, profile_uid) of the enabled item that holds the site or the
    preset, or None when nothing does. A non-dict item holds nothing."""
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("enabled", True) is False:
            continue
        keys = _preset_keys(item)
        if preset is not None and preset in keys:
            return (_target_of(item), item.get("profile_uid") or "")
        if site is not None:
            normed = normalise_domains([site])
            if normed and normed[0] in normalise_domains(item.get("domains")):
                return (_target_of(item), item.get("profile_uid") or "")
    return None


def prepare(items, get_profile) -> tuple[list[SiteRoute], list[str]]:
    """The site routes to render, and one warning per site or item dropped.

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
        if target in ("direct", "block"):
            who = "the direct line" if target == "direct" else "the blocked line"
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
        if target in ("direct", "block"):
            # No server for these: the target is the whole answer.
            if not all_domains and not groups:
                warnings.append("Site route skipped: add at least one site.")
                continue
            domains = [d for d in all_domains if d not in owner]
            for d in all_domains:
                if d in owner:
                    warnings.append(
                        f"Site route: '{d}' "
                        f"{'goes direct' if owner[d] is _DIRECT else 'is already blocked'}"
                        f" already.")
            for d in domains:
                owner[d] = _DIRECT if target == "direct" else _BLOCKED
            kept.append(SiteRoute(None, domains, target=target, groups=groups))
            continue
        if profile is None:
            warnings.append("Site route: its server no longer exists, so its "
                            "sites go nowhere until you pick another.")
            if all_domains or groups:
                kept.append(SiteRoute(None, all_domains, blocked=True,
                                      groups=groups))
            continue
        if not all_domains and not groups and not lost_groups:
            warnings.append("Site route skipped: add at least one site.")
            continue
        domains = [d for d in all_domains if d not in owner]
        for d in all_domains:
            if d in owner:
                first = owner[d]
                warnings.append(
                    f"Site route: '{d}' already goes through "
                    f"{first.name or first.address}.")
        if not domains and not groups:
            continue  # the group warning above already said where it went
        for d in domains:
            owner[d] = profile
        kept.append(SiteRoute(profile, domains, groups=groups))
    return kept, warnings


# The two ownership slots the direct and block targets claim: a site belongs
# to one item, and these stand in for "the direct line" and "the blocked
# line" in prepare()'s map. Only their names in the warning matter.
_DIRECT = Profile(name="direct", protocol="", address="", port=0)
_BLOCKED = Profile(name="block", protocol="", address="", port=0)


def apply(cfg: dict, routes: list[SiteRoute], core_cfg: dict | None,
          active: Profile | None, on_legacy: bool = False) -> tuple[list[dict], list[str]]:
    """One outbound per server the sites leave through, and their rules.

    A route whose server the running core cannot carry sends its sites to
    `block` instead, with a warning: silently moving them to the default
    outbound would answer a question the user already asked. A route with a
    `target` of direct or block needs no server at all. The rules come in
    this order over every route: every hand-typed domain rule, then every
    group's ip and domain rules with the github group last, then each route's
    own ips -- so one server still has one outbound, and a hand-typed site
    always beats a group.
    """
    rules: list[dict] = []
    warnings: list[str] = []
    typed: list[dict] = []
    group_rules: list[dict] = []
    built: set[str] = set()
    for route in routes:
        if route.target in ("direct", "block"):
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
        if route.domains:
            typed.append({"type": "field", "domain": list(route.domains),
                          "outboundTag": tag})
        # The github group last of all: the AI group holds some GitHub
        # Copilot hosts, and its rule must win over the github one.
        for _key, domains, ips in sorted(
                route.groups, key=lambda g: g[0] == "github"):
            if domains:
                group_rules.append({"type": "field", "domain": list(domains),
                                    "outboundTag": tag})
            if ips:
                group_rules.append({"type": "field", "ip": list(ips),
                                    "outboundTag": tag})
    rules.extend(typed)
    rules.extend(group_rules)
    return rules, warnings
