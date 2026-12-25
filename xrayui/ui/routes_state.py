"""What the Routes map draws, decided from what the app already knows.

Pure: no widget, no process, no file. `build()` takes the facts below -- the
connection state, the active profile, the lane records and their statuses,
the local proxies, the site routes, the routing settings, the netview
snapshot (when one was read) and the hotspot -- and returns one `MapState`.

The drawing order is fixed: blocked, external VPN, lanes, main, direct,
automatic, proxies. A line that is off keeps its place, so a state change never moves a
line. Inside one role the stored order is kept.

No number is invented: no ping known means no ping shown, and no device
count known means no count shown.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace

from ..core import localproxies, netview, sitepresets
from ..core import routing as routing_mod
from ..core import siteroutes as siteroutes_mod
from ..core.lanes import ovpnrun, wgconf
from ..core.lanes import plan as plan_mod
from ..core.lanes import store as store_mod
from ..core.profiles import Profile
from ..i18n import tr
from .routes_model import MapState, RouteLine
from .server_table import ServerUse
from .theme import WARN

# The drawing order. "proxy" is last and covers both the local proxy ports
# and the site routes.
ORDER = ("block", "external", "lane", "main", "direct", "auto", "proxy")

# The line colours the detail panel offers, in the order it offers them.
# A colour another line already holds is disabled there, with its owner's
# name. The design's own set, no hex of our own.
COLORS = ("purple", "pink", "indigo", "warn")
LINE_HEX = {"purple": "#bf5af2", "pink": "#ff375f", "indigo": "#5e5ce6", "warn": WARN}

# The fixed lines keep their colour and never take one away from a lane.
FIXED_COLORS = {"main": "accent", "direct": "muted", "block": "muted"}
# No swatch and no free colour is teal, so no line ever takes it from "auto".
AUTO_COLOR = "teal"


@dataclass
class Facts:
    """What the app knows, as one record. Every field has a safe default: an
    empty Facts is a machine with no tunnel, no lane, no proxy and no
    snapshot, and builds a first-run map."""

    connected: bool = False
    connecting: bool = False        # a connect or a reconnect is in flight
    dropped: bool = False           # the tunnel died and the guard holds it
    profile: Profile | None = None  # the connected profile, else the active one
    ping_ms: float | None = None    # the connected server's last delay, ms
    country: str = ""               # its exit country, ISO code
    # What the RUNNING tunnel carries, as the last connect or reconnect left
    # it: one (uid, switch, ranges) entry per saved lane, so a lane added,
    # dropped, switched or re-ranged is a change. None for a machine that
    # never connected, which has nothing to be behind.
    running_lanes: tuple[tuple[str, bool, tuple[str, ...]], ...] | None = None

    lanes: tuple[store_mod.LaneRecord, ...] = ()
    lane_states: dict[str, str] = field(default_factory=dict)  # uid -> state
    lane_reasons: dict[str, str] = field(default_factory=dict)  # uid -> why, in core's words
    # uid -> the tag its outbound carries in the running config, or "" when
    # the lane runs outside Xray (an OpenVPN lane's own device). A lane with
    # no entry here has no outbound of its own to measure.
    lane_tags: dict[str, str] = field(default_factory=dict)

    proxy_items: tuple[dict, ...] = ()   # the saved local proxy items
    site_items: tuple[dict, ...] = ()    # the saved site route items
    get_profile: Callable[[str], Profile | None] | None = None

    routing: dict = field(default_factory=dict)
    # The strict-mode settings (settings["strict"]), so the ticket drag can
    # ask whether a protected site must stay on the main server.
    strict: dict = field(default_factory=dict)
    # The planner's inputs, read off the UI thread by the caller so build()
    # stays pure: the machine's LAN subnets, the routes other VPNs own and
    # the server addresses that stay on the uplink.
    lan_subnets: tuple[str, ...] = ()
    foreign_routes: tuple[tuple[str, str], ...] = ()
    server_ips: tuple[str, ...] = ()

    # The automatic line: how many saved servers could be candidates, the
    # outbound tags the running balancer chooses among, and the chosen name.
    auto_count: int = 0
    auto_tags: tuple[str, ...] = ()
    auto_server: str = ""

    apps_off: bool = False   # the running connection leaves app rules out

    hotspot_on: bool = False
    hotspot_devices: int | None = None


def running_lanes_of(records) -> tuple[tuple[str, bool, tuple[str, ...]], ...]:
    """A snapshot of the saved lanes: (uid, switch, ranges) each. The window
    keeps one of these from the last connect or reconnect, and compares it
    with the store to know whether the running tunnel still carries what the
    user saved."""
    out = []
    for record in records:
        out.append((record.uid, bool(record.enabled), tuple(wants_of(record))))
    return tuple(out)


def lanes_differ(facts: Facts) -> bool:
    """True when the saved lanes are not what the running tunnel carries:
    another lane added or removed, another switch, or another range in one.
    Never true while nothing is connected -- there is nothing to apply to."""
    if facts.running_lanes is None or not facts.connected:
        return False
    if any(record.enabled and wants_of(record)
           and facts.lane_states.get(record.uid) == ovpnrun.NEEDS_RECONNECT
           for record in facts.lanes):
        return True  # it learned its ranges on this run: only the next one carries them
    return facts.running_lanes != running_lanes_of(facts.lanes)


# -- a line's own data -------------------------------------------------------


def wants_of(record: store_mod.LaneRecord) -> list[str]:
    """The ranges a lane runs. An OpenVPN lane has no .conf to parse: its own
    wants, else the ranges the server pushed and the lane learned.
    A WireGuard lane falls back to what its own .conf allows -- the same rule
    core/lanes/xraywg.py uses, so the map cannot show a range it will not
    carry."""
    if record.wants:
        return list(record.wants)
    if record.kind == "openvpn":
        return list(record.learned)
    text = str(record.profile.get("conf", "")) if isinstance(record.profile, dict) else ""
    if not text:
        return []
    conf = wgconf.parse(text, name=record.name)
    return [str(net) for peer in conf.peers for net in peer.allowed_ips]


def lane_state_of(facts: Facts, record: store_mod.LaneRecord) -> str:
    """A lane's own state. A record that is off is "off". An OpenVPN lane
    reports through core/lanes/ovpnrun.py, and the caller passes what it
    said; a WireGuard lane runs inside Xray, so it is up exactly while the
    connection is. A lane whose state nothing knows stays "off"."""
    if not record.enabled or facts.dropped:
        return "off"  # without Xray nothing reaches the lane either
    known = facts.lane_states.get(record.uid)
    if known in (ovpnrun.IDLE, ovpnrun.NEEDS_RECONNECT):
        return "off"  # nothing goes through it yet
    if known:
        return known
    if record.kind == "wireguard":
        return "up" if facts.connected else "off"
    return "off"


# What core/lanes says about a lane that is not up, and the sentence for it.
LANE_NOTES = {
    "the server refused the username or the password":
        "The server refused the username or the password.",
    "the TLS handshake with the server failed":
        "No secure connection to the server yet. Trying again.",
    "the OpenVPN binary is not there to run": "OpenVPN is not installed.",
}


def lane_note(facts: Facts, record: store_mod.LaneRecord) -> str:
    """Why an OpenVPN lane carries nothing, in one sentence, or ""."""
    if record.kind != "openvpn" or not record.enabled \
            or not facts.connected or facts.dropped:
        return ""
    state = facts.lane_states.get(record.uid)
    reason = facts.lane_reasons.get(record.uid, "")
    if state == ovpnrun.NEEDS_RECONNECT:
        if wants_of(record):
            return tr("The server sent its ranges. Reconnect to use them.")
        return tr("The server sent no ranges. Add the ones you need.")
    if reason in LANE_NOTES:
        return tr(LANE_NOTES[reason])
    if state == ovpnrun.RETRYING:
        return tr("The server does not answer. Trying again.")
    started = {uid for uid, on, _ranges in facts.running_lanes or () if on}
    if state == ovpnrun.IDLE and record.uid in started:
        return tr("It did not start. The Activity page says why.")
    return ""


# -- the lines ---------------------------------------------------------------


def _bare_domain(entry) -> str:
    """The matcher's own prefix is for Xray, not for reading."""
    return str(entry).removeprefix("domain:").removeprefix("full:")


