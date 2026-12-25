"""i18n coverage: every literal tr() call in ui/*.py has a Persian entry
with matching placeholders, and no fa key sits there unused.

Some tr() call sites pass a variable, not a literal (a value+template
pair from core.dns, one of core.autostart.is_supported()'s reasons,
one of core.connection's on_step strings, one of core.alerts.Alert's
templates) -- the AST scan below can never "see" those as used, so
each such key is verified against its actual small, fixed source
instead, and allow-listed for the unused-key check.
"""
from __future__ import annotations

import ast
import string
from pathlib import Path

from xrayui import i18n_fa
from xrayui.core import alerts as alerts_mod
from xrayui.core import apps as apps_mod
from xrayui.core import autoroute as autoroute_mod
from xrayui.core import dns as dns_mod
from xrayui.core import leakcheck as leakcheck_mod
from xrayui.core import sitepresets as sitepresets_mod
from xrayui.core.subscription import Subscription, Usage
from xrayui.ui import doctor_dialog as doctor_dialog_mod
from xrayui.ui import places_dialog as places_dialog_mod
from xrayui.ui import route_map
from xrayui.ui import routes_panel as routes_panel_mod
from xrayui.ui import routes_state as routes_state_mod

_KIND_WORDS = routes_panel_mod._KIND_WORDS
_PAGE_NAMES = routes_panel_mod._PAGE_NAMES
_ANOTHER_PROGRAM = routes_panel_mod._ANOTHER_PROGRAM
_SWATCH_WORDS = routes_panel_mod._SWATCH_WORDS

UI_DIR = Path(__file__).resolve().parent.parent / "xrayui" / "ui"


def _placeholder_names(template: str) -> set[str]:
    names = set()
    for _, field_name, _, _ in string.Formatter().parse(template):
        if field_name:
            names.add(field_name)
    return names


def _ui_py_files() -> list[Path]:
    """UI modules plus the Qt-free chain, serverless and WARP checks' translated diagnostics."""
    return sorted([*UI_DIR.glob("*.py"), *(UI_DIR / "pages").glob("*.py"),
                   UI_DIR.parent / "core" / "chains.py",
                   UI_DIR.parent / "core" / "connection.py",
                   UI_DIR.parent / "core" / "serverless.py",
                   UI_DIR.parent / "core" / "warp.py"])


def _tr_literal_calls() -> list[tuple[str, set[str], str, int]]:
    """(text, keyword-arg names, filename, lineno) for every tr("literal", ...)
    call across xrayui/ui/*.py (pages/ included)."""
    found = []
    for path in _ui_py_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "tr" and node.args):
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                params = {kw.arg for kw in node.keywords if kw.arg}
                found.append((first.value, params, path.name, node.lineno))
    return found


_LITERAL_CALLS = _tr_literal_calls()

# core.dns's server_reason()/domestic_reason()/raw_override_issue_reasons()
# all return (value, template) pairs from this same fixed set of templates
# (see core/dns.py) -- ui/dns_dialog.py._save() calls tr(template, value=...).
_DNS_REASON_KEYS = {
    dns_mod.REASON_SPACES,
    dns_mod.REASON_NO_HOST,
    dns_mod.REASON_PORT_SCHEME,
    dns_mod.REASON_UNRECOGNIZED,
    dns_mod.REASON_INVALID_PORT,
    dns_mod.REASON_USE_RESOLVER_IP,
    *dns_mod._REASON_REFUSED.values(),
}

# core.autostart.is_supported()'s exact reason strings (core/autostart.py),
# reached via ui/dialogs.py's tr(autostart_reason).
_AUTOSTART_REASON_KEYS = {
    "Not supported on macOS yet.",
    "Install the .deb package to start sushTun at login.",
    "Can't tell which user to start sushTun for.",
}

