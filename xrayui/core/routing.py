"""Build Xray routing rules from bypass settings.

Two modes share one settings["routing"] dict:
- "simple" (default): the flat toggles below, unchanged from before rule
  sets existed. Traffic with no matching rule falls through to the first
  outbound ("proxy"), so only "direct"/"block" need rules.
- a custom rule set (routing["mode"] == a routing["sets"][i]["id"]): the
  set's own rules, converted the way v2rayN's GenRoutingUserRule does
  (see convert_user_rule). low_usage still applies in this mode too, as
  a direct rule ahead of the set's own rules, since a custom set has no
  idea what "low usage" means on its own.

Country and low-usage bypass use geosite/geoip categories from the bundled
Loyalsoldier data (ir/ru/cn, category-ads-all, private, win-spy/update/extra,
apple-update).
"""
from __future__ import annotations

import ipaddress
import re
import sys

# geosite/geoip category groups per country. First entry is domains, second IPs.
# The bare `domain:<tld>` entries also catch national domains the curated
# geosite lists miss (category-ir alone covers only a couple hundred).
COUNTRY_RULES: dict[str, tuple[list[str], list[str]]] = {
    "iran": (["geosite:category-ir", "domain:ir"], ["geoip:ir"]),
    "russia": (["geosite:category-ru", "domain:ru", "domain:su"], ["geoip:ru"]),
    "china": (["geosite:cn", "geosite:geolocation-cn", "domain:cn"], ["geoip:cn"]),
}

# Windows telemetry/update/background. geosite:win-* come from Loyalsoldier data;
# the explicit domains are a fallback if plain upstream data is bundled instead.
LOW_USAGE_CATEGORIES = ["geosite:win-spy", "geosite:win-update", "geosite:win-extra"]
LOW_USAGE_DOMAINS: list[str] = [
    "domain:telemetry.microsoft.com",
    "domain:vortex.data.microsoft.com",
    "domain:watson.telemetry.microsoft.com",
    "domain:settings-win.data.microsoft.com",
    "domain:events.data.microsoft.com",
    "domain:events.data.msn.com",
    "domain:windowsupdate.com",
    "domain:update.microsoft.com",
    "domain:delivery.mp.microsoft.com",
    "domain:dl.delivery.mp.microsoft.com",
    "domain:ctldl.windowsupdate.com",
    "domain:nexus.officeapps.live.com",
    "domain:nexusrules.officeapps.live.com",
]

# The macOS counterpart: software/OS updates, App Store downloads and
# analytics, which macOS fetches in the background on its own schedule. Never
# iCloud or push: those carry the user's own data and messages.
MAC_LOW_USAGE_CATEGORIES = ["geosite:apple-update"]
MAC_LOW_USAGE_DOMAINS: list[str] = [
    "domain:swscan.apple.com",
    "domain:swdist.apple.com",
    "domain:swcdn.apple.com",
    "domain:swcdnlocator.apple.com",
    "domain:updates.cdn-apple.com",
    "domain:updates-http.cdn-apple.com",
    "domain:mesu.apple.com",
    "domain:gdmf.apple.com",
    "domain:oscdn.apple.com",
    "domain:osrecovery.apple.com",
    "domain:appldnld.apple.com",
    "domain:osxapps.itunes.apple.com",
    "domain:xp.apple.com",
    "domain:metrics.apple.com",
]


def low_usage_domains(platform: str | None = None) -> list[str]:
    """What low-usage mode sends around the tunnel on this OS."""
    if (platform or sys.platform) == "darwin":
        return [*MAC_LOW_USAGE_CATEGORIES, *MAC_LOW_USAGE_DOMAINS]
    return [*LOW_USAGE_CATEGORIES, *LOW_USAGE_DOMAINS]


_PREFIXES = ("domain:", "full:", "geosite:", "regexp:", "keyword:", "ext:")

DOMAIN_STRATEGIES = ("AsIs", "IPIfNonMatch", "IPOnDemand")

_OUTBOUNDS = ("proxy", "direct", "block")
# re.ASCII: bare \d also matches Persian and Arabic-Indic digits, which int()
# happily converts, so a port like ۸۰۸۰ reached the config and the core
# refused the whole file ("invalid port: ۸۰۸۰ > invalid character").
_PORT_RE = re.compile(r"^\d+(-\d+)?(,\d+(-\d+)?)*$", re.ASCII)
_NETWORKS = ("tcp", "udp", "tcp,udp")


def _norm_domain(d: str) -> str:
    d = d.strip()
    low = d.lower()
    for prefix in _PREFIXES:
        if low.startswith(prefix):
            rest = d[len(prefix):].strip()
            if prefix in ("ext:", "geosite:", "regexp:"):
                return f"{prefix}{rest}"
            if prefix == "domain:":
                rest = rest.lstrip("*.").strip()
            return f"{prefix}{rest.lower()}"
    clean = d.lstrip("*.").strip().lower()
    return f"domain:{clean}"