def _app_names(item) -> list[str]:
    return [app["name"] for app in siteroutes_mod.apps_of(item)]


def apps_on(facts: Facts, key: str) -> list[dict]:
    """The apps one line carries, for its sheet. O(items)."""
    out: list[dict] = []
    for item in facts.site_items:
        if not isinstance(item, dict) or item.get("enabled", True) is False:
            continue
        target = item.get("target", "server")
        line = (f"sites:{item.get('profile_uid') or ''}" if target == "server"
                else target)
        if line == key:
            out.extend(siteroutes_mod.apps_of(item))
    return out


def _target_names(facts: Facts, target: str) -> list[str]:
    """The names the saved site items of one target carry: their hand-typed
    sites, apps and groups, translated."""
    out: list[str] = []
    for item in facts.site_items:
        if not isinstance(item, dict) or item.get("target") != target:
            continue
        if item.get("enabled", True) is False:
            continue
        out.extend(_bare_domain(d) for d in (item.get("domains") or []) if d)
        out.extend(_preset_names(item))
        out.extend(_app_names(item))
    return _unique(out)


def blocked_line(facts: Facts) -> RouteLine | None:
    """One line, only while the routing blocks anything. A user's own block
    rule counts too, not only the ads switch: the line is drawn whenever the
    block rules name something -- and so does a saved site item whose target
    is block."""
    groups = _target_names(facts, "block") + rule_groups(facts.routing, "block")
    if not groups:
        return None
    return RouteLine(
        key="block",
        role="block",
        name=tr("Blocked"),
        caption=summarise(groups),
        color="muted",
        state="up" if facts.connected else "off",
        full=" · ".join(groups),
    )