# core.connection's on_step callback (core/connection.py's self._log(...)
# calls) emits these as fixed, non-interpolated strings -- reached via
# ui/main_window.py._on_step()'s tr(msg). Every *other* on_step message
# embeds live data (an interface name, an exception) and is intentionally
# left out: tr() falls back to English for those, exactly as designed.
_ON_STEP_KEYS = {
    "Experimental platform (Linux) — network backend is unverified.",
    "Detecting active interface...",
    "Backing up DNS...",
    "Building runtime config...",
    "Starting Xray...",
    "Serverless: the first server is dialed through the local fragmenting outbound.",
    "Serverless only: no server; sites see this network's own IP.",
    "WARP: sites see a Cloudflare address, not your server's.",
    "Waiting for TUN adapter...",
    "Configuring tunnel adapter...",
    "Routing DNS and traffic through the tunnel...",
    "WARNING: DNS could not be routed through the tunnel — "
    "lookups will leave unencrypted via the local network.",
    "Connected.",
    "Starting Windows hotspot...",
    "Hotspot settings applied.",
    "WARNING: Windows kept its own hotspot name and password.",
    "Starting Wi-Fi hotspot...",
    "Gateway mode on — hotspot clients now use the tunnel.",
    "Building runtime config (macOS: SOCKS + tun2socks bridge)...",
    "Starting tun2socks bridge...",
    "Previous session left DNS pointing at 127.0.0.1. Restoring...",
    "Disconnecting...",
    "Network restored.",
    # core/connection.py's IPv6-server refusal, raised as a ConnectError and
    # shown by ui/main_window.py._on_conn_done's tr(error).
    "This server only has an IPv6 address, which does not work together with "
    "the kill switch. Turn the kill switch off or use another server.",
    "Tunnel DNS was cleared by another program — restored.",
    "WARNING: tunnel DNS was cleared by another program and could not "
    "be restored — lookups are leaving outside the tunnel.",
}


def _alert_template_keys() -> set[str]:
    """core.alerts.Alert.template values, derived by actually triggering
    every branch of evaluate() rather than hand-copied."""
    cfg = {"data_percent": 10, "data_gb": 1.0, "expiry_days": 3}
    templates = set()
    critical_data = Usage(download=999, total=1000)  # ~0.1% left
    for a in alerts_mod.evaluate(Subscription(usage=critical_data), cfg):
        templates.add(a.template)
    warning_data = Usage(download=91 * 10**9, total=100 * 10**9)  # 9% left
    for a in alerts_mod.evaluate(Subscription(usage=warning_data), cfg):
        templates.add(a.template)
    import time
    critical_exp = Usage(expire=int(time.time() + 12 * 3600))
    for a in alerts_mod.evaluate(Subscription(usage=critical_exp), cfg):
        templates.add(a.template)
    warning_exp = Usage(expire=int(time.time() + 2 * 86400))
    for a in alerts_mod.evaluate(Subscription(usage=warning_exp), cfg):
        templates.add(a.template)
    return templates


def _security_alert_template_keys() -> set[str]:
    """The safety-alert templates (tunnel drop + leak findings) that
    ui/main_window._check_security_alerts passes to tr() via Alert.template.
    Derived by triggering every branch of current_alerts, not hand-copied."""
    templates = set()
    # Tunnel drop.
    for a in alerts_mod.current_alerts(state_connected=True, xray_running=False):
        templates.add(a.template)
    # Leak verdicts: exit in Iran, exit matches the real IP.
    for status in (leakcheck_mod.EXIT_IS_IRAN, leakcheck_mod.IP_MATCHES_REAL):
        verdict = leakcheck_mod.Verdict(status)
        for a in alerts_mod.current_alerts(state_connected=True,
                                           xray_running=True, verdict=verdict):
            templates.add(a.template)
    # DNS and IPv6 audits that leak.
    dns = leakcheck_mod.DnsAudit((), (leakcheck_mod.ResolverEntry("eth0", ("1.1.1.1",)),))
    ipv6 = leakcheck_mod.Ipv6Audit(("eth0",), ("eth0",))
    for a in alerts_mod.current_alerts(state_connected=True, xray_running=True,
                                       dns_audit=dns, ipv6_audit=ipv6):
        templates.add(a.template)
    return templates


