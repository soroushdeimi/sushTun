"""Central app settings persisted to settings.json (deep-merged with defaults)."""
from __future__ import annotations

import copy
import json
import logging
import os
import time
from collections.abc import Callable

from .. import paths
from . import fsio

LOG_LEVELS = ("debug", "info", "warning", "error", "none")

logger = logging.getLogger(__name__)

# A settings.json the loader could not use is kept under this name instead of
# being deleted, and the previous good one comes back from .bak.
CORRUPT_SUFFIX = ".corrupt"
BACKUP_SUFFIX = ".bak"

# Reading the file can fail for a reason that is not corruption -- an
# unelevated launch with no read permission, or a Windows sharing violation
# while another process has it open. Try again briefly before giving up.
_READ_ATTEMPTS = 3
_READ_DELAY = 0.05

# What load() found last time, for load_problem(); "" means nothing did.
_problem = ""

# Bump when DEFAULTS' shape changes, and add a migration below so an old
# settings.json keeps loading instead of silently losing data to _merge.
SCHEMA_VERSION = 1

DEFAULTS: dict = {
    "schema_version": SCHEMA_VERSION,
    "language": "en",
    "tour_seen": False,
    # The ticket strip's one-line first-use hint: shown until the first pick
    # or its close button, then remembered. See ui/main_window.py.
    "site_hint_seen": False,
    "ping_target": "1.1.1.1",
    "sample_seconds": 5,
    "log_level": "warning",
    "tun_mtu": 1420,
    # Empty means "inherit the template", so an untouched install renders the
    # bundled config verbatim. See core/dns.py.
    # `hosts` is a list of "domain = address" lines, not a map: _merge treats a
    # dict as a schema and filters saved keys against it, so a map default of {}
    # would silently discard every entry. Lists are replaced wholesale.
    "dns": {
        "servers": [],
        "query_strategy": "",
        "hosts": [],
        # New keys below: all opt-in, so an untouched install renders exactly
        # what it always has. No migration needed -- see dns.build_dns_and_rules.
        "domestic_servers": [],
        "remote_via_tunnel": False,
        "parallel_query": False,
        "serve_stale": False,
        "raw_override": "",
        # Company / internal networks: `domain = DNS server IP` lines (dns.py).
        "internal": [],
        # Resolve direct domains through system DNS when domestic_servers is empty.
        "bypass_use_system_dns": False,
    },
    "routing": {
        # The flat toggles below are "Simple" mode -- unreshaped, so no
        # migration is needed for them. "mode" is either "simple" or a
        # sets[i]["id"]; an id that no longer exists falls back to simple
        # (routing.build_rules never raises on a bad/missing mode).
        "low_usage": False,
        "block_ads": True,
        "direct_iran": True,
        "direct_russia": False,
        "direct_china": False,
        "direct_private": True,
        "bypass_domains": [],
        "bypass_ips": [],
        "proxy_domains": [],
        "mode": "simple",
        "domain_strategy": "IPIfNonMatch",
        # Each set: {id, name, domain_strategy, rules: [rule, ...]}. Each
        # rule: {remarks, enabled, outbound: proxy|direct|block, domain: [],
        # ip: [], port: "", network: "", protocol: [], process: []}. A list,
        # not a dict, so _merge replaces it wholesale like dns.hosts already
        # does -- routing.convert_user_rule sanitizes every field on its own
        # since nothing here validates the set's shape.
        "sets": [],
    },
    "gateway": {
        "enabled": False,
        "start_hotspot": True,
        # Linux hotspot. The password is generated on first use and kept, so a
        # phone that joined once rejoins on its own.
        "ssid": "sushTun",
        "password": "",
        # Linux hotspot options (Settings → Hotspot). These defaults start the
        # hotspot exactly as before: WPA2-AES, the uplink's band, visible.
        "security": "wpa2",
        "band": "auto",
        "hidden": False,
        "isolation": False,
        # Windows: Settings → Hotspot changes to push into Windows' own Mobile
        # hotspot. Set only when the user edits the page; cleared once applied,
        # so Windows' own settings stay the truth otherwise.
        "apply_on_windows": False,
        # What the devices on the hotspot may reach (core/hotspot_guard.py).
        # Off by default: an untouched install installs no rules at all.
        # `ranges` and `ports` are lines ("192.0.2.0/24", "25", "6881-6889",
        # "443/udp"), `domains` are site names, `devices` are {"mac", "name"}.
        "guard": {"enabled": False, "block_lan": True, "ranges": [], "ports": [],
                  "domains": [], "devices": []},
    },
    "alerts": {
        "data_percent": 10,
        "data_gb": 1.0,
        "expiry_days": 3,
        "auto_refresh_hours": 6,
    },
    # Leak check (core/leakcheck.py). Off by default: an untouched install
    # never runs the probe and renders exactly what it always has. `notify`
    # only controls whether a finding also pushes an OS notification; the
    # in-app status is shown whenever `enabled` is on.
    "leakcheck": {
        "enabled": False,
        "notify": True,
        "interval_s": 120,
    },
    "speedtest": {
        "download_url": "https://speed.cloudflare.com/__down?bytes=25000000",
        "url": "https://www.google.com/generate_204",
        "timeout_s": 10,
        "batch_size": 50,
        # "warm": two requests on one connection, the smaller wins (what
        # v2rayN reports); "cold": a single request on a fresh connection.
        "mode": "warm",
    },
    "geo": {
        # Matches the source scripts/fetch_deps.py bundles.
        "source": "Loyalsoldier",
        "auto_update_hours": 0,  # 0 = off
        "last_update": 0,  # epoch seconds; 0 = never
    },
    # Advanced Xray core options (Phase 5). All opt-in -- see core/coreopts.py.
    # With every value at its default, coreopts' apply_* functions are all
    # no-ops, so an untouched install renders exactly what it always has.
    "core": {
        "fragment": {
            "enabled": False, "packets": "tlshello",
            "length": "100-200", "interval": "10-20", "max_split": 0,
        },
        "mux": {
            "enabled": False, "concurrency": 8,
            "xudp_concurrency": 16, "xudp_proxy_udp443": "reject",
        },
        "sniffing": {"enabled": True, "route_only": False},
        "socks_port": 10808,
        "allow_lan": False,
        "lan_user": "",
        "lan_pass": "",
        "default_fp": "",
        # TCP socket options for the proxy connection. All off: an untouched
        # install renders exactly what it always has (see coreopts.apply_sockopt).
        "sockopt": {"tcp_fast_open": False, "tcp_mptcp": False, "tcp_congestion": ""},
        # Junk UDP packets before a Hysteria2 handshake. Off: see coreopts.apply_udp_noise.
        "udp_noise": {"enabled": False, "length": "10-20", "delay": "10-16"},
    },
    # Multi-exit SOCKS port (core/exits.py). Off: nothing is rendered for it.
    # items is a list of {"user", "profile_uid"}: a list, not a map, so _merge
    # keeps it whole (see dns.hosts).
    "exits": {"enabled": False, "port": 10809, "password": "", "items": []},
    # Port forwards (core/forwards.py): a list of {"port", "target": "host:port",
    # "via": "proxy"|"direct", "network"}. Empty: nothing is rendered for it.
    "forwards": [],
    # Local proxy ports (core/localproxies.py): a list of {"port",
    # "profile_uid", "enabled"}. Empty: nothing is rendered for it.
    "local_proxies": [],
    # Site routes (core/siteroutes.py): a list of {"profile_uid", "domains": [],
    # "enabled"}. Empty: nothing is rendered for it.
    "site_routes": [],
    # Places (core/places.py): a list of {"id", "name", "kind", "networks",
    # "profile_uid", "auto_connect", "killswitch", "firewall"}. Empty by
    # default, and `places_enabled` off, so an untouched install behaves
    # exactly as before. Both are lists/scalars, so _merge replaces them.
    "places": [],
    "places_enabled": False,
    # Serverless entry (core/serverless.py). Off: nothing is rendered for it.
    "serverless": {"enabled": False, "skip_only_warning": False},
    # Cloudflare WARP behind the server (core/warp.py); the account is warp.json.
    "warp": {"enabled": False},
    # Kill switch: when on, a connect also installs blackhole routes that are
    # less preferred than the tunnel routes, so the moment the tunnel routes
    # vanish (Xray dies, the app crashes) traffic is dropped instead of
    # leaking to the physical default route. Off: identical behaviour to
    # before — no extra routes at all.
    "killswitch": {"enabled": False},
    # Healing (core/health.py). `enabled` watches the tunnel every 20 s and
    # reconnects it by itself when it dies; `failover` then switches to the
    # fastest server with a measured result after two failed reconnects in a
    # row to the same one. Off: nothing is probed and no server is changed.
    "selfheal": {"enabled": True, "failover": False},
    # The tunnel carries IPv4 only, so IPv6 would leave in the clear while
    # connected. Read when the connection is made: applies on the next one.
    "ipv6": {"block": True},
    # Strict mode (core/strict.py). Off by default: an untouched install
    # renders the same config and runs the same commands as before. `domains`
    # is a list (replaced wholesale by _merge, like dns.hosts); the curated AI
    # list lives in core/strict.py, not here.
    "strict": {"enabled": False, "ai_protect": True, "no_direct": False, "domains": []},
    # OS firewall lockdown (core/firewall.py). Off: no firewall rules are
    # installed, so an untouched install behaves exactly as before. When on,
    # the OS drops any outbound packet not on the tunnel, to a proxy server,
    # to a DNS resolver, to loopback, or (allow_lan) to the LAN/link-local.
    "firewall": {"enabled": False, "allow_lan": True, "capture_system": False, "ai_lock": False},
    "startup": {
        "start_on_login": False,
        "start_minimized": False,
        "auto_connect": False,
    },
    # macOS password-free helper (core/macos_helper.py). Once the user has
    # been asked "skip the password next time?" (and answered No/Later), the
    # offer is never repeated. macOS installed apps only; a no-op elsewhere.
    "helper_offer_seen": False,
    "helper_update_seen": "",  # the version whose helper update was offered
    "updates": {
        "check": True,
        "last_check": 0,  # epoch seconds; 0 = never
        "notified_version": "",  # the last version a tray message was shown for
    },
}