def external_lines(snapshot: netview.Snapshot | None) -> list[RouteLine]:
    """Another VPN's own tunnel, as the netview snapshot sees it: one line
    per foreign device that owns a route. Empty when no snapshot was read."""
    if snapshot is None:
        return []
    out: list[RouteLine] = []
    seen: set[str] = set()
    for route in snapshot.routes:
        if route.owner != "vpn" or route.blocked or route.iface in seen:
            continue
        seen.add(route.iface)
        out.append(RouteLine(
            key=f"vpn:{route.iface}",
            role="external",
            name=route.iface,
            caption=route.dest,
            color="muted",
            state="up",
            full=f"{route.iface} · {route.dest}",
        ))
    return out


def lane_lines(facts: Facts) -> list[RouteLine]:
    """One line per saved lane, in the stored order. An off lane keeps its
    place and reads "off"; it is never dropped."""
    out: list[RouteLine] = []
    for record in facts.lanes:
        state = lane_state_of(facts, record)
        ranges = wants_of(record)
        out.append(RouteLine(
            key=f"lane:{record.uid}",
            role="lane",
            name=record.name or record.uid,
            caption=summarise(ranges),
            detail=tr("OpenVPN") if record.kind == "openvpn" else tr("WireGuard"),
            color=record.color or "",
            country="",
            state=state,
            full=" · ".join(ranges) if ranges else (record.name or record.uid),
            note=lane_note(facts, record),
        ))
    return out


def main_line(facts: Facts) -> RouteLine:
    """The main tunnel: the server every app that is not routed elsewhere
    goes through."""
    profile = facts.profile
    name = (profile.name if profile is not None else "") or tr("Main server")
    if facts.dropped:
        state, caption, detail = "failed", "", tr("Dropped")
    elif facts.connecting:
        state, caption, detail = "connecting", "", tr("Connecting…")
    elif facts.connected:
        state = "up"
        caption = tr("All other traffic")
        # No ping known means no ping shown, never a guessed one.
        detail = f"{round(facts.ping_ms)} ms" if facts.ping_ms is not None else ""
    else:
        state, caption, detail = "off", "", ""
    return RouteLine(
        key="main",
        role="main",
        name=name,
        caption=caption,
        detail=detail,
        color="accent",
        country=facts.country,
        state=state,
        full=name,
    )