def _sanitize_simple_domain(entry) -> str | None:
    # Same policy as custom rules (convert_user_rule): a bad line is dropped,
    # never the whole config. Custom rules keep any domain text, but a typo
    # with whitespace ("exa mple.com") would invalidate the rendered config,
    # so simple-mode entries carrying whitespace are dropped here.
    if not isinstance(entry, str):
        return None
    d = entry.replace("<COMMA>", ",").strip()
    if not d or d.startswith("#"):
        return None
    if any(c.isspace() for c in d):
        return None
    normed = _norm_domain(d)
    if normed == "domain:" or normed in _PREFIXES:
        return None
    return normed


def ignored_simple_entries(r: dict) -> list[str]:
    """The typed lines of the simple lists that no rule is made from."""
    bad = []
    for key, good in (("bypass_domains", _sanitize_simple_domain),
                      ("bypass_ips", _sanitize_ip),
                      ("proxy_domains", _sanitize_simple_domain)):
        bad += [e for e in _coerce_str_list(r.get(key, []))
                if e.strip() and not e.strip().startswith("#") and good(e) is None]
    return bad


def _simple_rules(r: dict) -> list[dict]:
    rules: list[dict] = []

    if r.get("block_ads"):
        rules.append({"type": "field", "domain": ["geosite:category-ads-all"],
                      "outboundTag": "block"})

    direct_domains: list[str] = []
    direct_ips: list[str] = []

    if r.get("direct_private", True):
        direct_domains.append("geosite:private")
        direct_ips.append("geoip:private")
    for country, key in (("iran", "direct_iran"), ("russia", "direct_russia"),
                         ("china", "direct_china")):
        if r.get(key):
            domains, ips = COUNTRY_RULES[country]
            direct_domains.extend(domains)
            direct_ips.extend(ips)
    if r.get("low_usage"):
        direct_domains.extend(low_usage_domains())
    for d in _coerce_str_list(r.get("bypass_domains", [])):
        normed = _sanitize_simple_domain(d)
        if normed and normed not in direct_domains:
            direct_domains.append(normed)
    for ip in _coerce_str_list(r.get("bypass_ips", [])):
        good = _sanitize_ip(ip)
        if good and good not in direct_ips:
            direct_ips.append(good)

    if direct_domains:
        rules.append({"type": "field", "domain": direct_domains, "outboundTag": "direct"})
    if direct_ips:
        rules.append({"type": "field", "ip": direct_ips, "outboundTag": "direct"})

    proxy_domains = []
    for d in _coerce_str_list(r.get("proxy_domains", [])):
        normed = _sanitize_simple_domain(d)
        if normed and normed not in proxy_domains:
            proxy_domains.append(normed)
    if proxy_domains:
        rules.append({"type": "field", "domain": proxy_domains, "outboundTag": "proxy"})

    return rules


def find_set(r: dict, set_id: str) -> dict | None:
    for s in r.get("sets") or []:
        if isinstance(s, dict) and s.get("id") == set_id:
            return s
    return None


def active_set(r: dict) -> dict | None:
    """The custom set routing["mode"] names, or None in simple mode."""
    mode = r.get("mode") or "simple"
    if mode == "simple":
        return None
    return find_set(r, mode)


def domain_strategy_for(r: dict) -> str:
    custom = active_set(r)
    strategy = (custom or {}).get("domain_strategy") or r.get("domain_strategy")
    return strategy if strategy in DOMAIN_STRATEGIES else "IPIfNonMatch"