# server_table.COLUMNS / routing_dialog._RULE_COLS are module-level lists
# indexed dynamically (tr(COLUMNS[section]) in headerData()), not literal
# tr() calls -- the AST scan can't see these column headers used either.
_COLUMN_HEADER_KEYS = {"Delay", "Transport", "Subscription", "Type", "Match"}

# network_page._columns(), _kind_word() and route_cell() likewise index a list
# or a dict dynamically (tr(self._columns[section][1]), tr(kind),
# tr(_OWNER_LABELS.get(...))), so the AST scan can't see those either. They are
# derived from the page's own fixed lists.
_NETWORK_DYNAMIC_KEYS = {"Destination", "Goes through", "Owner", "Metric",
                         "wifi", "ethernet", "vpn", "virtual", "loopback",
                         "other", "System", "VPN", "sushTun"}

# _HotspotPage._LISTS names its three lists there and translates the label at
# the call, so the AST scan cannot see the literal (same as a column header).
_LIST_LABEL_KEYS = {"Blocked ranges (one per line)", "Blocked ports (one per line)",
                    "Blocked sites (one per line)"}

# route_map.STATE_WORDS maps a line's state to a tr() literal through a dict
# (tr(STATE_WORDS.get(line.state, ...))), so the AST scan can't see those two
# used either; the other four are literals somewhere else already.
_ROUTE_STATE_KEYS = {"Connecting", "Retrying"}

# route_map.IMPORTS holds each first run button's own label as data and
# translates it with tr(label), so the AST scan cannot see those three used
# either. They are taken from the module's own list, not written out here.
_IMPORT_LABEL_KEYS = frozenset(label for _key, _colour, label
                               in route_map.IMPORTS)

# routes_state._KNOWN_NAMES maps a geosite/geosite name to the word shown for
# it, and _name_of() calls tr(_KNOWN_NAMES.get(...)) on the resolved word --
# not on a literal, so the AST scan can never see those keys used. The values
# are read straight off the code, not hand-copied.
_ROUTES_KNOWN_NAME_KEYS = set(routes_state_mod._KNOWN_NAMES.values())

# routes_panel builds its own labels from a dict value (`_KIND_WORDS`,
# `_PAGE_NAMES`) or from one constant (`_ANOTHER_PROGRAM`), so the AST scan
# never sees those keys either. They are read straight off the module.
_ROUTES_PANEL_KEYS = ({*_KIND_WORDS.values(), *_PAGE_NAMES.values(),
                       _ANOTHER_PROGRAM,
                       *(word for _n, _hex, word in _SWATCH_WORDS)})

# routes_state.lane_note() translates a value of LANE_NOTES, not a literal.
_LANE_NOTE_KEYS = set(routes_state_mod.LANE_NOTES.values())

# The window translates a Decision's reason with tr(decision.reason).
_AUTO_REASON_KEYS = set(autoroute_mod.REASONS.values())

# routes_state._preset_names() translates each site group's name through
# tr(preset.name), a value off core/sitepresets.py, so the AST scan cannot see
# those five keys used either. They are read straight off the module.
_SITEPRESET_NAME_KEYS = {preset.name for preset in sitepresets_mod.PRESETS}
# core/apps.py stores each "why this app cannot be recognised" sentence in a
# NOTE_ constant and the UI translates it with tr(app.note), so the AST scan
# never sees the literal. The values are read straight off the module.
_APP_NOTE_KEYS = {value for name, value in vars(apps_mod).items()
                  if name.startswith("NOTE_") and isinstance(value, str)}
# doctor_dialog translates a finding's sentence and its action label through
# two dicts of its own (_SENTENCES, _ACTION_LABELS), so neither key is a
# literal tr() call the AST scan can see. Both are read off the module.
_DOCTOR_SENTENCE_KEYS = (set(doctor_dialog_mod._SENTENCES.values())
                         | {doctor_dialog_mod._FALLBACK})