def direct_line(facts: Facts) -> RouteLine:
    """Everything that leaves without the tunnel, and what sends it there.
    The wording comes from the routing rules themselves, never from a second
    set of guesses -- plus the saved site items whose target is direct."""
    groups = _target_names(facts, "direct") + rule_groups(facts.routing, "direct")
    return RouteLine(
        key="direct",
        role="direct",
        name=tr("Direct"),
        caption=summarise(groups),
        detail=tr("Your own IP"),
        color="muted",
        state="up" if facts.connected else "off",
        full=" · ".join(groups),
    )


def auto_line(facts: Facts) -> RouteLine | None:
    """The automatic line, while two servers could carry it or a saved item
    asks for it. O(items)."""
    saved = any(isinstance(item, dict) and item.get("target") == "auto"
                for item in facts.site_items)
    if not saved and facts.auto_count < 2:
        return None
    groups = _target_names(facts, "auto")
    if not facts.connected:
        detail = tr("Picks when you connect")
    elif facts.auto_server:
        detail = tr("Now on {server}", server=facts.auto_server)
    else:
        detail = ""
    caption = summarise(groups) or tr("Always the best server")
    return RouteLine(
        key="auto",
        role="auto",
        name=tr("Automatic"),
        caption=caption,
        detail=detail,
        color=AUTO_COLOR,
        state="up" if facts.connected else "off",
        full=" · ".join(groups) or caption,
    )


def proxy_lines(facts: Facts) -> list[RouteLine]:
    """One line per saved local proxy port, in the stored order. The port is
    the whole point of the line, so it is shown and never hidden."""
    out: list[RouteLine] = []
    for index, item in enumerate(facts.proxy_items):
        if not isinstance(item, dict):
            continue
        port = item.get("port")
        uid = item.get("profile_uid") or ""
        if not isinstance(port, int) or isinstance(port, bool):
            continue
        profile = facts.get_profile(uid) if facts.get_profile is not None else None
        name = (profile.name if profile is not None else "") or uid or str(port)
        url = localproxies.socks_url(port)
        out.append(RouteLine(
            key=f"proxy:{port}",
            role="proxy",
            name=name,
            caption=url,
            detail=localproxies.http_url(port),
            color=COLORS[index % len(COLORS)],
            country="",
            state="up" if facts.connected and item.get("enabled", True) is not False else "off",
            full=f"{name} · {url}",
        ))
    return out


def _preset_names(item) -> list[str]:
    """The translated names of one item's groups, in the stored order."""
    keys = item.get("presets")
    if not isinstance(keys, list):
        return []
    return [tr(preset.name) for key in keys
            if isinstance(key, str)
            for preset in (sitepresets.get(key),) if preset is not None]


def site_lines(facts: Facts) -> list[RouteLine]:
    """One line per saved site route, in the stored order. A route whose
    server was deleted keeps its line: its sites still go nowhere, and
    dropping it would hide that. A direct/block/auto item has no server line:
    its names join the Direct, Blocked or Automatic line instead."""
    out: list[RouteLine] = []
    for index, item in enumerate(facts.site_items):
        if not isinstance(item, dict):
            continue
        domains = [_bare_domain(d) for d in (item.get("domains") or []) if d]
        groups = _preset_names(item)
        apps = _app_names(item)
        if not (domains or groups or apps):
            continue
        uid = item.get("profile_uid") or ""
        profile = facts.get_profile(uid) if facts.get_profile is not None else None
        if item.get("target") in ("direct", "block", "auto"):
            continue  # no server of its own: its shared line carries it
        name = (profile.name if profile is not None else "") or uid or tr("Nowhere")
        shown = groups + apps + domains
        out.append(RouteLine(
            key=f"sites:{uid or ','.join(shown)}",
            role="proxy",
            name=name,
            caption=summarise(shown),
            color=COLORS[(index + 2) % len(COLORS)],
            state="up" if facts.connected and item.get("enabled", True) is not False else "off",
            full=f"{name} · {', '.join(shown)}",
        ))
    return out