def _coerce_str(value) -> str:
    """Anything a hand-edited or imported JSON might put in a string field.

    Notably: an int (a port typed as a JSON number, not a string) coerces;
    anything else that isn't already a string (a list, a dict, None) can't
    be meaningfully turned into one, so it becomes empty rather than
    crashing whatever calls .strip() on the result next.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return ""


def _coerce_str_list(value) -> list[str]:
    """A list field given as a bare string becomes a one-item list (a
    common hand-editing mistake); non-string entries are dropped rather
    than iterated character-by-character or crashing on .strip()."""
    if isinstance(value, str):
        value = [value]
    elif not isinstance(value, list):
        return []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]


def _sanitize_port(port) -> str:
    port = _coerce_str(port).strip()
    if not _PORT_RE.match(port):
        return ""
    # The regex only checks the shape. Xray refuses the whole config over one
    # number above 65535, so one bad custom rule kept the tunnel from starting
    # at all. It accepts 0 and a reversed range ("10-5"), so those stay.
    if any(int(n) > 65535 for n in re.split(r"[,-]", port)):
        return ""
    return port


def _sanitize_network(network) -> str:
    network = _coerce_str(network).strip()
    return network if network in _NETWORKS else ""


def _sanitize_ip(ip) -> str | None:
    if not isinstance(ip, str) or not ip.strip():
        return None
    ip = ip.strip()
    if ip.startswith(("geoip:", "ext:")):
        return ip
    try:
        ipaddress.ip_network(ip, strict=False)
    except ValueError:
        return None
    return ip


# Every process rule carries this. Xray checks the source before it looks a
# program up, and that lookup keeps the computer's addresses for a minute: an
# IPv6 packet that enters the new tunnel before its own address is set would
# leave every app unknown until then. The tunnel carries IPv4 only.
PROCESS_SOURCE = {"source": ["0.0.0.0/0"]}


def convert_user_rule(rule: dict) -> list[dict]:
    """One custom rule -> zero or more Xray field rules.

    Matches v2rayN's GenRoutingUserRule (ServiceLib/Services/CoreConfig/V2ray/
    V2rayRoutingService.cs): Xray ANDs every field inside one rule, so
    domain+ip in a single rule would almost never match both at once --
    split them into separate rules instead, each still carrying
    port/network/protocol. A rule with only port/network/protocol (no
    domain/ip/process) is emitted as-is. A bad field is dropped, not the
    whole rule: a bad rule must never stop Xray from starting.
    """
    if not rule.get("enabled", True):
        return []
    outbound = rule.get("outbound", "proxy")
    if outbound not in _OUTBOUNDS:
        return []

    port = _sanitize_port(rule.get("port", ""))
    network = _sanitize_network(rule.get("network", ""))
    protocol = _coerce_str_list(rule.get("protocol"))
    process = _coerce_str_list(rule.get("process"))

    domains = []
    for d in _coerce_str_list(rule.get("domain")):
        d = d.replace("<COMMA>", ",").strip()
        if d and not d.startswith("#"):
            normed = _norm_domain(d)
            if normed != "domain:" and normed not in _PREFIXES and normed not in domains:
                domains.append(normed)

    ips = []
    for x in _coerce_str_list(rule.get("ip")):
        ip = _sanitize_ip(x)
        if ip and ip not in ips:
            ips.append(ip)

    def base() -> dict:
        out: dict = {"type": "field", "outboundTag": outbound}
        if port:
            out["port"] = port
        if network:
            out["network"] = network
        if protocol:
            out["protocol"] = protocol
        return out

    out_rules: list[dict] = []
    if domains:
        r = base()
        r["domain"] = domains
        out_rules.append(r)
    if ips:
        r = base()
        r["ip"] = ips
        out_rules.append(r)
    if process:
        r = base()
        r.update(PROCESS_SOURCE, process=process)
        out_rules.append(r)
    if not out_rules and (port or network or protocol):
        out_rules.append(base())
    return out_rules


def build_rules(r: dict) -> list[dict]:
    mode = r.get("mode") or "simple"
    if mode == "simple":
        return _simple_rules(r)

    custom = find_set(r, mode)
    if custom is None:
        return _simple_rules(r)  # unknown/missing set id: fall back, never raise

    rules: list[dict] = []
    if r.get("low_usage"):
        domains = low_usage_domains()
        rules.append({"type": "field", "domain": domains, "outboundTag": "direct"})
    for rule in custom.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        try:
            rules.extend(convert_user_rule(rule))
        except Exception:
            # Belt-and-suspenders on top of convert_user_rule's own field
            # sanitizing: hand-edited or imported JSON can still hold a
            # shape neither of us anticipated, and one bad rule must never
            # stop the rest of the set -- let alone Xray itself -- from
            # working.
            continue
    return rules


def has_custom_routing(r: dict) -> bool:
    return bool(build_rules(r))


def direct_domains(rules: list[dict]) -> list[str]:
    """The ordered, de-duplicated "domain" entries of every direct rule in
    build_rules()'s output -- works in both simple and custom modes, since
    it reads the already-built Xray rules rather than the raw settings.
    Used to scope the domestic DNS server to only the sites that actually
    go direct.
    """
    seen: set[str] = set()
    out: list[str] = []
    for rule in rules:
        if rule.get("outboundTag") != "direct":
            continue
        for d in rule.get("domain") or []:
            if d not in seen:
                seen.add(d)
                out.append(d)
    return out


def all_possible_rules(r: dict) -> list[dict]:
    """Every rule any mode -- simple, or any saved set -- could produce.

    Used to validate a candidate geo data source before it's swapped in:
    only checking the currently-active mode would let someone switch to a
    different set later and immediately hit a geo category the new data
    never had.
    """
    rules = list(_simple_rules(r))
    for s in r.get("sets") or []:
        if not isinstance(s, dict):
            continue
        for rule in s.get("rules") or []:
            if not isinstance(rule, dict):
                continue
            try:
                rules.extend(convert_user_rule(rule))
            except Exception:
                continue
    return rules