def _stamp_v1(data: dict) -> dict:
    # No shape change yet: schema_version itself is the only thing being
    # introduced. Later migrations reshape a specific key the way this one
    # only stamps the version.
    data["schema_version"] = 1
    return data


# Ordered (target_version, migration) pairs, applied in sequence starting
# from the saved file's schema_version (0 for a file with no such key).
_MIGRATIONS: list[tuple[int, Callable[[dict], dict]]] = [
    (1, _stamp_v1),
]


def _migrate(data: dict) -> dict:
    version = data.get("schema_version", 0)
    if isinstance(version, bool) or not isinstance(version, int):
        version = 0  # hand-edited or corrupt: run every migration from the start
    for target, migrate in _MIGRATIONS:
        if version < target:
            data = migrate(data)
            version = target
    return data


def _merge(base: dict, over: dict) -> dict:
    """Overlay saved values on the defaults, dropping keys we no longer define."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k not in out:
            continue  # stale key from an older version
        if isinstance(out[k], dict):
            # A saved container of the wrong shape (routing/dns/... are always
            # read as dicts) keeps the default rather than replacing it: every
            # consumer of these keys calls .get() on them, so anything else
            # would crash the connect on a hand-edited or corrupt file.
            if isinstance(v, dict):
                out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _path():
    return paths.base_dir() / "settings.json"


def _read(p) -> str:
    """The file's text, retried: a PermissionError from an unelevated launch or
    a Windows sharing violation is not corruption, so the caller must not move
    the file aside for it -- but it may be worth one more read."""
    last: OSError | None = None
    for attempt in range(_READ_ATTEMPTS):
        try:
            return p.read_text(encoding="utf-8")
        except OSError as exc:
            last = exc
            if attempt < _READ_ATTEMPTS - 1:
                time.sleep(_READ_DELAY)
    raise last


def _load_json(p):
    """(raw, unreadable): the parsed JSON object at `p`, or None when it is
    missing, invalid JSON, or valid JSON that is not an object. `unreadable`
    says the file could not be read at all, which is not corruption."""
    try:
        text = _read(p)
    except OSError:
        return None, True
    try:
        raw = json.loads(text)
    except ValueError:
        return None, False
    # A file that parses but isn't an object (corruption, or something else
    # wrote to the path) is as unusable as invalid JSON; _migrate/_merge both
    # assume a dict and would raise AttributeError on anything else, which
    # would stop the app from starting at all.
    return (raw if isinstance(raw, dict) else None), False


def _merge_and_clean(raw: dict) -> dict:
    merged = _merge(DEFAULTS, _migrate(raw))
    if merged.get("language") not in ("en", "fa"):
        merged["language"] = "en"
    return merged


def load() -> dict:
    global _problem
    p = _path()
    if not p.exists():
        # Nothing to recover and nothing wrong: a first run has no file yet.
        _problem = ""
        return copy.deepcopy(DEFAULTS)
    raw, unreadable = _load_json(p)
    if raw is not None:
        return _merge_and_clean(raw)
    # Either invalid JSON or a file that refused to be read. A truncated one is
    # kept under the corrupt name (so nothing overwrites it) and the last good
    # copy comes back; an unreadable one keeps its name, since a
    # PermissionError says nothing about its contents.
    _problem = "settings.json could not be read"
    if not unreadable:
        try:
            os.replace(p, p.with_name(p.name + CORRUPT_SUFFIX))
        except OSError:
            pass
    backup = p.with_name(p.name + BACKUP_SUFFIX)
    raw, _ = _load_json(backup)
    if raw is not None:
        _problem += ", so the previous copy was used instead"
        logger.warning("settings: %s is not a valid settings file, using %s", p, backup.name)
        # Put it back, or the next load() would find no settings.json and
        # return the defaults -- and a protection turned on there, such as the
        # kill switch, would be off again on every connect.
        try:
            fsio.write_private(p, json.dumps(raw, indent=2, ensure_ascii=False))
        except OSError:
            pass
        return _merge_and_clean(raw)
    _problem += ", and there was no previous copy either, so the defaults are in use"
    logger.warning("settings: %s is not a valid settings file and there is no backup", p)
    return copy.deepcopy(DEFAULTS)


def load_problem() -> str:
    """What load() did about a bad file; "" while there is nothing to say.

    Cleared by save() and by a load() that finds no file at all; a good load
    leaves it, since load() runs on every connect and the UI shows the message
    after the load that produced it, not after the next one."""
    return _problem


def _ai_lock_of(data: dict) -> bool:
    firewall = data.get("firewall")
    return bool(isinstance(firewall, dict) and firewall.get("ai_lock"))


def save(data: dict, *, ai_lock: bool | None = None) -> None:
    """Write the settings. The AI lock's switch belongs to core/ai_lock.py, which
    passes `ai_lock`: any other caller keeps what the file says, because the
    window's own copy is older and would switch the lock over behind its rules."""
    global _problem
    p = _path()
    # Keep the copy being replaced, so the next truncated write can recover.
    current, _ = _load_json(p)
    if ai_lock is None:
        ai_lock = _ai_lock_of(current if current is not None else data)
    if _ai_lock_of(data) != ai_lock:
        data = {**data, "firewall": {**(data.get("firewall") or {}), "ai_lock": ai_lock}}
    if current is not None:
        fsio.write_private(p.with_name(p.name + BACKUP_SUFFIX),
                           json.dumps(current, indent=2, ensure_ascii=False))
    fsio.write_private(p, json.dumps(data, indent=2, ensure_ascii=False))
    _problem = ""