def server_uses(proxy_items, site_items) -> dict[str, ServerUse]:
    """What each server carries besides the main tunnel, by uid, in the colour
    its line has on the map. One that is switched off carries nothing. A
    direct/block item has no server, so its groups count for nobody; a group
    counts as one thing, like one site of the badge's count."""
    uses: dict[str, ServerUse] = {}
    for index, item in enumerate(proxy_items):
        if not isinstance(item, dict) or item.get("enabled", True) is False:
            continue
        uid, port = item.get("profile_uid"), item.get("port")
        if uid and isinstance(port, int) and not isinstance(port, bool) and uid not in uses:
            uses[uid] = ServerUse(port=port, color=LINE_HEX[COLORS[index % len(COLORS)]])
    for index, item in enumerate(site_items):
        if not isinstance(item, dict) or item.get("enabled", True) is False:
            continue
        if item.get("target") in ("direct", "block", "auto"):
            continue
        uid = item.get("profile_uid")
        count = len([d for d in item.get("domains") or [] if d])
        count += len(_preset_keys_of(item))
        apps = item.get("apps")
        apps = len(apps) if isinstance(apps, list) else 0
        if not uid or not (count or apps):
            continue
        old = uses.get(uid, ServerUse(color=LINE_HEX[COLORS[(index + 2) % len(COLORS)]]))
        uses[uid] = replace(old, sites=old.sites + count, apps=old.apps + apps)
    return uses


def _preset_keys_of(item) -> list:
    """The group keys one item lists, as strings, in order."""
    keys = item.get("presets")
    return [k for k in keys if isinstance(k, str)] if isinstance(keys, list) else []


# -- one line's speed --------------------------------------------------------


def lane_tag_of(facts: Facts, record: store_mod.LaneRecord) -> str:
    """The tag a lane's own outbound carries in the running config, or "" when
    it has none: an OpenVPN lane is carried by its own device and Xray has no
    outbound to count. A lane the window said nothing about is measured from
    the one it can only have, `lane-<uid>`."""
    given = facts.lane_tags.get(record.uid)
    if given is not None:
        return given
    return f"lane-{record.uid}"


def line_rates(facts: Facts,
               lines: Iterable[RouteLine],
               rates: dict[str, float]) -> dict[str, float | None]:
    """One line's Mbit/s, or None when the line is not carried by Xray.

    A line is read through the outbound tags it really owns: "main" the
    tunnel's `proxy`, "direct" the `direct` one, "block" nothing (its bytes
    end at the block and never reach an outbound), a site line its
    `sites-<uid>`, a local proxy its `local-<uid>`, a lane its own tag, a
    foreign VPN nothing at all.

    Two tags on one line are added, and a tag two lines both name -- the
    running server's own `proxy`, which the main line also reads -- goes to
    the line that really owns it, the one that names that server, and the
    other reads None rather than the same number twice.

    "auto" reads the candidates' tags that no other line owns.

    A tag Xray reported no speed for (its outbound is not in the counters)
    leaves its line at None too: no reading is not a zero.

    *rates* is `core.flowstats.Rates.update()`'s answer: tag -> Mbit/s.
    """
    owners: dict[str, str] = {}
    for line in lines:
        for tag in _own_tags(facts, line):
            # A line that carries its own outbound owns that tag for good.
            owners.setdefault(tag, line.key)
    for line in lines:
        for tag in _tags_of(facts, line):
            # Only what no line owns is up for grabs, and the first line to
            # name it takes it.
            owners.setdefault(tag, line.key)
    out: dict[str, float | None] = {}
    for line in lines:
        mine = [tag for tag in _tags_of(facts, line)
                if owners.get(tag) == line.key and tag in rates]
        # A line Xray does not carry at all (a foreign VPN, the Blocked one)
        # has an unknown speed: never a zero, never a number of another's.
        out[line.key] = sum(rates[tag] for tag in mine) if mine else None
    return out