_DOCTOR_ACTION_KEYS = set(doctor_dialog_mod._ACTION_LABELS.values())
# The step list translates the labels core/doctor reports.
_DOCTOR_STEP_KEYS = set(doctor_dialog_mod.doctor.STEP_LABELS)

_DYNAMIC_KEYS = (_DNS_REASON_KEYS | _AUTOSTART_REASON_KEYS | _ON_STEP_KEYS
                | _alert_template_keys() | _security_alert_template_keys()
                | _COLUMN_HEADER_KEYS | _NETWORK_DYNAMIC_KEYS
                 | _LIST_LABEL_KEYS | _ROUTE_STATE_KEYS | _IMPORT_LABEL_KEYS
                 | _ROUTES_KNOWN_NAME_KEYS | _ROUTES_PANEL_KEYS | _LANE_NOTE_KEYS
                 | _SITEPRESET_NAME_KEYS | _AUTO_REASON_KEYS
                 | _APP_NOTE_KEYS
                 | _DOCTOR_SENTENCE_KEYS | _DOCTOR_ACTION_KEYS | _DOCTOR_STEP_KEYS)


def test_every_tr_literal_has_a_persian_translation():
    missing = [f"{fname}:{lineno}: {text!r}" for text, _params, fname, lineno in _LITERAL_CALLS
              if text and text not in i18n_fa.TRANSLATIONS_FA]
    assert not missing, "Missing fa translations:\n" + "\n".join(missing)


def test_tr_literal_placeholders_match_between_english_and_persian():
    mismatches = []
    for text, _params, fname, lineno in _LITERAL_CALLS:
        fa = i18n_fa.TRANSLATIONS_FA.get(text)
        if fa is None:
            continue  # reported by test_every_tr_literal_has_a_persian_translation
        en_fields = _placeholder_names(text)
        fa_fields = _placeholder_names(fa)
        if en_fields != fa_fields:
            mismatches.append(f"{fname}:{lineno}: {text!r} en={en_fields} fa={fa_fields}")
    assert not mismatches, "Placeholder mismatches:\n" + "\n".join(mismatches)


# places_dialog._KIND_CHOICES holds each button's own title and the line under
# it as data and translates it with tr(title) / tr(changes), so the AST scan
# cannot see those literals used either. Read straight off the module.
_PLACE_KIND_KEYS = frozenset(
    text for _kind, title, changes in places_dialog_mod._KIND_CHOICES
    for text in (title, changes))


def test_no_unused_fa_keys():
    literal_texts = {text for text, *_ in _LITERAL_CALLS}
    unused = set(i18n_fa.TRANSLATIONS_FA) - literal_texts - _DYNAMIC_KEYS \
        - _PLACE_KIND_KEYS
    assert not unused, f"Unused fa keys: {sorted(unused)}"


def test_dynamic_key_allowlists_are_still_accurate():
    """Each dynamic-key set above must actually be a subset of the real fa
    dict -- catches a stale allowlist entry that drifted from the code."""
    for name, keys in (("dns reasons", _DNS_REASON_KEYS),
                       ("autostart reasons", _AUTOSTART_REASON_KEYS),
                       ("on_step strings", _ON_STEP_KEYS),
                       ("alert templates", _alert_template_keys()),
                       ("app notes", _APP_NOTE_KEYS),
                       ("security alert templates", _security_alert_template_keys())):
        missing = keys - set(i18n_fa.TRANSLATIONS_FA)
        assert not missing, f"{name}: missing fa entries for {missing}"


def test_column_header_allowlist_matches_the_real_column_lists():
    from xrayui.ui import routing_dialog, server_table
    columns = set(server_table.COLUMNS) | set(routing_dialog._RULE_COLS)
    columns.discard("")
    assert columns <= set(i18n_fa.TRANSLATIONS_FA)
    # And the allowlist itself names only real, still-current column labels.
    assert _COLUMN_HEADER_KEYS <= columns
