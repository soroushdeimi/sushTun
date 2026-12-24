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
"""
from __future__ import annotations

from dataclasses import dataclass

from . import exits as exits_mod
from . import localproxies as localproxies_mod
from .profiles import Profile
from .routing import _sanitize_simple_domain


@dataclass
class SiteRoute:
    profile: Profile | None
    domains: list[str]
    blocked: bool = False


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


def prepare(items, get_profile) -> tuple[list[SiteRoute], list[str]]:
    """The site routes to render, and one warning per site or item dropped.

    A site belongs to one server only, so an item whose site another server
    already has keeps the rest of its sites and loses only that one. A route
    whose server is gone is kept with `blocked`: its sites still go nowhere,
    and dropping the item would answer a question the user already asked.
    """
    if not isinstance(items, list) or not items:
        return [], []
    kept: list[SiteRoute] = []
    warnings: list[str] = []
    owner: dict[str, Profile] = {}
    for item in items:
        if not isinstance(item, dict):
            warnings.append("Site route skipped: not a site route.")
            continue
        if item.get("enabled", True) is False:
            continue  # switched off: not an error, just skipped
        uid = item.get("profile_uid")
        profile = get_profile(uid) if uid else None
        all_domains = normalise_domains(item.get("domains"))
        if profile is None:
            warnings.append("Site route: its server no longer exists, so its "
                            "sites go nowhere until you pick another.")
            if all_domains:
                kept.append(SiteRoute(None, all_domains, blocked=True))
            continue
        if not all_domains:
            warnings.append("Site route skipped: add at least one site.")
            continue
        domains = [d for d in all_domains if d not in owner]
        for d in all_domains:
            if d in owner:
                first = owner[d]
                warnings.append(
                    f"Site route: '{d}' already goes through "
                    f"{first.name or first.address}.")
        if not domains:
            continue
        for d in domains:
            owner[d] = profile
        kept.append(SiteRoute(profile, domains))
    return kept, warnings


def apply(cfg: dict, routes: list[SiteRoute], core_cfg: dict | None,
          active: Profile | None, on_legacy: bool = False) -> tuple[list[dict], list[str]]:
    """One outbound per server the sites leave through, and their rules.

    A route whose server the running core cannot carry sends its sites to
    `block` instead, with a warning: silently moving them to the default
    outbound would answer a question the user already asked.
    """
    rules: list[dict] = []
    warnings: list[str] = []
    built: set[str] = set()
    for route in routes:
        if route.profile is None:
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
        rules.append({"type": "field", "domain": list(route.domains), "outboundTag": tag})
    return rules, warnings