def _own_tags(facts: Facts, line: RouteLine) -> list[str]:
    """The tags one line carries under its own name alone: its server's own
    outbound. "main" does not own the tunnel's tag -- the site and local-proxy
    lines that share the running server do, and they are the ones the number
    belongs to."""
    if line.key.startswith("sites:"):
        return _site_tags(facts, line)
    if line.key.startswith("proxy:"):
        return _proxy_tags(facts, line)
    if line.key.startswith("lane:"):
        return _lane_tags(facts, line)
    return []


def _site_tags(facts: Facts, line: RouteLine) -> list[str]:
    uid = line.key[len("sites:"):]
    profile = _profile_of(facts, uid)
    return [] if profile is None else [siteroutes_mod.outbound_tag(profile)]


def _proxy_tags(facts: Facts, line: RouteLine) -> list[str]:
    item = next((item for item in facts.proxy_items
                 if isinstance(item, dict)
                 and item.get("port") == _int_after(line.key, "proxy:")), None)
    profile = _profile_of(facts, str((item or {}).get("profile_uid") or ""))
    return [] if profile is None else [localproxies.outbound_tag(profile)]


def _lane_tags(facts: Facts, line: RouteLine) -> list[str]:
    record = next((record for record in facts.lanes
                   if record.uid == line.key[len("lane:"):]), None)
    if record is None:
        return []
    tag = lane_tag_of(facts, record)
    return [tag] if tag else []


def _profile_of(facts: Facts, uid: str) -> Profile | None:
    """The saved profile of *uid*, or None when the facts name no server for
    it or hold none."""
    if not uid or facts.get_profile is None:
        return None
    return facts.get_profile(uid)


def _tags_of(facts: Facts, line: RouteLine) -> list[str]:
    """Every outbound tag one line's traffic goes through. Empty when the
    line is not carried by Xray: "block", a foreign VPN, a line whose server
    is gone."""
    if line.key == "main":
        return ["proxy"]
    if line.key == "direct":
        return ["direct"]
    if line.key == "auto":
        return list(facts.auto_tags)
    return _own_tags(facts, line)


def _int_after(text: str, prefix: str) -> int:
    """The number in a "proxy:<port>" key, or -1 when there is none."""
    try:
        return int(text[len(prefix):])
    except ValueError:
        return -1


# -- naming the rules --------------------------------------------------------


def rule_groups(routing_cfg: dict, tag: str) -> list[str]:
    """Every entry of one outbound's rules, as names a person reads."""
    out: list[str] = []
    for rule in routing_mod.build_rules(routing_cfg):
        if rule.get("outboundTag") != tag:
            continue
        for entry in (rule.get("domain") or []) + (rule.get("ip") or []):
            out.append(_name_of(str(entry)))
    return _unique(out)


# A geosite/geosite name the app knows, and the word for it. Anything else
# is kept as it is: a name the user typed is theirs, not ours to invent.
_KNOWN_NAMES = {
    "geosite:private": "Your local network",
    "geoip:private": "Your local network",
    "geosite:category-ir": "Iranian sites",
    "geoip:ir": "Iranian addresses",
    "geosite:category-ru": "Russian sites",
    "geoip:ru": "Russian addresses",
    "geosite:category-cn": "Chinese sites",
    "geoip:cn": "Chinese addresses",
    "geosite:category-ads-all": "Ads and trackers",
}


def _name_of(entry: str) -> str:
    """A rule entry as a name. `domain:`, `ip:` and the rest are Xray's own
    matcher prefixes and mean nothing to a user; a geosite name we know
    becomes a word."""
    for prefix in ("domain:", "ip:", "regexp:", "keyword:"):
        if entry.startswith(prefix):
            return entry[len(prefix):]
    return tr(_KNOWN_NAMES.get(entry, entry))


def _unique(items: list[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        text = item.strip()
        if text and text not in out:
            out.append(text)
    return out


def summarise(groups: list[str], shown: int = 3) -> str:
    """At most *shown* names, then how many more there are."""
    if len(groups) <= shown:
        return ", ".join(groups)
    return tr("{shown} and {more} more",
              shown=", ".join(groups[:shown]), more=len(groups) - shown)


# -- the whole map -----------------------------------------------------------


def build(facts: Facts, snapshot: netview.Snapshot | None = None) -> MapState:
    """One MapState from what the app knows.

    *snapshot* is a core.netview.Snapshot the caller read off the UI thread,
    or None when none was read; it only supplies the external VPN lines.
    """
    if _phase(facts) == "first_run":
        # Nothing to draw but the three import paths: no line is a real exit
        # yet, so the map draws none and the page offers the imports.
        return MapState(phase="first_run", lines=(),
                        hotspot_on=facts.hotspot_on,
                        hotspot_detail=_hotspot_detail(facts))
    lines: list[RouteLine] = []
    blocked = blocked_line(facts)
    if blocked is not None:
        lines.append(blocked)
    lines.extend(external_lines(snapshot))
    lines.extend(lane_lines(facts))
    lines.append(main_line(facts))
    lines.append(direct_line(facts))
    automatic = auto_line(facts)
    if automatic is not None:
        lines.append(automatic)
    lines.extend(proxy_lines(facts))
    lines.extend(site_lines(facts))
    # The order above, kept inside each role: a line never changes place
    # because its state changed, and two lines of one role keep their own
    # stored order (the sort is stable).
    rank = {role: i for i, role in enumerate(ORDER)}
    lines.sort(key=lambda line: rank.get(line.role, len(rank)))

    return MapState(phase=_phase(facts), lines=tuple(lines),
                    hotspot_on=facts.hotspot_on,
                    hotspot_detail=_hotspot_detail(facts))


def _phase(facts: Facts) -> str:
    """One of the five phases the map knows. A first run is nothing at all:
    no tunnel, no lane, no local proxy -- exactly the three import options."""
    if not facts.connected and not facts.connecting and facts.profile is None \
            and not facts.lanes and not facts.proxy_items and not facts.site_items:
        return "first_run"
    if facts.connecting and not facts.connected:
        return "connecting"
    if facts.dropped:
        return "broken"
    if facts.connected:
        return "connected"
    return "off"


def _hotspot_detail(facts: Facts) -> str:
    """The device count only when something knows it: never invented."""
    if facts.hotspot_devices is None:
        return ""
    return tr("{n} devices", n=facts.hotspot_devices)


def lane_plan(facts: Facts) -> plan_mod.Plan:
    """The planner over the same lanes the map draws, so a range conflict in
    the detail panel comes from core/lanes/plan.py and not from a second set
    of rules. Only the lanes that are on are planned: an off lane carries
    nothing, so it cannot claim a range."""
    lanes = [plan_mod.Lane(uid=record.uid, kind=record.kind, name=record.name,
                           wants=wants_of(record), mode=record.mode,
                           priority=record.priority, allow_lan=record.allow_lan,
                           server_ip=record.server_ip)
             for record in facts.lanes if record.enabled]
    foreign = [plan_mod.ForeignRoute(prefix=prefix, device=device)
               for prefix, device in facts.foreign_routes]
    return plan_mod.plan(lanes, lan_subnets=list(facts.lan_subnets),
                         foreign_routes=foreign, server_ips=list(facts.server_ips))


def colour_owners(facts: Facts, snapshot: netview.Snapshot | None = None,
                  ) -> dict[str, str]:
    """{colour: the name of the line that already holds it}. The panel
    disables such a swatch and shows this name, so two lanes cannot quietly
    share a colour. A line that holds its colour because it is fixed (main
    is always blue) owns nothing: it never chose one, and taking a colour
    away from a lane it did not ask for would be a rule of ours."""
    state = build(facts, snapshot)
    out: dict[str, str] = {}
    for line in state.lines:
        if not line.color or FIXED_COLORS.get(line.key) == line.color:
            continue
        out.setdefault(line.color, line.name)
    return out


def colour_of_key(facts: Facts, snapshot: netview.Snapshot | None,
                  key: str) -> str:
    """The colour one line holds today, so the panel can mark it pressed."""
    state = build(facts, snapshot)
    line = next((item for item in state.lines if item.key == key), None)
    return line.color if line is not None else ""
