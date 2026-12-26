"""Main window: sidebar window with toolbar, pages, and status."""
from __future__ import annotations

import copy
import json
import secrets
import sys
import threading
import time
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, elevate, paths
from ..core import (
    alerts,
    autoroute,
    chain_test,
    chains,
    doctor,
    flowstats,
    health,
    hotspot,
    localproxies,
    netview,
    network,
    places,
    serverless,
    siteroutes,
    speedtest,
    warp,
)
from ..core import autostart as autostart_mod
from ..core import (
    leakcheck as leakcheck_mod,
)
from ..core import settings as app_settings
from ..core import subscription as sub_mod
from ..core import (
    telemetry as telemetry_mod,
)
from ..core.alerts import human_bytes
from ..core.connection import Connection, _resolve
from ..core.health import Policy
from ..core.lanes import machine as machine_mod
from ..core.lanes import ovpnrun
from ..core.lanes import store as lane_store_mod
from ..core.profiles import Profile, ProfileStore
from ..core.xray import is_xray_running
from ..i18n import ltr, tr
from . import clipboard_bridge, routes_state, server_actions, titlebar
from .dns_dialog import DnsDialog
from .doctor_dialog import DoctorDialog
from .flags import flag_pixmap
from .help import set_help
from .icons import icon
from .log_tailer import LogTailer
from .mac import PopupButton
from .pages.activity_page import ActivityPage
from .pages.dns_page import DnsPage
from .pages.leave import confirm_leave
from .pages.routing_page import RoutingPage
from .pages.servers_page import ServersPage
from .pages.subscriptions_page import SidebarSubscriptionList, SubscriptionsPage
from .places_dialog import NewPlaceDialog
from .routing_dialog import RoutingDialog
from .sidebar import Sidebar
from .speed_dialog import SpeedDialog
from .theme import ACCENT, ERR, HAIRLINE, MUTED, TEXT
from .titlebar import TitleBar
from .tour import SpotlightTour, Step
from .widgets import AlertBanner

# how far in from the border a press starts a resize on the frameless window
_RESIZE_MARGIN = 6
_MAX_TRAY_SERVERS = 20
# Polling intervals. The status tick only feeds on-screen widgets, so it
# stops while the window is hidden; the route-health check supervises the
# tunnel from the tray, so hidden it slows to a minute instead of stopping.
_STATUS_MS = 2000
# WARP's tunnels are probed every 15 s; two dead rounds are no slow start.
WARP_WAIT_S = 35.0
_ROUTE_MS = 15_000
_ROUTE_HIDDEN_MS = 60_000
_ROAM_COOLDOWN_S = 60
# How often the tunnel is checked for real traffic (core/health.py), while
# connected or while a reconnect is still pending. Runs from the tray too.
_HEALTH_MS = 20_000
# The candidates remembered after a connect, for a server that dies.
_REMEMBER_CANDIDATES = 5
_EDGE_CURSORS = {
    Qt.LeftEdge: Qt.SizeHorCursor,
    Qt.RightEdge: Qt.SizeHorCursor,
    Qt.TopEdge: Qt.SizeVerCursor,
    Qt.BottomEdge: Qt.SizeVerCursor,
    Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor,
    Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
    Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor,
    Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor,
}

PAGE_SERVERS = 0
PAGE_SUBS = 1
PAGE_ROUTING = 2
PAGE_DNS = 3
PAGE_ACTIVITY = 4
PAGE_NETWORK = 5
PAGE_CHAINS = 6
PAGE_ROUTES = 7

# The page each sidebar item opens, in the order sidebar.py builds them:
# Routes first, then the pages in their own order. Only Routes is not its own
# index, which is why the two lists exist apart. Network is not an item: it is
# a page of its own, opened by the Routes page's "Network details" button and
# left again by that page's back button.
_ITEM_PAGES = (PAGE_ROUTES, PAGE_SERVERS, PAGE_SUBS, PAGE_ROUTING, PAGE_DNS,
               PAGE_ACTIVITY, PAGE_CHAINS)

# The page a detail-panel button names, by that name. The panel reports the
# name, never the number: it does not know the stack.
_PAGE_NAMES = {"servers": PAGE_SERVERS, "routing": PAGE_ROUTING}

_MIN_W, _MIN_H = 820, 560


class _AttemptError(Exception):
    """A failed automatic reconnect, tagged with whose fault it was.

    The Worker reports only str(exc), so the offline flag rides on the
    exception object the done handler reads back.
    """

    def __init__(self, message: str, offline: bool) -> None:
        super().__init__(message)
        self.offline = offline


def _help_routing_action(action: QAction, value: str) -> None:
    if value == "simple":
        set_help(action,
                 tr("The everyday rules: a few switches for ads, your local network "
                    "and your country's sites. Edit them on the Routing page."),
                 tr("Good for most days; keep it unless you need something special."))
    else:
        set_help(action,
                 tr("Uses the rules in this set of yours instead of the Simple "
                    "switches. Edit it on the Routing page."),
                 tr("Pick your movie-night set, then switch back when the credits roll."))


def _ask_serverless_only(parent) -> tuple[bool, bool]:
    """(connect?, never ask again?)"""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle(tr("Connect without a server?"))
    box.setText(tr(
        "Serverless only connects with no server behind it. Your IP stays Iranian, so:\n\n"
        "• services that block Iran (some AI tools, Google Play, …) still won't open;\n"
        "• sites whose IP addresses are blocked outright still won't open.\n\n"
        "It only gets past name and DNS filtering. For the rest, connect to a server, and turn "
        "the Serverless button on if the server itself gets filtered."))
    never = QCheckBox(tr("Don't show this again"))
    box.setCheckBox(never)
    connect = box.addButton(tr("Connect"), QMessageBox.AcceptRole)
    box.addButton(QMessageBox.Cancel).setText(tr("Cancel"))
    box.setDefaultButton(connect)
    box.exec()
    return box.clickedButton() is connect, never.isChecked()


def _ask_warp(parent) -> bool:
    """Making the account accepts Cloudflare's terms, so the user says yes first."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(tr("WARP"))
    box.setText(tr(
        "sushTun makes a free, anonymous WARP account for this computer. You type nothing in.\n\n"
        "• Sites will see a Cloudflare address instead of your server's.\n"
        "• Cloudflare then carries your traffic, and its WARP terms apply:\n"
        "  cloudflare.com/application/terms"))
    go = box.addButton(tr("Agree and turn on"), QMessageBox.AcceptRole)
    box.addButton(QMessageBox.Cancel).setText(tr("Cancel"))
    box.setDefaultButton(go)
    box.exec()
    return box.clickedButton() is go


def _warp_down_text() -> str:
    return tr("WARP is not answering. Turn it off and reconnect.")


def _tunnel_device_name() -> str:
    """The tunnel device's fixed per-platform name: tun2socks' utun device
    on macOS, xray0 everywhere else. Its ifIndex only exists while connected."""
    if sys.platform == "darwin":
        from ..core.tun2socks import DEVICE
        return DEVICE
    return network.TUN_NAME


def _tunnel_device_label(conn) -> str:
    """The Diagnostics "Tunnel device" value for this connection: the device
    name, with its index alongside when the platform keeps one
    (Linux/Windows). macOS stores no numeric index, so a live tunnel there
    shows the name alone. Kept at module level so bare test doubles driving
    _refresh_status don't need the whole window."""
    index = conn.state.tun_index
    if index:
        return f"{_tunnel_device_name()} (ifIndex {index})"
    if conn.is_connected():
        return _tunnel_device_name()
    return "—"


def _mbit_s(bits_per_second: float) -> str:
    """Bits per second as the Mbit/s figure the status card shows."""
    return f"{bits_per_second / 1e6:.1f}"


# ── toolbar ──────────────────────────────────────────────────────────────

class _Toolbar(QWidget):
    """52px top toolbar with title/subtitle, routing popup, toggles, filter."""

    def __init__(self, win: MainWindow) -> None:
        super().__init__()
        self._win = win
        self.setFixedHeight(52)
        self.setObjectName("Toolbar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QWidget#Toolbar{{background:transparent; border-bottom:1px solid {HAIRLINE};}}")

        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 0, 16, 0)
        outer.setSpacing(10)

        # title + subtitle
        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        # Centred in the bar, like the traffic lights beside it; filling the
        # whole 52px pushed the title against the top edge.
        title_col.setContentsMargins(0, 6, 0, 6)
        self.title = QLabel(tr("Servers"))
        self.title.setStyleSheet("font-size:13px; font-weight:600; background:transparent;")
        self.subtitle = QLabel(tr("Disconnected"))
        self.subtitle.setStyleSheet(
            f"font-size:11px; color:{MUTED}; background:transparent;")
        self.subtitle_flag = QLabel()
        self.subtitle_flag.setFixedSize(16, 12)
        self.subtitle_flag.setVisible(False)
        sub_row = QHBoxLayout()
        sub_row.setSpacing(6)
        sub_row.addWidget(self.subtitle_flag, 0, Qt.AlignVCenter)
        sub_row.addWidget(self.subtitle, 1)
        title_col.addWidget(self.title)
        title_col.addLayout(sub_row)
        outer.addLayout(title_col)

        outer.addStretch(1)

        # trailing: routing popup, anti-filter, low-usage, filter
        self.btn_routing_popup = PopupButton(tr("Routing"), tr("Simple"))
        set_help(
            self.btn_routing_popup,
            tr("Picks the rules that decide which sites use the tunnel and which "
               "go straight out. Simple covers the usual cases; your own rule sets "
               "are listed here too."),
            tr("Switch to your \"Work\" set on office days and back to Simple at home."),
            title=tr("Routing"))
        self.btn_fragment = QPushButton(tr("Anti-filter"))
        self.btn_fragment.setCheckable(True)
        # Initial state set before the toggled hookup so a startup value that
        # matches the button's default fires no change event (toggled only
        # emits on an actual state flip).
        self.btn_fragment.setChecked(
            self._win.settings["core"]["fragment"]["enabled"])
        set_help(
            self.btn_fragment,
            tr("Cuts the start of every secure connection into small pieces so "
               "filters can't recognise it. Takes effect when you reconnect."),
            tr("Servers connect but pages just spin? Switch this on and reconnect."))
        self.btn_fragment.setIcon(icon("anti-filter", TEXT))
        self.btn_fragment.setIconSize(self.btn_fragment.iconSize())
        self.btn_fragment.toggled.connect(self._win._toggle_fragment)
        self.btn_low = QPushButton()
        self.btn_low.setIcon(icon("leaf", TEXT))
        self.btn_low.setCheckable(True)
        self.btn_low.setChecked(self._win.settings["routing"]["low_usage"])
        self.btn_low.setAccessibleName(tr("Low usage"))
        set_help(
            self.btn_low,
            tr("Lets your computer's update and background-report traffic skip "
               "the tunnel, so it stops using up the server's data. Those "
               "downloads use your normal internet instead."),
            tr("On a server with a monthly data cap, stop Windows updates from "
               "eating your gigabytes."))
        self.btn_low.toggled.connect(self._win._toggle_low_usage)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText(tr("Filter…"))
        self.filter_edit.setMaximumWidth(150)
        set_help(
            self.filter_edit,
            tr("Shows only the servers whose name or address contains what you "
               "type. Test works on just the ones shown."),
            tr("Type \"de\" to see only your German servers."))
        self.filter_edit.setVisible(False)
        self.filter_edit.setStyleSheet(
            "font-size:12px; padding:4px 8px; border-radius:6px;")

        # One height for every control in the bar (the routing popup's 26px);
        # the theme's button padding made the toggles ~40px next to it.
        for w in (self.btn_fragment, self.btn_low, self.filter_edit):
            w.setFixedHeight(26)
        self.btn_fragment.setStyleSheet("QPushButton{padding:0 10px;}")
        self.btn_low.setStyleSheet("QPushButton{padding:0 8px;}")
        for w in (self.btn_routing_popup, self.btn_fragment,
                  self.btn_low, self.filter_edit):
            outer.addWidget(w)

    # ── drag / zoom ───────────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        handle = self._win.windowHandle()
        if handle is not None and handle.startSystemMove():
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            if self._win.isMaximized():
                self._win.showNormal()
            else:
                self._win.showMaximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


# ── main window ──────────────────────────────────────────────────────────

def _saved_forwards(cfgs: dict) -> list[int]:
    """The ports the saved port forwards hold, for a local proxy's collision
    check. A hand-edited file can hold anything; only an int is a port."""
    return [item["port"] for item in cfgs.get("forwards") or []
            if isinstance(item, dict) and isinstance(item.get("port"), int)
            and not isinstance(item.get("port"), bool)]


def _saved_proxy_ports(cfgs: dict) -> set[int]:
    """The ports the saved local proxies hold, whatever server they belong to."""
    return {item["port"] for item in cfgs.get("local_proxies") or []
            if isinstance(item, dict) and isinstance(item.get("port"), int)
            and not isinstance(item.get("port"), bool)}


def _running_candidates() -> tuple[str, ...]:
    """The tags the Automatic line's balancer chooses among, () without one.
    Not the observatory's list: WARP's tunnels are watched there too."""
    try:
        config = json.loads(paths.runtime_config().read_text(encoding="utf-8"))
        return next((tuple(b["selector"]) for b in config["routing"]["balancers"]
                     if b["tag"] == autoroute.BALANCER_TAG), ())
    except (OSError, ValueError, KeyError, TypeError):
        return ()


def _own_sites(site_routes, uid: str) -> list:
    """The hand-typed sites one server's own item holds. A group's hosts are
    not typed sites, so they are not in here; a direct/block item has no
    typed sites of its own to give either."""
    for item in site_routes or []:
        if isinstance(item, dict) and item.get("profile_uid") == uid \
                and item.get("target", "server") == "server":
            return item.get("domains") or []
    return []


def _import_key(p: Profile) -> tuple:
    """Identity for import duplicate detection: same protocol, address, port
    and credential -- the same key _remove_duplicates uses for the stored
    list, so "already imported" means exactly what that cleanup would delete."""
    return ((p.protocol or "").lower(), p.address, p.port, p.id)


def _drop_duplicates(
    profiles: list[Profile], existing: list[Profile],
) -> tuple[list[Profile], int]:
    """Split `profiles` into (fresh, skipped_count), dropping exact duplicates
    both within the import itself and against the already-stored `existing`."""
    seen = {_import_key(p) for p in existing}
    fresh: list[Profile] = []
    for p in profiles:
        key = _import_key(p)
        if key in seen:
            continue
        seen.add(key)
        fresh.append(p)
    return fresh, len(profiles) - len(fresh)

# How long after launch the daily checks (geo data, a new version) first run.
FIRST_CHECK_MS = 60_000


class MainWindow(QMainWindow):
    stepReceived = Signal(str)
    testResultReceived = Signal(str, object, object)
    testDetailReceived = Signal(str, dict)
    exitDetected = Signal(str, object)
    chainProgress = Signal(int, int)

    def __init__(self, elevated: bool = True, autostart: bool = False) -> None:
        super().__init__()
        self._launched_via_autostart = autostart
        self._elevated = elevated
        # changeEvent consults titlebar, so it must exist before any of the
        # window state setters below fire a Change event.
        self.titlebar = None
        self.setWindowTitle("sushTun")
        self.resize(1040, 700)
        self.setMinimumSize(_MIN_W, _MIN_H)
        self._frameless = sys.platform != "darwin"
        if self._frameless:
            self.setObjectName("Frameless")
            self.setWindowFlag(Qt.FramelessWindowHint)
            self.setAttribute(Qt.WA_TranslucentBackground)
        # Traffic lights: keep a TitleBar instance for test compat; we do NOT
        # show it here, we only add its .lights group into the sidebar.  Built
        # before _build_ui, which hands the lights group to the sidebar.  macOS
        # has its own native chrome, so it gets no TitleBar.
        self.titlebar = TitleBar(self) if self._frameless else None
        self._handle = None
        self._edge_cursor = False
        self._quitting = False
        # Set by the closeEvent hide path, cleared by _show_window: only a
        # window the user hid may pop back on Dock/app activation.
        self._hidden_to_tray = False
        self._update_release = None
        self._told_about_tray = False
        # Set by _open_start_page() once the stores are read: the page the
        # window opens on. PAGE_SERVERS is only the placeholder it replaces.
        self._current_page = PAGE_SERVERS
        self.tour: SpotlightTour | None = None

        # stores / core
        self.store = ProfileStore()
        self.subs = sub_mod.SubscriptionStore()
        # The saved WireGuard/OpenVPN tunnels: one file under the data dir.
        self.lane_store = lane_store_mod.LaneStore()
        # This machine's LAN subnets, other VPNs' routes and the routes of
        # the network itself: read off the UI thread when the Routes page
        # opens, then kept for the page's own redraws.
        self._machine = machine_mod.MachineInput()
        self._routes_snapshot = None
        self.results = speedtest.ResultStore()
        self.chain_store = chains.ChainStore()
        self.chain_results = chain_test.ResultStore()
        self._chain_cancel = None
        self._connected_chain = None
        self._reconnect_to_active = False
        # The status card's notice is the "internet is blocked" one.
        self._blocked_notice = False
        # What the RUNNING tunnel carries, as the last connect or reconnect
        # left it: a snapshot of the saved lanes (uid, switch, ranges). The
        # quiet bar on the Routes page is shown while the store no longer
        # matches it. None until something connects.
        self._running_lanes = None
        self._routes_drawn: tuple = ()  # what the map last drew, see _routes_live()
        # The site routes Undo: the exact saved list from before each drop,
        # newest last, so repeated Undo walks back the edits one by one.
        self._site_undo: list[tuple[list, list]] = []
        # Self-healing (core/health.py): the incident's decision state, what
        # the tunnel is built from, and the retry bookkeeping.
        #   _live_target   what the tunnel is built from now, or is being
        #                  rebuilt to (the automatic path);
        #   _chosen_target what the USER connected to (a failover goes back
        #                  to it once every other server has been tried).
        # Both are None for a window attached to a tunnel it did not start;
        # then the connected chain/profile is used once.
        self._policy = Policy()
        self._live_target = None
        self._chosen_target = None
        self._auto_reason = ""
        self._auto_notified = False
        self._auto_tried: list = []
        self._auto_pending = False
        self._auto_stop_requested = False
        # Every server has been tried and none carries traffic: the wait
        # grows again until a good probe or a user action clears it.
        self._auto_exhausted = False
        # The offered server's name, announced only once it carries traffic.
        self._switch_pending = ""
        self._health_probing = False
        self._retry_generation = 0
        self.settings = app_settings.load()
        self.throttle = alerts.Throttle()
        self.pool = QThreadPool.globalInstance()
        self.conn = Connection(on_step=self.stepReceived.emit)
        self._busy = False
        self._init_helpers()
        self._sampling = False
        # The traffic readout: the last two byte counters, the smoothed rate
        # they give, and how many reads landed while the window stayed hidden.
        self._last_counters: tuple[int, int] | None = None
        self._last_sample_at = 0.0
        self._smooth_down = telemetry_mod.Smoother()
        self._smooth_up = telemetry_mod.Smoother()
        self._idle_reads = 0
        self._telemetry_due = True
        # Mbit/s per outbound tag, from the status tick's own reading; the
        # map's dots and numbers come from here and nowhere else.
        self._routes_rates = flowstats.Rates()
        # What the map was last drawn from: gathering it reads files, which a
        # reading every second must not do.
        self._routes_facts_drawn: routes_state.Facts | None = None
        # The automatic server, for as long as one connection lives; None when
        # the running config has no automatic route.
        self._steering: autoroute.Steering | None = None
        self._steering_read = False
        self._routes_testing = False
        self._orphan_running = False
        self._orphan_check_pending = False
        self._orphan_check_at = float("-inf")
        self._repairing = False
        self._workers: set = set()
        self._test_cancel: threading.Event | None = None
        self._geo_updating = False
        self._subtitle_pix = None
        self._subtitle_dropped = False
        # Last known state of the tunnel process, set by _refresh_status and
        # read by the status subtitle to flag a dropped kill-switch tunnel.
        self._xray_running = False
        # Periodic leak check (core/leakcheck.py): the last verdict and audits
        # feed _check_security_alerts; the timer only runs while connected.
        self._leak_verdict = None
        self._leak_dns_audit = None
        self._leak_ipv6_audit = None
        self._leak_check_running = False
        self._leak_check_at = 0.0
        self._real_ip_cache = leakcheck_mod.RealIpCache()
        # Alert keys already notified for the current incident, so each fires
        # once per incident and again after it clears and reappears.
        self._security_notified: set = set()
        # macOS password-free helper offer: the open dialog (kept alive) and
        # whether an install is in flight.
        self._helper_offer = None
        self._helper_installing = False
        self._leak_timer = QTimer(self)
        self._leak_timer.setTimerType(Qt.CoarseTimer)
        self._leak_timer.timeout.connect(self._maybe_run_leak_check)

        self.stepReceived.connect(self._on_step)
        self.testResultReceived.connect(self._on_test_result)
        self.testDetailReceived.connect(self._on_test_detail)
        self.exitDetected.connect(self._on_exit_detected)
        self._build_ui(elevated)
        self._build_tray()
        # Clicking the Dock icon with no visible window only activates the
        # app; without this nothing brings a hidden window back.
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(
                self._on_application_state_changed)
        self._refresh_routing_combo()

        self.tailer = LogTailer()
        self._pending_log: list[str] = []
        self.tailer.lines.connect(self._on_log_lines)
        self.tailer.start()

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.CoarseTimer)
        self.timer.timeout.connect(self._refresh_status)
        self.timer.start(_STATUS_MS)
        self.alert_timer = QTimer(self)
        self.alert_timer.setTimerType(Qt.CoarseTimer)
        self.alert_timer.timeout.connect(self._check_alerts)
        self.alert_timer.start(60_000)
        self.autorefresh_timer = QTimer(self)
        self.autorefresh_timer.setTimerType(Qt.VeryCoarseTimer)
        self.autorefresh_timer.timeout.connect(self._auto_refresh_subs)
        self.autorefresh_timer.start(30 * 60_000)
        self.route_timer = QTimer(self)
        self.route_timer.setTimerType(Qt.CoarseTimer)
        self.route_timer.timeout.connect(self._check_route_health)
        self.route_timer.start(_ROUTE_MS)
        self.geo_timer = QTimer(self)
        self.geo_timer.setTimerType(Qt.VeryCoarseTimer)
        self.geo_timer.timeout.connect(self._maybe_auto_update_geo)
        self.geo_timer.start(60 * 60_000)
        QTimer.singleShot(FIRST_CHECK_MS, self._maybe_auto_update_geo)
        # Started and stopped by _sync_health_timer; never by the window being
        # shown or hidden -- a dead tunnel must be found from the tray too.
        self._health_timer = QTimer(self)
        self._health_timer.setTimerType(Qt.CoarseTimer)
        self._health_timer.timeout.connect(self._check_health)
        # The traffic readout has its own timer, because its pace depends on
        # whether the traffic moves and on whether anyone is watching (see
        # core/telemetry.next_interval). Never started from here: _sync_telemetry
        # owns it, so a window with no tunnel never polls.
        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.setTimerType(Qt.CoarseTimer)
        self._telemetry_timer.timeout.connect(self._telemetry_tick)
        self.update_check_timer = QTimer(self)
        self.update_check_timer.setTimerType(Qt.VeryCoarseTimer)
        self.update_check_timer.timeout.connect(self._maybe_check_updates)
        self.update_check_timer.start(24 * 60 * 60_000)
        QTimer.singleShot(FIRST_CHECK_MS, self._maybe_check_updates)
        self._apply_polling_policy()

        self._reload_profiles()
        self._reload_subs()
        self._refresh_status()
        self._check_alerts()
        try:
            if self.conn.recover_if_stale(dns_retries=3):
                self._on_step(tr("Restored leftover network settings from a previous session."))
        except Exception as exc:
            self._on_step(tr("Could not restore leftover network settings: {error}", error=exc))
        self._refresh_status()
        self._reregister_autostart_if_enabled()
        self._auto_connect_on_startup()
        self._look_for_place()
        # Armed here, not only from _on_conn_done: a window launched into an
        # already-running tunnel (or an auto-connect that finished during
        # __init__) still gets its health tick.
        self._sync_health_timer()
        self._report_settings_problem()

    def _report_settings_problem(self) -> None:
        """A damaged settings.json was repaired from its last good copy.

        Say so once, on the alert banner: the window is built by then, and a
        repair the user cannot see looks like a setting that turned itself
        back on. Read defensively -- a build of core/settings without the
        function is simply silent.
        """
        problem = getattr(app_settings, "load_problem", lambda: "")()
        if not problem:
            return
        self.alert_banner.show_alert("warning", tr(
            "Your settings file was damaged. The last good copy was restored; "
            "please check Security."))

    # ── autostart / auto-connect ──────────────────────────────────────────

    def _reregister_autostart_if_enabled(self) -> None:
        # Keeps the login item pointing at wherever the app lives now.
        if sys.platform not in ("win32", "darwin"):
            return
        if not self.settings.get("startup", {}).get("start_on_login"):
            return
        try:
            autostart_mod.enable()
        except Exception as exc:
            self._on_step(tr("Could not refresh the login task: {error}", error=exc))

    def _auto_connect_on_startup(self) -> None:
        if not self.settings.get("startup", {}).get("auto_connect"):
            return
        profile = self._active_profile()
        if not profile:
            self._on_step(tr("Auto-connect skipped: no server selected."))
            return
        self._on_step(tr("Auto-connect: waiting for network to reach {name}…", name=profile.name))
        # The same code path as the user's Connect: what the tunnel is built
        # from, and what they chose.
        self._chosen_target = self._live_target = profile
        self._set_busy(True)

        def work():
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if network.detect_interface() is not None:
                    return self.conn.connect(profile)
                time.sleep(1)
            raise RuntimeError("no network interface found within 60s")

        def done(result=None, error=None):
            self._set_busy(False)
            if error:
                self._on_step(tr("Auto-connect failed: {error}", error=error))
                return
            self.btn_reconnect.setVisible(False)
            self._apply_polling_policy()
            self._refresh_status()
            # Connected at startup like anywhere else: watched, inspected and
            # remembered. Without this the health tick never armed, because
            # __init__ ran _sync_health_timer before the tunnel existed.
            self._sync_health_timer()
            self._after_connect()

        self._run_async(work, done)

    # ── UI construction ───────────────────────────────────────────────────

    @staticmethod
    def _scrolled(page: QWidget) -> QScrollArea:
        # A stacked widget is as tall as its tallest page; scrolling the long
        # Routing/DNS pages lets the whole window shrink to 820x560.
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(page)
        return area

    def _build_ui(self, elevated: bool) -> None:
        # --- core widgets used by test_ui ---------------------------------
        # The Servers page owns the connection header and the server table;
        # the old names stay as aliases because the wiring and tests use them.
        self.servers_page = ServersPage()
        self.status_card = self.servers_page.header
        self.profiles = self.servers_page.core
        # The toolbar's Filter field replaces the page's own filter row.
        self.profiles.filter_edit.hide()
        self.subs_panel = SubscriptionsPage()
        self.subs_panel.layout().setContentsMargins(16, 12, 16, 12)
        # Enabled subscriptions with their usage, under the sidebar section.
        self.sidebar_subs = SidebarSubscriptionList()
        # The Activity page owns the live log, the tools and diagnostics.
        self.activity_page = ActivityPage()
        self.activity_page.layout().setContentsMargins(16, 12, 16, 12)
        self.tools = self.activity_page.tools
        self.log = self.activity_page.log
        self.log.setLayoutDirection(Qt.LeftToRight)
        self.alert_banner = AlertBanner()
        self.step_label = QLabel("")
        self.step_label.setObjectName("Muted")
        # In line with the page under it, and a long error wraps, not clips.
        self.step_label.setContentsMargins(16, 0, 16, 0)
        self.step_label.setWordWrap(True)

        # alias for _on_conn_done / _reconnect_now / tests
        self.btn_connect = self.status_card.btn_connect
        self.btn_disconnect = self.status_card.btn_disconnect
        self.btn_reconnect = self.status_card.btn_reconnect
        self.status_card.set_serverless(bool((self.settings.get("serverless") or {}).get("enabled")))
        self.status_card.serverlessToggled.connect(self._toggle_serverless)
        self.status_card.serverlessOnlyRequested.connect(self._connect_serverless_only)
        self.status_card.set_warp(bool((self.settings.get("warp") or {}).get("enabled")))
        self.status_card.warpToggled.connect(self._toggle_warp)
        self._warp_down_since: float | None = None
        self._warp_said = False

        # btn_cleanup: no longer a standalone button; menu-only in the ⋯
        # menu.  Keep a reference so _set_busy doesn't crash.
        self.btn_cleanup = None

        # routing combo: hidden, kept in sync with PopupButton
        self.routing_combo = QComboBox()
        self.routing_combo.setVisible(False)
        self.routing_combo.currentIndexChanged.connect(
            self._on_routing_combo_changed)

        # sidebar
        lights = (self.titlebar.lights
                  if self._frameless and self.titlebar is not None
                  else None)
        # The page each sidebar item opens, in the order the items are built.
        # Routes is the first item and the last page of the stack, so these
        # numbers are not the item indices; the sidebar keeps this list and
        # emits the page, never the index.
        self.sidebar = Sidebar(traffic_lights=lights, pages=_ITEM_PAGES)
        self.sidebar.pageSelected.connect(self._show_page)
        self.sidebar.set_subscription_list(self.sidebar_subs)
        self.sidebar_subs.activated.connect(lambda _uid: self._show_page(PAGE_SUBS))
        self.sidebar.settingsRequested.connect(self._open_settings)
        self.sidebar.hotspotToggled.connect(self._toggle_gateway)

        if sys.platform == "darwin":
            # Not "yet": macOS cannot share a Wi-Fi connection over Wi-Fi at
            # all, and Internet Sharing has no supported API to drive.
            tip = tr("macOS cannot run a Wi-Fi hotspot while it is itself on Wi-Fi. "
                     "To share the tunnel, turn on Settings → Local proxy → "
                     "Allow other devices on your network, and set this Mac as "
                     "the proxy on the other device.")
        elif not hotspot.supported():
            tip = tr("Not available on this platform yet.")
        elif hotspot.IS_WIN:
            tip = tr("Route devices on this PC's Windows hotspot through "
                     "the tunnel, so phones need no setup of their own.")
        else:
            tip = tr("Start a Wi-Fi hotspot whose devices use the tunnel, "
                     "so phones need no setup of their own. Its name and "
                     "password appear in the log.")
        self.sidebar.set_hotspot_supported(hotspot.supported(), tip)
        self.sidebar.set_hotspot_state(
            self.settings["gateway"]["enabled"],
            self.settings["gateway"].get("ssid", ""),
            self.settings["gateway"].get("password", ""),
        )
        # btn_gateway is the Switch inside the sidebar
        self.btn_gateway = self.sidebar.btn_gateway

        # toolbar
        self.toolbar = _Toolbar(self)
        self.toolbar.filter_edit.textChanged.connect(
            self.profiles.proxy.set_needle)
        # aliases for tests / _set_busy-era slots
        self.btn_fragment = self.toolbar.btn_fragment
        self.btn_low = self.toolbar.btn_low

        # --- pages -------------------------------------------------------
        self._routing_page = RoutingPage(
            copy.deepcopy(self.settings["routing"]))
        self._routing_page.applied.connect(self._on_routing_applied)

        self._dns_page = DnsPage(
            copy.deepcopy(self.settings["dns"]),
            copy.deepcopy(self.settings["routing"]))
        self._dns_page.applied.connect(self._on_dns_applied)

        from .pages.network_page import NetworkPage
        self.network_page = NetworkPage(run_async=self._run_async)
        # The page is not a sidebar item, so its own back button is the way
        # home: the Routes page it came from.
        self.network_page.backRequested.connect(
            lambda: self._show_page(PAGE_ROUTES))
        from .pages.chains_page import ChainsPage
        from .pages.routes_page import RoutesPage
        self.routes_page = RoutesPage()
        self.routes_page.networkDetailsRequested.connect(
            lambda: self._show_page(PAGE_NETWORK))
        # The panel's own reports, by the line's key.
        self.routes_page.lineSelected.connect(self._select_line)
        self.routes_page.laneRecordsRequested.connect(
            lambda: self.routes_page.panel.set_lane_records(
                self.lane_store.list()))
        self.routes_page.panel.enabledChanged.connect(self._set_lane_enabled)
        self.routes_page.panel.rangeAdded.connect(self._save_lane_wants)
        self.routes_page.panel.rangeRemoved.connect(self._save_lane_wants)
        self.routes_page.panel.colorChanged.connect(self._save_lane_color)
        self.routes_page.panel.deleteRequested.connect(self._delete_lane)
        self.routes_page.panel.openPageRequested.connect(self._open_line_page)
        # The three ways a line gets added, and the page's own drop target.
        self.routes_page.importRequested.connect(self._add_line)
        self.routes_page.droppedFile.connect(self._add_line_file)
        # The quiet bar's button: the one existing reconnect, and nothing else.
        self.routes_page.reconnectRequested.connect(self._reconnect_now)
        # A drop saved a site route: the window saves the list, refreshes
        # the map and the badges, and shows the receipt.
        self.routes_page.siteRoutesChanged.connect(self._save_site_routes)
        self.routes_page.testRequested.connect(self._test_my_servers)
        # The receipt's Undo: the exact list from before the drop.
        self.routes_page.undoRequested.connect(self._undo_site_routes)
        # The first-use hint of the strip, dismissed once and remembered.
        self.routes_page.firstUseSeen.connect(self._on_first_pick)
        self.chains_page = ChainsPage()
        self.chains_page.addRequested.connect(lambda: self._edit_chain())
        self.chains_page.editRequested.connect(self._edit_chain)
        self.chains_page.deleteRequested.connect(self._delete_chain)
        self.chains_page.duplicateRequested.connect(self._duplicate_chain)
        self.chains_page.connectRequested.connect(self._connect_chain)
        self.chains_page.disconnectRequested.connect(self._disconnect)
        self.chains_page.testRequested.connect(self._test_chain)
        self.chains_page.cancelRequested.connect(self._cancel_chain_test)
        self.chainProgress.connect(self.chains_page.set_progress)
        activity = self.activity_page

        self._stack = QStackedWidget()
        # Servers: header + profile list
        servers_page = self.servers_page
        servers_page.layout().setContentsMargins(16, 12, 16, 12)
        # The real pages, by index; the stack may hold a scroll area instead.
        self._page_widgets = [servers_page, self.subs_panel,
                              self._routing_page, self._dns_page, activity,
                              self.network_page, self.chains_page,
                              self.routes_page]
        self._stack.addWidget(servers_page)                        # 0
        self._stack.addWidget(self._scrolled(self.subs_panel))     # 1
        self._stack.addWidget(self._scrolled(self._routing_page))  # 2
        self._stack.addWidget(self._scrolled(self._dns_page))      # 3
        self._stack.addWidget(activity)                            # 4
        self.network_page.layout().setContentsMargins(16, 12, 16, 12)
        self._stack.addWidget(self._scrolled(self.network_page))   # 5

        self._stack.addWidget(self.chains_page)
        # 7: added at the end, so no existing page number moved.
        self.routes_page.layout().setContentsMargins(16, 12, 16, 12)
        self._stack.addWidget(self.routes_page)

        # --- assemble central body ----------------------------------------
        content = QWidget()
        content.setObjectName("WindowBody")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.toolbar)
        cl.addWidget(self.alert_banner)
        cl.addWidget(self.step_label)
        cl.addWidget(self._stack, 1)

        if not elevated:
            if elevate.mac_privacy_blocked:
                text = tr("macOS privacy protection kept the administrator copy of sushTun "
                          "out of this folder (Desktop, Documents and Downloads are "
                          "protected). Move sushTun to Applications or another folder "
                          "and open it again.")
            else:
                text = tr("Not running as administrator — connecting will fail.")
            warn = QLabel(text)
            warn.setWordWrap(True)
            warn.setStyleSheet(f"color:{ERR}; padding:4px 16px;")
            cl.insertWidget(2, warn)

        body = QWidget()
        body.setObjectName("WindowBody")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(self.sidebar)
        bl.addWidget(content, 1)

        if self._frameless:
            self.frame = QWidget()
            self.frame.setObjectName("WindowFrame")
            fl = QVBoxLayout(self.frame)
            fl.setContentsMargins(0, 0, 0, 0)
            fl.setSpacing(0)
            fl.addWidget(body, 1)
            self.setCentralWidget(self.frame)
            cl.setContentsMargins(0, 0, 0, 0)
        else:
            self.frame = None
            self.setCentralWidget(body)

        # --- shortcuts ---------------------------------------------------
        QShortcut(QKeySequence.Close, self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+M"), self, activated=self.showMinimized)
        if sys.platform == "darwin":
            self._build_mac_menu()
        else:
            QShortcut(QKeySequence("Ctrl+Q"), self, activated=self._quit)
            QShortcut(QKeySequence("Ctrl+,"), self, activated=self._open_settings)
        QShortcut(QKeySequence.Paste, self, activated=self._paste_import)
        # A shortcut's number is the sidebar item's index, exactly like a
        # click on that item: Ctrl+1 is Routes, Ctrl+2 Servers, and so on.
        # `_ITEM_PAGES` is the one place that turns an item into its page.
        for _seq, idx in enumerate("12345678"):
            QShortcut(QKeySequence(f"Ctrl+{idx}"), self,
                      activated=lambda _i=_seq: self._show_page(
                          self.sidebar.page_of_item(_i)))

        # --- signal wiring -----------------------------------------------
        self.profiles.importRequested.connect(self._import)
        self.profiles.editRequested.connect(self._edit)
        self.profiles.duplicateRequested.connect(self._duplicate)
        self.profiles.deleteRequested.connect(self._delete)
        self.profiles.deleteManyRequested.connect(self._delete_many)
        self.profiles.activated.connect(self._set_active)
        self.profiles.testRealDelayRequested.connect(
            lambda uids: self._start_test(uids, True))
        self.profiles.tcpPingRequested.connect(
            lambda uids: self._start_test(uids, False))
        self.profiles.cancelTestRequested.connect(self._cancel_test)
        self.profiles.useFastestRequested.connect(self._use_fastest)
        self.profiles.removeFailedRequested.connect(self._remove_failed)
        self.profiles.removeDuplicatesRequested.connect(self._remove_duplicates)
        self.servers_page.connectServerRequested.connect(self._connect_server)
        self.servers_page.dialogDone.connect(self._server_dialog_done)
        self.servers_page.dialog_data = self._server_dialog_data
        self.subs_panel.addRequested.connect(self._add_sub)
        self.subs_panel.refreshRequested.connect(self._refresh_sub)
        self.subs_panel.deleteRequested.connect(self._delete_sub)
        self.subs_panel.editRequested.connect(self._edit_sub)
        self.subs_panel.updateAllRequested.connect(self._update_all_subs)
        self.tools.pingRequested.connect(lambda: self._run_tool(self._ping_fn))
        self.tools.delayRequested.connect(lambda: self._run_tool(self._delay_fn))
        self.tools.throughputRequested.connect(
            lambda: self._run_tool(self._throughput_fn))
        self.tools.baselineRequested.connect(
            lambda: self._run_tool(self._baseline_fn))
        self.tools.diagnosticsRequested.connect(
            lambda: self._run_tool(self._diag_fn))
        self.activity_page.diagnostics.runRequested.connect(
            lambda: self._run_tool(self._diag_fn))
        self.status_card.connectRequested.connect(self._connect)
        self.status_card.disconnectRequested.connect(self._disconnect)
        self.status_card.restoreNetworkRequested.connect(self._cleanup)
        self.status_card.reconnectRequested.connect(self._reconnect_now)
        self.status_card.fixRequested.connect(self._open_doctor)
        self.status_card.slowRequested.connect(self._open_speed)
        self.tools.slowRequested.connect(self._open_speed)

        self._open_start_page()

    def _start_page(self) -> int:
        """The page this machine has a reason to open on: Routes when a lane
        is saved, and Routes also when there is no server at all, since there
        would be nothing to pick there. Otherwise Servers."""
        if self.lane_store.list() or not self.store.list():
            return PAGE_ROUTES
        return PAGE_SERVERS

    def _place_connection_card(self, index: int) -> None:
        """Put the one connection card at the top of *index* when that page
        shows it; on any other page it stays where it was. Adding a widget to
        a layout reparents it, so there is one card in the window, not two."""
        if index in (PAGE_SERVERS, PAGE_ROUTES):
            self._page_widgets[index].header_slot.insertWidget(0, self.status_card)

    def _open_start_page(self) -> None:
        """Put that page on the stack and tick its sidebar item.

        Not through `_show_page()`: that method is a no-op for the page a
        window already sits on, and its dirty-page guard has nothing to guard
        on the first page."""
        self._current_page = self._start_page()
        self._place_connection_card(self._current_page)
        self._stack.setCurrentIndex(self._current_page)
        self.sidebar.set_current_page(self._current_page)
        self._update_page_ui(self._current_page)
        if self._current_page == PAGE_ROUTES:
            self._refresh_routes()
            self._maybe_show_first_use()

    # ── tray ──────────────────────────────────────────────────────────────

    def _build_tray(self) -> None:
        from . import tray_icon as tray_mod
        from .icon import app_icon as _app_icon
        self.setWindowIcon(_app_icon())
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            self.routing_menu = None
            self.servers_menu = None
            return
        self.tray = QSystemTrayIcon(
            tray_mod.tray_icon("disconnected", None, tray_mod.system_is_dark()), self)
        self.tray.setToolTip(tray_mod.tray_tooltip("disconnected"))
        menu = QMenu()
        menu.addAction(tr("Show"), self._show_window)
        menu.addAction(tr("Connect"), self._connect)
        # Kept so _refresh_tray can enable it while a reconnect is pending or
        # the guard is held: the tray must offer the way back too.
        self.act_tray_disconnect = menu.addAction(tr("Disconnect"), self._disconnect)
        self.act_tray_fix = menu.addAction(tr("Fix it for me"), self._fix_from_tray)
        menu.addSeparator()
        self.servers_menu = menu.addMenu(tr("Servers"))
        self.routing_menu = menu.addMenu(tr("Routing"))
        menu.addSeparator()
        # macOS names the quit item after the app ("Quit sushTun"); the
        # elsewhere-shared "Quit" stays for Windows/Linux.
        menu.addAction(tr("Quit sushTun") if sys.platform == "darwin"
                       else tr("Quit"), self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._show_window()
            if reason == QSystemTrayIcon.Trigger else None)
        self.tray.messageClicked.connect(self._on_tray_message)
        self.tray.show()
        QApplication.instance().setQuitOnLastWindowClosed(False)

    def _tray_state(self) -> str:
        # Connecting is the busy window between asking and knowing: busy and
        # not (or no longer) connected. A busy disconnect keeps showing the
        # connected flag until it lands, then flips via _on_conn_done.
        if self.conn.is_connected():
            return "connected"
        return "connecting" if self._busy else "disconnected"

    def _tray_country(self) -> str | None:
        # Same source as the header's flag, without touching any widget, so
        # this stays cheap enough to run while the window is hidden.
        from ..core import geo_exit

        try:
            if not self.conn.is_connected():
                return None
            uid = self.conn.state.chain_uid
            if uid:
                detected = getattr(self, "_chain_exit", None)
                if detected and detected[0] == uid:
                    return geo_exit.normalize(detected[1].country)
                report = self.chain_results.get(uid) or {}
                return geo_exit.normalize(report.get("country"))
            profile = self._connected_profile()
            if profile is None:
                return None
            return self.profiles.model.country_of(profile.uid)
        except Exception:
            return None

    def _tray_server_name(self) -> str:
        try:
            if not self.conn.is_connected():
                return ""
            if self.conn.state.chain_uid:
                plan = self._connected_chain
                if plan is None or plan.uid != self.conn.state.chain_uid:
                    saved = self.chain_store.get(self.conn.state.chain_uid)
                    try:
                        plan = chains.resolve(saved, self.store.list()) if saved else None
                    except ValueError:
                        plan = None
                return plan.name if plan else ""
            profile = self._connected_profile()
            return profile.name if profile else ""
        except Exception:
            return ""

    def _refresh_tray(self) -> None:
        # Always runs, even with the window hidden or minimised: cached icons
        # only, no I/O, no timers. Called from the existing state callbacks.
        if getattr(self, "tray", None) is None:
            return
        from . import tray_icon as tray_mod
        try:
            state = self._tray_state()
            country = self._tray_country()
            name = self._tray_server_name()
            self.tray.setIcon(tray_mod.tray_icon(state, country, tray_mod.system_is_dark()))
            self.tray.setToolTip(tray_mod.tray_tooltip(state, name, country))
            # Every Disconnect must offer the way back exactly where the
            # window's own button does: while a reconnect is pending or the
            # guard is held with no tunnel.
            back = self.conn.is_connected() or self._auto_pending \
                or self._guard_held()
            for name in ("act_tray_disconnect", "act_mac_disconnect"):
                action = getattr(self, name, None)
                if action is not None:
                    action.setEnabled(back)
        except Exception:
            pass

    def _build_mac_menu(self) -> None:
        """The macOS menu bar, in the order Apple's HIG prescribes.

        Role actions (About/Preferences/Quit) relocate into the native app
        menu on a real Mac by themselves; offscreen they stay where they
        were added, which is what the tests assert on. Explicit "Ctrl+,"
        spells Cmd+, there (Qt maps Ctrl to Command on macOS), while
        QKeySequence.Preferences would give Cmd+Shift+, on Apple platforms.
        """
        # --- app-menu items (About / Settings… / Hide / Quit) --------------
        self.act_about = QAction(tr("About sushTun"), self)
        self.act_about.setMenuRole(QAction.AboutRole)
        self.act_about.triggered.connect(self._show_about)
        self.act_settings = QAction(tr("Settings…"), self)
        self.act_settings.setMenuRole(QAction.PreferencesRole)
        self.act_settings.setShortcut(QKeySequence("Ctrl+,"))
        self.act_settings.triggered.connect(self._open_settings)
        self.act_hide = QAction(tr("Hide sushTun"), self)
        self.act_hide.setMenuRole(QAction.ApplicationSpecificRole)
        self.act_hide.setShortcut(QKeySequence("Ctrl+H"))  # Cmd+H on macOS
        self.act_hide.triggered.connect(self._hide_window)
        self.act_quit = QAction(tr("Quit sushTun"), self)
        self.act_quit.setMenuRole(QAction.QuitRole)
        self.act_quit.setShortcut(QKeySequence.Quit)
        self.act_quit.triggered.connect(self._quit)
        # --- Connection keeps the tunnel actions only ----------------------
        conn = self.menuBar().addMenu(tr("Connection"))
        conn.addAction(tr("Connect"), self._connect)
        self.act_mac_disconnect = conn.addAction(tr("Disconnect"), self._disconnect)
        conn.addSeparator()
        conn.addAction(self.act_about)
        conn.addAction(self.act_settings)
        conn.addAction(self.act_hide)
        conn.addAction(self.act_quit)
        # --- Edit: the focused field's own clipboard -----------------------
        edit = self.menuBar().addMenu(tr("Edit"))
        for label, key, standard in (
            (tr("Cut"), "cut", QKeySequence.Cut),
            (tr("Copy"), "copy", QKeySequence.Copy),
            (tr("Paste"), "paste", QKeySequence.Paste),
            (tr("Select All"), "select", QKeySequence.SelectAll),
        ):
            action = QAction(label, self)
            action.setShortcut(standard)
            action.triggered.connect(
                lambda _c=False, k=key: self._edit_focused(k))
            edit.addAction(action)
        # --- Window: minimize / zoom / close -------------------------------
        win = self.menuBar().addMenu(tr("Window"))
        self.act_minimize = QAction(tr("Minimize"), self)
        self.act_minimize.setShortcut(QKeySequence("Ctrl+M"))  # Cmd+M on macOS
        self.act_minimize.triggered.connect(self.showMinimized)
        self.act_zoom = QAction(tr("Zoom"), self)
        self.act_zoom.triggered.connect(self._toggle_zoom)
        self.act_close_window = QAction(tr("Close Window"), self)
        self.act_close_window.setShortcut(QKeySequence.Close)  # Cmd+W on macOS
        self.act_close_window.triggered.connect(self.close)
        win.addAction(self.act_minimize)
        win.addAction(self.act_zoom)
        win.addAction(self.act_close_window)
        # --- Help: replays the first-run tour ------------------------------
        help_menu = self.menuBar().addMenu(tr("Help"))
        self.act_help = QAction(tr("sushTun Help"), self)
        self.act_help.setShortcut(QKeySequence.HelpContents)
        self.act_help.triggered.connect(self.start_tour)
        help_menu.addAction(self.act_help)
        self.act_fix = help_menu.addAction(tr("Fix it for me"), self._open_doctor)
        self.act_slow = help_menu.addAction(tr("Why am I slow?"), self._open_speed)

    def _toggle_zoom(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _show_about(self) -> None:
        from .. import __version__
        QMessageBox.about(
            self, tr("About sushTun"),
            tr("Version {version}", version=__version__))

    def _edit_focused(self, kind: str) -> None:
        """Cut/Copy/Paste/Select All for the focused text field.

        Widget methods talk to Qt's own clipboard, which the elevated copy
        cannot reach on macOS, so there the session clipboard is used
        directly instead (see ui/clipboard_bridge.py).
        """
        from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QTextEdit
        widget = QApplication.focusWidget()
        if not isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit)):
            return
        if kind == "select":
            widget.selectAll()
            return
        if sys.platform == "darwin" and clipboard_bridge.elevated_on_mac():
            self._edit_focused_as_user(widget, kind)
            return
        {"cut": widget.cut, "copy": widget.copy,
         "paste": widget.paste}[kind]()

    @staticmethod
    def _edit_focused_as_user(widget, kind: str) -> None:
        """The same edit through the user's own pasteboard (elevated macOS)."""
        from PySide6.QtWidgets import QLineEdit
        if kind == "paste":
            if getattr(widget, "isReadOnly", lambda: False)():
                return
            value = clipboard_bridge.text()
            if not value:
                return
            if isinstance(widget, QLineEdit):
                widget.insert(value)
            else:
                widget.insertPlainText(value)
            return
        selected = (widget.selectedText()
                    if isinstance(widget, QLineEdit)
                    else widget.textCursor().selectedText().replace(" ", "\n"))
        if kind == "copy":
            if selected:
                clipboard_bridge.set_text(selected)
        elif kind == "cut" and selected:
            if getattr(widget, "isReadOnly", lambda: False)():
                return
            clipboard_bridge.set_text(selected)
            if isinstance(widget, QLineEdit):
                widget.del_()
            else:
                widget.textCursor().removeSelectedText()

    def _hide_window(self) -> None:
        self.hide()
        self._hidden_to_tray = True  # so a Dock click brings it back

    def _show_window(self) -> None:
        self._hidden_to_tray = False
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._refresh_status()

    def _on_application_state_changed(self, state) -> None:
        # A login launch that never showed stays in the tray until the tray
        # menu or a second launch asks for it; only a window the user hid
        # comes back on activation (Dock click, Cmd+Tab).
        if (state == Qt.ApplicationActive
                and self._hidden_to_tray and not self._quitting):
            self._show_window()

    def prepare_quit(self) -> None:
        """The app is quitting: the close that follows must not hide to the tray."""
        self._quitting = True

    def _quit(self) -> None:
        self.prepare_quit()
        QApplication.instance().quit()

    # ── self-healing: settings and helpers ----------------------------------

    def _selfheal_on(self) -> bool:
        return bool((self.settings.get("selfheal") or {}).get("enabled"))

    def _failover_on(self) -> bool:
        return bool((self.settings.get("selfheal") or {}).get("failover"))

    def _guard_held(self) -> bool:
        """The kill switch is holding the internet with no tunnel up.

        A connection that has never raised the guard reports False, which is
        the plain "nothing to hold" case.
        """
        return bool(getattr(self.conn, "guard_held", False))

    def _conn_reconnect(self, target) -> None:
        """Rebuild the tunnel on *target*: conn.reconnect when this build has
        it (it keeps the kill switch up across the swap), else the two calls."""
        reconnect = getattr(self.conn, "reconnect", None)
        if callable(reconnect):
            reconnect(target)
            return
        self.conn.disconnect()
        self.conn.connect(target)

    def _remember_candidates(self) -> None:
        """Hand the connection the best candidate addresses, for a server
        that dies mid-connection. Called off the UI thread."""
        remember = getattr(self.conn, "remember_addresses", None)
        if not callable(remember):
            return
        uid = self.conn.state.profile_uid or ""
        results = self.results.load()
        pool = self.store.list()
        picked: list[Profile] = []
        tried = [uid] if uid else []
        while len(picked) < _REMEMBER_CANDIDATES:
            pick = health.next_server(pool, results, uid, tried + [p.uid for p in picked])
            if pick is None:
                break
            picked.append(pick)
        if picked:
            remember(picked)

    def _heal_target(self):
        """What an automatic rebuild goes to.

        The tunnel's own target, captured when the connection was made -- so
        a profile a subscription refresh deleted is still rebuilt. A window
        attached to a tunnel it did not start has neither captured, and
        falls back to the connected chain or profile once.
        """
        if self._live_target is not None:
            return self._live_target
        chain = self._connected_chain
        if chain is not None and self.conn.state.chain_uid:
            return chain
        return self._connected_profile()

    def _heal_target_name(self) -> str:
        target = self._heal_target()
        name = getattr(target, "name", "") if target is not None else ""
        return str(name)

    # ── self-healing: the probe and the retry ------------------------------

    def _sync_health_timer(self) -> None:
        """Run the health tick while connected or while a retry is pending.

        Not part of _apply_polling_policy: a hidden window still has a tunnel
        to watch, and a retry that only ran while visible would stall for as
        long as the user kept the window shut. Quitting stops it for good.
        """
        want = bool(self._selfheal_on() and not self._quitting
                    and (self.conn.is_connected() or self._auto_pending))
        if want and not self._health_timer.isActive():
            self._health_timer.start(_HEALTH_MS)
        elif not want and self._health_timer.isActive():
            self._health_timer.stop()

    def _check_health(self) -> None:
        if self._busy or self._health_probing or not self._selfheal_on():
            return
        if self._measuring():
            return  # no reconnect of ours under a running speed measurement
        if self._auto_pending:
            # A retry is in flight or waiting: nothing to decide yet.
            return
        target = self._heal_target()
        if target is None:
            return
        only = serverless.is_only(target)
        # With another server to move to, a rebuild that does not help is not
        # worth spacing out: the next candidate is due now.
        fast = bool(self._failover_on() and not only
                    and not isinstance(target, (chains.Chain,
                                                chains.ResolvedChain))
                    and not self._auto_exhausted)
        self._health_probing = True
        generation = self._retry_generation

        def work():
            # A tunnel this process did not start has no child process to
            # ask, so the module-level check is what keeps a healthy one up.
            alive = bool(self.conn.xray.is_running()) or is_xray_running()
            # Serverless only has no server behind it: its own process is
            # the whole answer there, and nothing is probed.
            ok = health.probe() if alive and not only else True
            offline = False
            if not ok or not alive:
                # Nothing answered: is the machine itself offline? Asked
                # here, on the worker thread, never on the UI thread.
                try:
                    offline = network.detect_interface() is None
                except OSError:
                    offline = True
            return {"ok": bool(ok), "alive": bool(alive), "offline": offline}

        def done(result=None, error=None):
            self._health_probing = False
            if error is not None:
                return
            if self._busy or generation != self._retry_generation:
                return  # a user action owns the window now
            if not self.conn.is_connected():
                return  # the tunnel went away while it was being probed
            if result["offline"]:
                return  # offline is the machine's fault, not the server's
            self._probe_failed = not (result["ok"] and result["alive"])
            now = time.monotonic()
            decision = self._policy.on_probe(bool(result["ok"]),
                                             bool(result["alive"]), now,
                                             fast=fast)
            if decision == health.OK:
                self._after_good_probe()
            elif decision == health.RECONNECT:
                if self._failover_on() and self._policy.should_failover():
                    self._pick_failover()
                self._auto_reconnect("xray died" if not result["alive"]
                                     else "no answer")

        self._run_async(work, done)

    def _after_good_probe(self) -> None:
        """The tunnel answered: the incident is over, and a switch that was
        waiting to be announced is announced now -- it is carrying traffic."""
        if self._switch_pending:
            name = self._switch_pending
            self._switch_pending = ""
            uid = getattr(self._live_target, "uid", "")
            if uid:
                self._set_active(uid)
            self._notify(tr("Switched to {name}", name=name),
                         tr("The other server is carrying the traffic now."),
                         QSystemTrayIcon.Information)
        self._end_auto_incident()

    def _auto_reconnect(self, reason: str) -> None:
        """Rebuild the tunnel on what it is built from now.

        Never the selected row: that is how a dropped tunnel used to move the
        user to another server without asking. The target is captured when
        the connection is made, so a profile a subscription refresh deleted
        afterwards is still rebuilt.
        """
        target = self._heal_target()
        if target is None:
            return
        self._live_target = target
        self._auto_reason = reason
        self._auto_pending = True
        self._auto_stop_requested = False
        self._set_busy(True)
        self.step_label.setText(tr("Reconnecting…"))
        self._sync_health_timer()
        generation = self._retry_generation

        def work():
            try:
                self._conn_reconnect(target)
            except Exception as exc:
                # Whose fault was it? A failure with no interface at all is
                # the machine's, not the server's: the backoff still applies,
                # but the server is not judged by it. Asked here, on the
                # worker thread, never on the UI thread.
                try:
                    offline = network.detect_interface() is None
                except OSError:
                    offline = True
                raise _AttemptError(str(exc), offline) from exc
            return None

        def done(result=None, error=None):
            if generation != self._retry_generation:
                # A newer action owns the window; it clears busy itself.
                return
            if self._auto_stop_requested:
                # The user pressed Disconnect while the attempt ran: the
                # teardown they asked for comes now, not another retry. The
                # window stays busy for it, so Connect cannot start a second
                # one while the tunnel is coming down.
                self._auto_stop_requested = False
                self._policy.reset()
                self._end_auto_incident()
                self._set_busy(True)
                self.step_label.setText(tr("Disconnecting..."))
                self._run_async(self.conn.disconnect, self._on_conn_done)
                return
            # Whatever happened, this attempt no longer owns the window: the
            # next one must not find the button stuck busy.
            self._set_busy(False)
            if error is None:
                self._policy.on_reconnect_ok(time.monotonic())
                self._after_auto_connect()
                return
            # Whose fault? A failure on a machine with no interface is not
            # evidence against the server: the backoff still runs, but the
            # server is not judged by it.
            offline = bool(getattr(error, "offline", False))
            self._policy.on_reconnect_failed(time.monotonic(),
                                             server_fault=not offline)
            self._notify_retry()
            if self._failover_on() and self._policy.should_failover():
                self._pick_failover()
            # Always: a switch that found nothing still has to come back.
            # Every candidate has failed: the 5 s delays are done, so the
            # rebuild is spaced by the minute instead.
            self._schedule_retry(generation,
                                 delay_s=60.0 if self._auto_exhausted else None)

        self._run_async(work, done)

    def _notify_retry(self) -> None:
        """One tray message per incident, not one per attempt."""
        if self._auto_notified:
            return
        self._auto_notified = True
        name = self._heal_target_name()
        self._notify("sushTun",
                     tr("Reconnecting to {name}…", name=name) if name
                     else tr("Reconnecting…"),
                     QSystemTrayIcon.Warning)

    def _schedule_retry(self, generation: int, delay_s: float | None = None) -> None:
        now = time.monotonic()
        due = self._policy.next_attempt_at
        if due is None:
            # A switch reset the schedule: the new server still gets its
            # first delay, or the app would sit offline forever.
            due = now + (delay_s if delay_s is not None else health._BACKOFF_S[0])
        elif delay_s is not None:
            # The backoff still runs, but never shorter than the floor the
            # caller asked for: every candidate has already failed.
            due = max(due, now + delay_s)
        delay_ms = max(0, int(round((due - now) * 1000)))
        self._auto_pending = True
        self._sync_health_timer()
        # Guarded by the generation: a user action during the wait cancels it.
        QTimer.singleShot(delay_ms, lambda: self._fire_retry(generation))

    def _fire_retry(self, generation: int) -> None:
        if not shiboken6.isValid(self):
            return  # the timer outlived the window
        if generation != self._retry_generation or self._busy:
            return
        if self._measuring():
            QTimer.singleShot(5000, lambda: self._fire_retry(generation))
            return
        self._auto_reconnect(self._auto_reason)

    def _end_auto_incident(self) -> None:
        """A good probe or a user action: the incident is over."""
        self._auto_pending = False
        self._auto_reason = ""
        self._auto_notified = False
        self._auto_tried = []
        self._auto_exhausted = False
        self._switch_pending = ""
        self._retry_generation += 1
        self._sync_health_timer()

    def _cancel_auto_retries(self) -> None:
        """A user Connect/Disconnect/Quit cancels the pending attempt."""
        self._retry_generation += 1
        self._auto_pending = False
        self._auto_reason = ""
        self._auto_notified = False
        self._auto_tried = []
        self._auto_exhausted = False
        self._switch_pending = ""
        self._policy.reset()
        self._sync_health_timer()

    def _pick_failover(self) -> None:
        """Move to the best other server, or back home when there is none.

        A chain has no single server to switch, and neither has Serverless
        only; conn.state is empty by now (a failed attempt cleared it), so
        the decision is the target's own type.
        """
        target = self._live_target
        if isinstance(target, (chains.Chain, chains.ResolvedChain)):
            return
        if serverless.is_only(target):
            return
        current_uid = getattr(target, "uid", None)
        if current_uid is not None and current_uid not in self._auto_tried:
            self._auto_tried.append(current_uid)
        pick = health.next_server(self.store.list(), self.results.load(),
                                  current_uid, self._auto_tried)
        self._policy.on_switch()
        self._auto_notified = False
        if pick is None:
            # Every candidate has been tried and none carries traffic: go
            # home to the server the user chose, and let the wait grow again.
            self._auto_tried = []
            self._switch_pending = ""
            self._auto_exhausted = True
            if self._chosen_target is not None:
                self._live_target = self._chosen_target
            return
        self._live_target = pick
        # The message waits for the tunnel that is actually carrying traffic:
        # a switch that fails would otherwise name a server carrying nothing.
        self._switch_pending = pick.name

    def _after_auto_connect(self) -> None:
        """The tunnel is back on its own reconnect: bring the window in line.

        The incident is NOT ended here: only a good probe or a user action
        ends it, because the tunnel that just came up has proven nothing.
        """
        self._auto_pending = False
        self._reset_steering()
        self._apply_polling_policy()
        self._refresh_status()
        self._reload_chains()
        self._after_connect()

    # ── the Routes page's state ───────────────────────────────────────────

    def _routes_facts(self) -> routes_state.Facts:
        """What the Routes map draws, from what the window already knows.

        Every field comes from the app's own records: the connection's state,
        the lane store, the saved local proxies and site routes, the routing
        settings and this machine's network. Nothing is invented here."""
        # Exactly what the status card shows: the tunnel that is carrying
        # traffic while it is up, else the selected server.
        profile = self._connected_profile() or self._active_profile()
        ping = None
        results = self.results.load()
        steering = self._auto_steering()
        chosen = steering.chooser.current if steering else None
        if profile is not None:
            delay = (results.get(profile.uid) or {}).get("delay_ms")
            if isinstance(delay, (int, float)) and not isinstance(delay, bool):
                ping = float(delay)
        lanes = tuple(self.lane_store.list())
        said = {rec.uid: ovpnrun.status(rec.uid) for rec in lanes
                if rec.kind == "openvpn"}
        return routes_state.Facts(
            connected=self.conn.is_connected(),
            connecting=self._busy,
            dropped=(self.conn.is_connected() and self.conn.killswitch_active
                     and not self._xray_running),
            profile=profile,
            ping_ms=ping,
            country=(self.profiles.model.country_of(profile.uid)
                     if profile is not None else ""),
            lanes=lanes,
            lane_states={uid: status.state for uid, status in said.items()},
            lane_reasons={uid: status.reason for uid, status in said.items()},
            running_lanes=self._running_lanes,
            auto_count=len(autoroute.pick_candidates(
                self.store.list(), results, core_cfg=self.settings.get("core"))),
            auto_tags=steering.chooser.candidates if steering else (),
            auto_server=self._tag_server(chosen) if chosen else "",
            apps_off=self.conn.is_connected() and getattr(self.conn, "apps_off", False),
            proxy_items=tuple(self.settings.get("local_proxies") or []),
            site_items=tuple(self.settings.get("site_routes") or []),
            get_profile=self.store.get,
            routing=copy.deepcopy(self.settings.get("routing") or {}),
            strict=copy.deepcopy(self.settings.get("strict") or {}),
            lan_subnets=tuple(self._machine.lan_subnets),
            foreign_routes=tuple(self._machine.foreign_routes),
            server_ips=tuple(rec.server_ip for rec in lanes if rec.server_ip),
            hotspot_on=bool((self.settings.get("gateway") or {}).get("enabled")),
        )

    # ── the automatic server ──────────────────────────────────────────────

    def _reset_steering(self) -> None:
        """A new connection, or none: the automatic choice is forgotten."""
        self._warp_down_since, self._warp_said = None, False
        self._steering, self._steering_read = None, False
        self.routes_page.clear_news()

    def _auto_steering(self) -> autoroute.Steering | None:
        """This connection's Steering, from one read of the config it runs."""
        if not self._steering_read and not self._busy and self.conn.is_connected():
            self._steering_read = True
            tags = _running_candidates()
            self._steering = autoroute.Steering(tags) if tags else None
        return self._steering

    def _tag_server(self, tag: str) -> str:
        """The name of the server behind an outbound tag. O(servers)."""
        if tag == "proxy":
            profile = self._connected_profile() or self._active_profile()
        else:
            profile = next((p for p in self.store.list()
                            if siteroutes.outbound_tag(p) == tag), None)
        return (profile.name or profile.address) if profile is not None else ""

    def _announce_auto(self, decision: autoroute.Decision) -> None:
        """The line shows the new server, and one quiet line says why."""
        self._draw_routes()
        if decision.kind != "all_down" and self.routes_page.can_undo():
            return  # the map already says it; the user's Undo stays
        text = tr(decision.reason)
        server = self._routes_facts_drawn.auto_server
        if decision.tag is not None and server:
            text = f"{text} {tr('Now on {server}', server=server)}."
        self.routes_page.show_news(text, test=decision.kind == "all_down")

    def _test_my_servers(self) -> None:
        """The existing real delay test, over every saved server."""
        uids = [p.uid for p in self.store.list()]
        if uids and self._test_cancel is None:
            self._routes_testing = True
            self.routes_page.show_news(tr("Testing your servers…"))
            self._start_test(uids, True)

    def _refresh_routes(self) -> None:
        """Read this machine's network off the UI thread, then draw the map.

        Both reads run commands (netview shells out), so they go to a worker;
        `build()` and `set_state()` stay on the UI thread, in the callback.
        A failed read leaves the last machine and snapshot standing: a line
        drawn from stale facts beats a line that vanishes."""
        def work():
            return machine_mod.lanes_input(), netview.snapshot()

        def done(result=None, error=None):
            if result is not None:
                self._machine, self._routes_snapshot = result
                self._draw_routes()

        # What the app knows already is drawn now: the read takes a second or
        # two on a slow machine, and the map must not stay empty or old.
        self._draw_routes()
        self._run_async(work, done)

    def _draw_routes(self) -> None:
        facts = self._routes_facts()
        self._routes_facts_drawn = facts
        self.routes_page.set_state(
            routes_state.build(facts, self._routes_snapshot))
        self.routes_page.set_sites(self.settings.get("site_routes") or [])
        self.routes_page.set_facts(
            facts, lambda: [(p.uid, p.name or p.address) for p in self.store.list()])
        self._sync_reconnect_bar(facts)
        self._routes_drawn = self._routes_live()
        # The open lane learned its ranges meanwhile: the panel shows them.
        panel = self.routes_page.panel
        old = panel.record
        new = next((rec for rec in facts.lanes if old is not None
                    and rec.uid == old.uid), None)
        if new is not None and new.learned != old.learned \
                and not panel.isHidden() and panel.key == "lane:" + new.uid:
            self.routes_page.select(panel.key, new)

    def _routes_live(self) -> tuple:
        """What can change on the map by itself, without a click."""
        return (self.conn.is_connected(), self._busy, self._xray_running,
                ovpnrun.statuses())

    def _follow_lanes(self) -> None:
        """Redraw the open map when a tunnel came up, dropped or was refused."""
        if self._current_page == PAGE_ROUTES and self._routes_live() != self._routes_drawn:
            self._draw_routes()

    def _sync_reconnect_bar(self, facts: routes_state.Facts) -> None:
        """The quiet bar on the Routes page: up while the saved lanes are not
        what the running tunnel carries, and gone after a connect, a
        disconnect or a reconnect that made them match. It never reconnects
        by itself -- only its own button does."""
        self.routes_page.show_reconnect_bar(routes_state.lanes_differ(facts))

    def _remember_running_lanes(self) -> None:
        """Snapshot the saved lanes for the quiet bar, after a connect, a
        reconnect or a disconnect has landed: while nothing is connected there
        is nothing to be behind, so the reference is dropped."""
        if self.conn.is_connected():
            self._running_lanes = routes_state.running_lanes_of(
                self.lane_store.list())
        else:
            self._running_lanes = None

    def _line_record(self, key: str):
        """The saved lane behind a `lane:<uid>` line, else None. The page does
        not read the store: the window hands the record over."""
        if not key.startswith("lane:"):
            return None
        return self.lane_store.get(key[len("lane:"):])

    def _select_line(self, key: str) -> None:
        """A line was clicked on the map: open its details. The page hands
        the panel every saved lane through `laneRecordsRequested`, after the
        body is built."""
        self.routes_page.select(key, self._line_record(key))

    def _set_lane_enabled(self, key: str, enabled: bool) -> None:
        """The panel's switch: save the lane's new state, then redraw."""
        record = self._line_record(key)
        if record is None:
            return
        record.enabled = enabled
        self.lane_store.save(record)
        self._refresh_routes()

    def _save_lane_wants(self, key: str, _text: str) -> None:
        """The panel's range field or a range's remove button: save the lane's
        ranges, then redraw. The panel already put the change on the record
        it holds; this saves that same record by uid."""
        record = self.routes_page.panel.record
        if record is None or "lane:" + record.uid != key:
            record = self._line_record(key)
        if record is None:
            return
        self.lane_store.save(record)
        self._refresh_routes()

    def _save_lane_color(self, key: str, _color: str) -> None:
        """The panel's colour swatch: save the lane's colour, then redraw."""
        record = self._line_record(key)
        if record is None:
            return
        record.color = _color
        self.lane_store.save(record)
        self._refresh_routes()

    def _delete_lane(self, key: str) -> None:
        """The panel's Delete: ask once, then save and redraw."""
        record = self._line_record(key)
        if record is None:
            return
        if QMessageBox.question(
            self, tr("Delete"),
            tr("Delete '{name}'?", name=record.name or record.uid)) \
                != QMessageBox.Yes:
            return
        self.lane_store.delete(record.uid)
        self._refresh_routes()

    def _open_line_page(self, page: str) -> None:
        """The panel's button to a page that owns the line."""
        self._show_page(_PAGE_NAMES[page])

    # ── the site routes' drop ─────────────────────────────────────────────

    def _save_site_routes(self, items: list, receipt: str) -> None:
        """A drop on a line. The running tunnel is left alone: only the
        receipt's own button reconnects."""
        before = copy.deepcopy(self.settings.get("site_routes") or [])
        self._site_undo = [*self._site_undo[-19:], (before, copy.deepcopy(items))]
        self._store_site_routes(items, receipt)

    def _undo_site_routes(self) -> None:
        """Back to the list from before the last drop, one press at a time. A
        list that was changed elsewhere since then is never overwritten."""
        if not self._site_undo:
            return
        before, after = self._site_undo.pop()
        if (self.settings.get("site_routes") or []) != after:
            self._site_undo = []
            self.routes_page.show_receipt(
                tr("Your sites were changed since then, so nothing was put back."),
                undo=False)
            return
        self._store_site_routes(before, tr("Put back."))

    def _store_site_routes(self, items: list, receipt: str) -> None:
        self.settings["site_routes"] = items
        app_settings.save(self.settings)
        self._reload_badges()
        self._refresh_routes()
        self.routes_page.show_receipt(receipt, self.conn.is_connected(),
                                      undo=bool(self._site_undo))

    # ── adding a tunnel ───────────────────────────────────────────────────

    def _add_line(self, kind: str) -> None:
        """The Routes page's "+" menu. "file" opens the tunnel dialog; "link"
        and "qr" are the existing Import dialog, whose own tabs already do
        both (its Link tab parses share text, its QR tab reads a picture)."""
        if kind == "file":
            self._add_tunnel(None)
            return
        self._import()

    def _add_line_file(self, path: str) -> None:
        """A file dropped on the page: the tunnel dialog when it is one of
        ours, and the existing Import otherwise."""
        from .lane_dialog import is_tunnel_file

        if is_tunnel_file(Path(path)):
            self._add_tunnel(Path(path))
            return
        self._import()

    def _add_tunnel(self, path: Path | None) -> None:
        """The tunnel dialog: one file, read once, then the record.

        `path` is what the user dropped or picked already -- a `.conf` with an
        [Interface] or a `.ovpn`. Without one the dialog's own Choose button
        asks for it. The dialog reads the file itself, off the UI thread; this
        only opens it and takes what it saved."""
        from .lane_dialog import LaneDialog

        dlg = LaneDialog(parent=self)
        if path is not None:
            dlg.open_file(path)
        accepted = bool(dlg.exec())
        record = dlg.result_record
        dlg.deleteLater()  # exec() leaves it parked under the window
        if not accepted or record is None:
            return
        if dlg.as_main_server:
            self._tunnel_as_main(record)
            return
        self.lane_store.save(record)
        self._refresh_routes()
        # The new line is the one on screen, with its details open.
        self.routes_page.select("lane:" + record.uid,
                                self.lane_store.get(record.uid))

    def _tunnel_as_main(self, record) -> None:
        """"Use as main server": the existing Import path for a WireGuard
        .conf. The record's own .conf text becomes a Profile, so the Servers
        list gets it exactly as an import did."""
        from ..core import importer

        text = str(record.profile.get("conf", "")) if isinstance(record.profile, dict) else ""
        try:
            profile = importer.parse_wg_conf(text)
        except ValueError as exc:
            QMessageBox.warning(self, tr("Add a tunnel"), str(exc))
            return
        profile.name = record.name or profile.name
        self.store.save(profile)
        if not self.store.active_uid():
            self.store.set_active(profile.uid)
        self._reload_profiles()
        self.step_label.setText(tr("Imported {n} server(s).", n=1))
        self._refresh_routes()

    # ── page switching ────────────────────────────────────────────────────

    def _show_page(self, index: int) -> None:
        if index == self._current_page:
            return
        # dirty page guard for routing / dns
        # The stack holds a scroll area for Routing/DNS, not the page itself.
        old_page = self._page_widgets[self._current_page]
        if (hasattr(old_page, "is_dirty") and old_page.is_dirty()
                and not confirm_leave(old_page, self)):
            self.sidebar.set_current_page(self._current_page)
            return
        self._current_page = index
        self._place_connection_card(index)
        self._stack.setCurrentIndex(index)
        self.sidebar.set_current_page(index)
        self._update_page_ui(index)
        if index == PAGE_NETWORK:
            # The page puts its own read on the worker thread (open()); the
            # window only supplies the runner. Never polled in the background.
            self.network_page.open()
        if index == PAGE_ROUTES:
            self._refresh_routes()
            self._maybe_show_first_use()

    def _update_page_ui(self, index: int) -> None:
        titles = {
            PAGE_SERVERS: tr("Servers"),
            PAGE_SUBS: tr("Subscriptions"),
            PAGE_ROUTING: tr("Routing"),
            PAGE_DNS: tr("DNS"),
            PAGE_ACTIVITY: tr("Activity"),
            PAGE_NETWORK: tr("Network"),
            PAGE_CHAINS: tr("Chains"),
            PAGE_ROUTES: tr("Routes"),
        }
        self.toolbar.title.setText(titles.get(index, ""))
        self.toolbar.filter_edit.setVisible(index == PAGE_SERVERS)
        self._refresh_status_subtitle()

    def _refresh_status_subtitle(self) -> None:
        connected = self.conn.is_connected()
        profile = self._connected_profile()
        plan = self._connected_chain if connected and self.conn.state.chain_uid else None
        pix = None
        # Kill switch: the tunnel process died while the connection is still
        # recorded, so the blackholes are now holding the internet. Say so in
        # red instead of the calm "Connected" line.
        dropped = (connected and self.conn.killswitch_active
                   and not self._xray_running)
        # A retry is pending, or the guard is deliberately held with no
        # tunnel: the app is working on bringing it back. Say that instead of
        # "Disconnected", which would read as "you are not connected at all".
        # Both are read defensively: the connection may be a stub and the
        # window may be a namespace without the retry bookkeeping.
        guard = bool(getattr(self.conn, "guard_held", False))
        pending = bool(getattr(self, "_auto_pending", False))
        retry = pending or (guard and bool(getattr(self, "_busy", False)))
        dropped = dropped or (guard and not retry)
        if retry:
            text = (tr("Reconnecting… internet is blocked until the VPN is back.")
                    if guard else tr("Connection lost. Reconnecting…"))
        elif dropped:
            text = tr("VPN dropped: internet is blocked. Reconnect, or press "
                      "Disconnect to restore normal internet.")
        elif connected and profile:
            text = ltr(tr("Connected · {server}",
                          server=plan.name if plan else profile.name))
            pix = flag_pixmap(self.profiles.model.country_of(profile.uid), 16, 12)
        else:
            text = tr("Disconnected")
        # Every status tick lands here: skip the setText/setPixmap (and the
        # repaint each triggers) when nothing actually changed.
        if self.toolbar.subtitle.text() != text:
            self.toolbar.subtitle.setText(text)
        err = dropped or (retry and guard)
        if err != self._subtitle_dropped:
            self._subtitle_dropped = err
            self.toolbar.subtitle.setStyleSheet(
                f"font-size:11px; color:{ERR if err else MUTED}; "
                "background:transparent;")
        if pix is not self._subtitle_pix:
            self._subtitle_pix = pix
            self.toolbar.subtitle_flag.setVisible(pix is not None)
            if pix is not None:
                self.toolbar.subtitle_flag.setPixmap(pix)

    # ── profiles ----------------------------------------------------------

    def _reload_profiles(self) -> None:
        profiles = self.store.list()
        self.results.prune([p.uid for p in profiles])
        self.profiles.set_results(self.results.load())
        self.profiles.set_sub_names(
            {s.uid: s.name for s in self.subs.list()})
        self.profiles.set_profiles(profiles, self.store.active_uid())
        self._reload_badges()
        self._rebuild_servers_tray_menu()
        self._reload_chains(profiles)

    def _connected_profile(self) -> Profile | None:
        """The profile the running tunnel was built from, when it is known.

        A connection made by a build that did not record it falls back to the
        active profile, which is what the window always showed before."""
        if not self.conn.is_connected():
            return None
        uid = self.conn.state.profile_uid
        if uid == serverless.ONLY_UID:
            profile = serverless.only_profile()
            profile.name = tr("Serverless only")
            return profile
        return self.store.get(uid) if uid else self._active_profile()

    def _active_profile(self) -> Profile | None:
        uid = self.store.active_uid() or self.profiles.current_uid()
        return self.store.get(uid) if uid else None

    def _import(self) -> None:
        # Local import: the dialogs (with importer/geo/updates behind them)
        # open from slots, never at launch. Looked up on the module (not
        # imported by name) so tests can interpose a fake dialog.
        from . import dialogs

        dlg = dialogs.ImportDialog(self)
        accepted = bool(dlg.exec())
        dlg.deleteLater()  # exec() leaves it parked under the window
        if not accepted:
            return
        if dlg.subscription_url:
            self._keep_as_subscription(dlg.subscription_url)
            return
        fresh, skipped = _drop_duplicates(dlg.profiles, self.store.list())
        if not fresh:
            if skipped:
                self.step_label.setText(
                    tr("Skipped {n} duplicate server(s) — already in the list.",
                       n=skipped))
            return
        first = None
        for p in fresh:
            self.store.save(p)
            first = first or p
        if first and not self.store.active_uid():
            self.store.set_active(first.uid)
        self._reload_profiles()
        if skipped:
            self.step_label.setText(
                tr("Imported {n} server(s), skipped {skipped} duplicate(s).",
                   n=len(fresh), skipped=skipped))

    def _edit(self, uid: str) -> None:
        profile = self.store.get(uid)
        if not profile:
            return
        from .dialogs import ProfileEditDialog

        dlg = ProfileEditDialog(profile, self)
        accepted = bool(dlg.exec())
        dlg.deleteLater()  # exec() leaves it parked under the window
        if accepted:
            self.store.save(dlg.result_profile())
            self._reload_profiles()

    def _duplicate(self, uid: str) -> None:
        profile = self.store.get(uid)
        if not profile:
            return
        clone = copy.deepcopy(profile)
        clone.uid = Profile().uid
        clone.name = f"{profile.name} copy"
        clone.sub_uid = ""
        self.store.save(clone)
        self._reload_profiles()

    def _delete(self, uid: str) -> None:
        profile = self.store.get(uid)
        if not profile:
            return
        if QMessageBox.question(self, tr("Delete"),
                                tr("Delete '{name}'?", name=profile.name)) \
                == QMessageBox.Yes:
            self.store.delete(uid)
            self._reload_profiles()

    def _delete_many(self, uids: list) -> None:
        if QMessageBox.question(self, tr("Delete"),
                                tr("Delete {n} server(s)?", n=len(uids))) \
                == QMessageBox.Yes:
            self.store.delete_many(uids)
            self._reload_profiles()

    def _set_active(self, uid: str) -> None:
        self.store.set_active(uid)
        self.profiles.set_active(uid)
        self._rebuild_servers_tray_menu()
        # A click in the server table lands here too, and used to change the
        # active server in silence: the tunnel kept carrying the old one while
        # the status card already showed the new one's address. Only a server
        # other than the one actually connected needs a reconnect.
        if self.conn.is_connected():
            if uid != self.conn.state.profile_uid:
                if self.conn.state.profile_uid == serverless.ONLY_UID:
                    self._reconnect_to_active = True
                self._needs_reconnect(tr("Active server changed"))
            else:
                self.status_card.hide_reconnect()
                self.step_label.setText("")
        self._refresh_status()

    def _activate_from_tray(self, uid: str) -> None:
        self._set_active(uid)

    def _paste_import(self) -> None:
        text = clipboard_bridge.text()
        if not text.strip():
            return
        url = sub_mod.subscription_url(text)
        if url:
            self._keep_as_subscription(url)
            return
        # Local import: the share-link parser is only needed for a paste, and
        # importing it at module top would load it on every startup.
        from ..core import importer

        try:
            profiles = importer.parse_share_text(text)
        except Exception:
            # A hostile clipboard line must never raise out of this Qt slot
            # (a paste would silently die with a traceback); report it the
            # same way as any other unimportable content.
            profiles = []
        fresh, skipped = _drop_duplicates(profiles, self.store.list())
        if not fresh:
            if skipped:
                self.step_label.setText(
                    tr("Skipped {n} duplicate server(s) — already in the list.",
                       n=skipped))
            else:
                self.step_label.setText(
                    tr("Clipboard has no importable server link."))
            return
        for p in fresh:
            self.store.save(p)
        if not self.store.active_uid():
            self.store.set_active(fresh[0].uid)
        self._reload_profiles()
        if skipped:
            self.step_label.setText(
                tr("Imported {n} server(s), skipped {skipped} duplicate(s).",
                   n=len(fresh), skipped=skipped))
        else:
            self.step_label.setText(
                tr("Imported {n} server(s).", n=len(fresh)))

    # ── speed test --------------------------------------------------------

    def _start_test(self, uids: list, real: bool) -> None:
        if self._test_cancel is not None:
            return
        profiles = [p for uid in uids if (p := self.store.get(uid))]
        if not profiles:
            return
        if self._measuring():
            self.step_label.setText(tr("Wait for the speed measurement to finish."))
            return
        self._test_delays = {}
        cancel = threading.Event()
        self._test_cancel = cancel
        self.profiles.set_testing(True)
        cfg = self.settings.get("speedtest", {})

        def work():
            if real:
                iface = network.detect_interface()
                if iface is None:
                    raise ValueError(tr("no active internet interface"))
                speedtest.real_delay_all(
                    profiles, self._emit_test_result, cancel,
                    url=cfg.get("url", "https://www.google.com/generate_204"),
                    timeout=cfg.get("timeout_s", 10),
                    batch_size=cfg.get("batch_size", 50),
                    iface_alias=iface.alias,
                    connected=self.conn.is_connected(),
                    mode=cfg.get("mode", "warm"),
                    on_detail=self.testDetailReceived.emit)
            else:
                speedtest.tcping_all(profiles, self._emit_test_result, cancel)

        def done(result=None, error=None):
            self._test_cancel = None
            self.profiles.set_testing(False)
            text = (tr("Test failed: {error}", error=error)
                    if error else tr("Test finished."))
            self.step_label.setText(text)
            if self._routes_testing:
                self._routes_testing = False
                self.routes_page.show_news(text)
            self._draw_routes()  # tested servers may open the automatic line
            if self._offer_other:
                self._offer_other = False
                if not cancel.is_set():
                    self._offer_best_other()

        self._run_async(work, done)

    def _emit_test_result(self, uid: str, delay, error) -> None:
        self.testResultReceived.emit(uid, delay, error)

    def _cancel_test(self) -> None:
        if self._test_cancel is not None:
            self._test_cancel.set()

    def _on_test_result(self, uid: str, delay, error) -> None:
        if isinstance(delay, (int, float)) and not error:
            self._test_delays[uid] = delay
        skipped = speedtest.is_skipped(error)
        self.results.set(uid, delay_ms=delay, error=error, skipped=skipped)
        self.profiles.update_result(uid, delay, error, skipped)
        self._rebuild_servers_tray_menu()

    def _on_test_detail(self, uid: str, fields: dict) -> None:
        self.results.set(uid, **fields)
        self.profiles.update_detail(uid, fields)
        if "country" in fields:
            self._refresh_status_subtitle()
            self._show_exit_of_connected()
            self._refresh_tray()

    def _detect_exit_after_connect(self) -> None:
        chain_uid = self.conn.state.chain_uid
        uid = self.conn.state.profile_uid or self.store.active_uid()
        if not uid:
            return

        def work():
            from ..core import geo_exit

            return geo_exit.detect(None, 8.0)

        def done(result=None, error=None):
            if result:
                if chain_uid:
                    if self.conn.is_connected() and self.conn.state.chain_uid == chain_uid:
                        self._chain_exit = (chain_uid, result)
                        self._show_exit_of_connected()
                        self._refresh_tray()
                else:
                    self.exitDetected.emit(uid, result)

        self._run_async(work, done)

    def _on_exit_detected(self, uid: str, info) -> None:
        if uid == serverless.ONLY_UID:
            # No stored profile to write to; the header still shows the flag.
            self._only_exit = info.country
            self._refresh_status_subtitle()
            self._show_exit_of_connected()
            self._refresh_tray()
            return
        fields = {"country": info.country, "exit_ip": info.ip}
        self.results.set(uid, **fields)
        self.profiles.update_detail(uid, fields)
        self._refresh_status_subtitle()
        self._show_exit_of_connected()
        self._refresh_tray()

    def _show_exit_of_connected(self) -> None:
        uid = self.conn.state.chain_uid if self.conn.is_connected() else ''
        if uid:
            detected = getattr(self, '_chain_exit', None)
            report = self.chain_results.get(uid) or {}
            country = detected[1].country if detected and detected[0] == uid else report.get('country')
            self.status_card.set_exit(country)
            from ..core import geo_exit
            from ..i18n import current
            if country:
                self.status_card._set_meta('country', tr('Exits in {country}',
                    country=geo_exit.country_name(country, current())))
            return
        profile = self._connected_profile()
        if profile and serverless.is_only(profile):
            self.status_card.set_exit(getattr(self, "_only_exit", None))
            return
        self.status_card.set_exit(
            self.profiles.model.country_of(profile.uid) if profile else None)

    def _use_fastest(self, uid: str) -> None:
        profile = self.store.get(uid)
        self.store.set_active(uid)
        self._reload_profiles()
        name = profile.name if profile else ""
        if self.conn.is_connected():
            self._needs_reconnect(
                tr("Active server set to {name}", name=name))
        else:
            self.step_label.setText(
                tr("Active server set to {name}.", name=name))

    def _remove_failed(self) -> None:
        active = self.store.active_uid()
        failed = []
        for p in self.store.list():
            if p.uid == active:
                continue
            r = self.results.get(p.uid) or {}
            if r.get("error") and not r.get("skipped"):
                failed.append(p)
        if not failed:
            self.step_label.setText(tr("No failed servers to remove."))
            return
        if QMessageBox.question(
            self, tr("Remove failed"),
            tr("Remove {n} failed server(s)?", n=len(failed))) \
                == QMessageBox.Yes:
            for p in failed:
                self.store.delete(p.uid)
            self._reload_profiles()

    def _remove_duplicates(self) -> None:
        active = self.store.active_uid()
        seen: dict[tuple, Profile] = {}
        to_delete: list[str] = []
        for p in self.store.list():
            key = ((p.protocol or "").lower(), p.address, p.port, p.id)
            keeper = seen.get(key)
            if keeper is None:
                seen[key] = p
                continue
            if p.uid == active:
                to_delete.append(keeper.uid)
                seen[key] = p
            else:
                to_delete.append(p.uid)
        if not to_delete:
            self.step_label.setText(tr("No duplicate servers to remove."))
            return
        if QMessageBox.question(
            self, tr("Remove duplicates"),
            tr("Remove {n} duplicate server(s)?", n=len(to_delete))) \
                == QMessageBox.Yes:
            for uid in to_delete:
                self.store.delete(uid)
            self._reload_profiles()

    # ── subscriptions -----------------------------------------------------

    def _reload_subs(self) -> None:
        subs_list = self.subs.list()
        self.subs_panel.set_subscriptions(subs_list)
        self.sidebar_subs.set_subscriptions(subs_list)
        self.sidebar.set_subscription_count(len(subs_list))

    def _add_sub(self) -> None:
        from .dialogs import SubscriptionEditDialog

        dlg = SubscriptionEditDialog(sub_mod.Subscription(), self)
        accepted = bool(dlg.exec())
        dlg.deleteLater()  # exec() leaves it parked under the window
        if not accepted:
            return
        sub = dlg.result_subscription()
        self.subs.save(sub)
        self._reload_subs()
        self._refresh_sub(sub.uid)

    def _keep_as_subscription(self, url: str) -> None:
        """A subscription URL pasted into Import (or the clipboard) becomes a
        subscription, not a one-off import: its servers change, and fetching it
        once would leave them to go stale. The refresh below does the download
        off the UI thread and reports its own errors."""
        import urllib.parse

        host = urllib.parse.urlsplit(url).hostname or ""
        sub = sub_mod.Subscription(url=url, name=host or sub_mod.Subscription().name)
        self.subs.save(sub)
        self._reload_subs()
        self._refresh_sub(sub.uid)

    def _edit_sub(self, uid: str) -> None:
        sub = next((s for s in self.subs.list() if s.uid == uid), None)
        if not sub:
            return
        from .dialogs import SubscriptionEditDialog

        dlg = SubscriptionEditDialog(sub, self)
        accepted = bool(dlg.exec())
        dlg.deleteLater()  # exec() leaves it parked under the window
        if accepted:
            self.subs.save(dlg.result_subscription())
            self._reload_subs()

    def _refresh_sub(self, uid: str) -> None:
        sub = next((s for s in self.subs.list() if s.uid == uid), None)
        if not sub:
            return
        self.step_label.setText(
            tr("Refreshing {name}…", name=sub.name))

        def done(result=None, error=None):
            if error:
                from ..core import tls  # lazy: keeps ssl out of startup

                text = tr("Subscription refresh failed: {error}", error=error)
                if tls.needs_ca_hint(error):
                    text += "\n" + tr(
                        "No trusted CA certificates were found on this system. "
                        "Install the ca-certificates package or set SSL_CERT_FILE.")
                self.step_label.setText(text)
            else:
                self.step_label.setText(tr("Subscription updated."))
            self._reload_subs()
            self._reload_profiles()
            self._check_alerts()

        self._run_async(lambda: sub_mod.refresh(sub, self.store, self.subs),
                        done)

    def _delete_sub(self, uid: str) -> None:
        if QMessageBox.question(self, tr("Delete"),
                                tr("Delete subscription and its profiles?")) \
                == QMessageBox.Yes:
            self.subs.delete(uid, self.store)
            self._reload_subs()
            self._reload_profiles()

    def _update_all_subs(self) -> None:
        subs = [s for s in self.subs.list() if s.enabled]
        if not subs:
            self.step_label.setText(tr("No enabled subscriptions to update."))
            return
        self.step_label.setText(
            tr("Updating 0 of {n} subscriptions…", n=len(subs)))

        def work():
            updated = 0
            first_error: str | None = None
            for sub in subs:
                try:
                    sub_mod.refresh(sub, self.store, self.subs)
                    updated += 1
                except Exception as exc:
                    if first_error is None:
                        first_error = str(exc)
            return updated, len(subs), first_error

        def done(result=None, error=None):
            if error:
                self.step_label.setText(
                    tr("Update all failed: {error}", error=error))
            else:
                updated, total, first_error = result
                msg = tr("Updated {n} of {total} subscriptions.",
                         n=updated, total=total)
                if first_error:
                    msg += " " + tr("First error: {error}", error=first_error)
                self.step_label.setText(msg)
            self._reload_subs()
            self._reload_profiles()
            self._check_alerts()

        self._run_async(work, done)

    def _auto_refresh_subs(self) -> None:
        global_hours = self.settings.get("alerts", {}) \
            .get("auto_refresh_hours", 6)
        now = time.time()
        for sub in self.subs.list():
            try:
                if sub_mod.is_due(sub, global_hours, now):
                    self._refresh_sub(sub.uid)
            except Exception:
                # One hostile stored entry (e.g. restored from a backup)
                # must never stop the others from refreshing on this tick.
                continue

    # ── alerts / updates --------------------------------------------------

    def _check_alerts(self) -> None:
        cfg = self.settings.get("alerts", {})
        triggered = []
        for sub in self.subs.list():
            for alert in alerts.evaluate(sub, cfg):
                if self.throttle.allow(alert.key):
                    triggered.append(alert)
        if not triggered:
            return
        level = ("critical"
                 if any(a.level == "critical" for a in triggered)
                 else "warning")
        # Amounts like "22.0 GB" and "22%" keep their order inside an RTL
        # sentence only when each value is isolated.
        message = "  •  ".join(
            tr(a.template, **{k: ltr(str(v)) for k, v in a.params.items()})
            if a.template else a.message
            for a in triggered)
        self.alert_banner.show_alert(level, message)
        self._notify("sushTun", message,
                     QSystemTrayIcon.Critical
                     if level == "critical"
                     else QSystemTrayIcon.Warning)

    # ── security alerts: tunnel drop + leak check --------------------------

    def _check_security_alerts(self) -> None:
        """Push a tray notification for each safety incident, once per
        incident.

        The red status line (kill switch) is the existing subtitle and is left
        alone here. This only adds the OS notification: an alert key notifies
        when it first becomes active, stays quiet while it persists, and
        notifies again if it clears and reappears (a new incident). Leak-check
        findings additionally honour leakcheck.notify; the tunnel drop is a
        safety alert and always notifies.
        """
        connected = self.conn.is_connected()
        if not connected:
            # Disconnected: no incident can be active; forget what we told.
            self._security_notified = set()
            return
        alerts_now = alerts.current_alerts(
            state_connected=True,
            xray_running=self._xray_running,
            verdict=self._leak_verdict,
            dns_audit=self._leak_dns_audit,
            ipv6_audit=self._leak_ipv6_audit,
        )
        active = {a.key for a in alerts_now}
        new = active - self._security_notified
        self._security_notified = active
        if not new:
            return
        for a in alerts_now:
            if a.key not in new:
                continue
            # A leak finding is only an OS notification when the user asked
            # for it; the tunnel drop is a safety alert and always notifies.
            if a.key.startswith("leak:") and not self._leak_notify_enabled():
                continue
            self._notify(
                "sushTun",
                tr(a.template, **{k: ltr(str(v)) for k, v in a.params.items()})
                if a.template else a.message,
                QSystemTrayIcon.Critical
                if a.level == "critical"
                else QSystemTrayIcon.Warning)
            if not a.key.startswith("leak:"):
                self._tray_click = self._open_doctor

    def _leak_check_enabled(self) -> bool:
        return bool((self.settings.get("leakcheck") or {}).get("enabled"))

    def _leak_notify_enabled(self) -> bool:
        cfg = self.settings.get("leakcheck") or {}
        return bool(cfg.get("notify", True))

    def _leak_check_interval(self) -> int:
        cfg = self.settings.get("leakcheck") or {}
        try:
            return max(30, int(cfg.get("interval_s", 120))) * 1000
        except (TypeError, ValueError):
            return 120_000

    def _maybe_run_leak_check(self) -> None:
        """The periodic leak check: never when disabled, never while a check
        is already running, and never on the UI thread."""
        if not self._leak_check_enabled() or self._leak_check_running:
            return
        if not self.conn.is_connected():
            return
        self._leak_check_running = True

        def work():
            # exit_opener None: while connected the system route is the tunnel.
            return {
                "verdict": leakcheck_mod.run_check(
                    None, self.conn.state.alias, self._real_ip_cache),
                "dns": leakcheck_mod.run_dns_audit(),
                "ipv6": leakcheck_mod.run_ipv6_audit(),
            }

        def done(result=None, error=None):
            self._leak_check_running = False
            self._leak_check_at = time.monotonic()
            if error or not result:
                # A failed probe is not a leak: keep the last known verdict
                # rather than claiming a problem we could not verify.
                return
            self._leak_verdict = result["verdict"]
            self._leak_dns_audit = result["dns"]
            self._leak_ipv6_audit = result["ipv6"]
            self._check_security_alerts()

        self._run_async(work, done)

    def _run_leak_check_now(self) -> None:
        """A connect-time check: the first verdict arrives quickly, and the
        timer then keeps the cadence. Skipped entirely when disabled."""
        if not self._leak_check_enabled():
            return
        if self._leak_check_running:
            return
        if time.monotonic() - self._leak_check_at < 10:
            return  # a check just finished; the timer owns the next one
        self._leak_check_at = 0.0
        self._maybe_run_leak_check()

    def _maybe_check_updates(self) -> None:
        cfg = self.settings.get("updates", {})
        if not cfg.get("check", True):
            return
        last_check = cfg.get("last_check") or 0
        if time.time() - last_check < 24 * 60 * 60:
            return
        # Local import: the updater (with its urllib/ssl stack) is only needed
        # for the daily check, not for showing the window.
        from ..core import updates as updates_mod

        self._run_async(updates_mod.latest_release, self._on_update_checked)

    def check_updates_now(self, done=None) -> None:
        """Check because the user asked, ignoring both the switch and the
        once-a-day limit. `done(release_or_none)` is called either way, so
        Settings can say "you're up to date" instead of nothing at all."""
        from ..core import updates as updates_mod

        def finished(result=None, error=None):
            self._on_update_checked(result=result, error=error)
            if done is not None:
                fresh = result if result and updates_mod.is_newer(
                    result.tag, __version__) else None
                done(fresh)

        self._run_async(updates_mod.latest_release, finished)

    def _on_update_checked(self, result=None, error=None) -> None:
        self.settings.setdefault("updates", {})["last_check"] = time.time()
        app_settings.save(self.settings)
        if error or not result:
            return
        self._update_release = result
        from ..core import updates as updates_mod

        if not updates_mod.is_newer(result.tag, __version__):
            return
        self.alert_banner.show_alert(
            "warning", tr("sushTun {tag} is available", tag=ltr(result.tag)),
            action_label=tr("Update now"), action=self.open_update_dialog)
        if self.settings["updates"].get("notified_version") != result.tag:
            self._notify(
                "sushTun",
                tr("sushTun {tag} is available", tag=ltr(result.tag)),
                QSystemTrayIcon.Information)
            self.settings["updates"]["notified_version"] = result.tag
            app_settings.save(self.settings)

    def _notify(self, title: str, message: str, icon) -> None:
        """A menu-bar/tray notification, kept quiet on macOS conventions.

        No banner while the window is focused there: the alert banner
        already says it, and macOS apps do not notify about what is on
        screen. Nothing happens without a tray icon to show it on.
        """
        self._tray_click = None  # the last message's click does not carry over
        if self.tray is None:
            return
        if sys.platform == "darwin" and self.isActiveWindow():
            return
        self.tray.showMessage(title, message, icon, 8000)

    def open_update_dialog(self, release=None, parent=None) -> None:
        """Show what's new and, where the build allows it, install it."""
        release = release or self._update_release
        if release is None:
            return
        from .update_dialog import run_update_flow
        if run_update_flow(release, parent or self):
            self.alert_banner.setVisible(False)
            self._quit()

    # ── connection --------------------------------------------------------

    def _reload_chains(self, profiles: list[Profile] | None = None):
        uid = self.conn.state.chain_uid if self.conn.is_connected() else ''
        if profiles is None:
            profiles = self.store.list()
        self.chains_page.set_chains(self.chain_store.list(), profiles,
                                   self.chain_results.load(), self.results.load(), uid,
                                   self._chain_interface_name)
        self.chains_page.set_testing(self._chain_cancel is not None)

    def _edit_chain(self, uid=''):
        from .pages.chains_page import ChainEditor
        dialog = ChainEditor(self.store.list(), self.results.load(),
                             self.chain_store.get(uid) if uid else None, self)
        accepted = bool(dialog.exec())
        dialog.deleteLater()  # exec() leaves it parked under the window
        if accepted:
            chain = dialog.result_chain()
            self.chain_store.save(chain)
            self.chain_results.prune(c.uid for c in self.chain_store.list() if c.uid != chain.uid)
            self._reload_chains()
            self._rebuild_servers_tray_menu()

    def _chain_interface_name(self):
        if self.conn.is_connected():
            return self.conn.state.alias or ''
        try:
            iface = network.detect_interface()
        except OSError:
            return ''
        return iface.alias if iface else ''

    def _duplicate_chain(self, uid):
        original = self.chain_store.get(uid)
        if original is not None:
            self.chain_store.save(chains.Chain(name=tr('{name} (copy)', name=original.name),
                                               hops=list(original.hops)))
            self._reload_chains()
            self._rebuild_servers_tray_menu()

    def _delete_chain(self, uid):
        if QMessageBox.question(self, tr("Delete"), tr("Delete this saved chain?")) == QMessageBox.Yes:
            self.chain_store.delete(uid)
            self.chain_results.prune(c.uid for c in self.chain_store.list())
            self._reload_chains()
            self._rebuild_servers_tray_menu()

    # ── the server row's right-click menu ─────────────────────────────────

    def _connect_server(self, uid: str) -> None:
        """Make a server active and connect in one click, through exactly the
        code path the Connect button uses."""
        profile = self.store.get(uid)
        if profile is None:
            return
        self.store.set_active(uid)
        self.profiles.set_active(uid)
        self._rebuild_servers_tray_menu()
        self._connect()

    def _server_dialog_data(self, uid: str) -> dict:
        """What the "Use at the same time" dialogs read for *uid*: the ports
        already taken, this server's own item, and whose each site already is."""
        cfgs = self.settings
        routes, _warnings = siteroutes.prepare(cfgs.get("site_routes"),
                                               self.store.get)
        own = [item for item in cfgs.get("local_proxies") or []
               if isinstance(item, dict) and item.get("profile_uid") == uid]
        # The ports of every server, this server's own included: the dialog
        # takes this one back out, so it may keep what it already has.
        return {
            "ports": localproxies.taken_ports(cfgs.get("core"), cfgs.get("exits"),
                                              _saved_forwards(cfgs))
            | _saved_proxy_ports(cfgs),
            "existing": own[0] if own else None,
            "routes": routes,
            # A site held by a deleted server is free to take: it has no
            # profile for the dialog to name, so it does not count as owned.
            # Only hand-typed sites are listed: a group's hosts belong to the
            # group, not to this server's typed list, and a direct/block
            # route has no profile to name anyway.
            "owners": {d: route.profile for route in routes
                       if route.profile is not None
                       for d in siteroutes.normalise_domains(
                           _own_sites(cfgs.get("site_routes"),
                                      route.profile.uid))},
            "chains": self.chain_store.list(),
            "profiles": self.store.list(),
        }

    def _server_dialog_done(self, payload) -> None:
        """Save what one of the "Use at the same time" dialogs produced.

        Every change is a settings change, so a live connection is offered the
        same reconnect prompt any Settings edit gets.
        """
        dlg, outcome = payload
        cfgs = self.settings
        if isinstance(dlg, server_actions.LocalProxyDialog):
            # One item per server: saving replaces it, "Remove" drops it.
            items = [item for item in cfgs.get("local_proxies") or []
                     if isinstance(item, dict) and item.get("profile_uid")
                     != dlg.profile.uid]
            if "port" in outcome:
                items.append(outcome)
            cfgs["local_proxies"] = items
        elif isinstance(dlg, server_actions.SiteRoutesDialog):
            saved = [item for item in cfgs.get("site_routes") or []
                     if isinstance(item, dict)]
            # A site belongs to one server only: it leaves the one that had it.
            moved = set(outcome["domains"])
            own_ids = {id(item) for item in saved
                       if item.get("profile_uid") == dlg.profile.uid
                       and item.get("target", "server") == "server"}
            others = [item for item in saved if id(item) not in own_ids]
            own = [item for item in saved if id(item) in own_ids]
            items = []
            for item in others:
                # A direct/block item is not a deleted server: it keeps its
                # target, its sites and its groups.
                domains = [d for d in item.get("domains") or [] if d not in moved]
                if domains or item.get("presets") or item.get("apps"):
                    items.append({**item, "domains": domains})
            # This dialog writes the server's own item: the domains are
            # exactly what it lists, and its groups stay where they are.
            # An empty list drops the item only when it has no groups either.
            groups = [item.get("presets") for item in own if item.get("presets")]
            presets = groups[0] if groups else None
            apps = [app for item in own for app in siteroutes.apps_of(item)]
            if outcome["domains"] or presets or apps:
                item = {"profile_uid": dlg.profile.uid,
                        "domains": list(outcome["domains"]), "enabled": True}
                if presets:
                    item["presets"] = presets
                if apps:
                    item["apps"] = apps
                items.append(item)
            cfgs["site_routes"] = items
        elif isinstance(dlg, server_actions.ChainDialog):
            uid, profile_uid = outcome
            chain = self.chain_store.get(uid) if uid else None
            hops = list(chain.hops) if chain else []
            hops.append(profile_uid)
            if chain is None:
                # A new chain keeps its own id, like the editor's: an empty
                # uid would replace the whole file on the next save.
                saved = chains.Chain(name=dlg.profile.name or tr("New chain"),
                                     hops=hops)
            else:
                saved = chains.Chain(uid=chain.uid, name=chain.name, hops=hops)
            self.chain_store.save(saved)
            self.chain_results.prune(saved.uid)
            self._reload_chains()
            self._rebuild_servers_tray_menu()
            return  # a chain is not a setting: nothing to reconnect for
        app_settings.save(cfgs)
        self._reload_badges()
        self._needs_reconnect(tr("This server's extras changed"))

    def _reload_badges(self) -> None:
        """The "Used for" column, from the saved local proxies and sites."""
        self.profiles.set_uses(routes_state.server_uses(
            self.settings.get("local_proxies") or [],
            self.settings.get("site_routes") or []))

    def _connect_chain(self, plan):
        if self._busy:
            return
        self._cancel_auto_retries()  # a manual Connect wins over the retry
        # What the tunnel is built from, and what the user chose: never
        # derived from whatever was there before.
        self._chosen_target = self._live_target = plan
        self._set_busy(True)

        def work():
            if self.conn.is_connected():
                self.conn.disconnect()
            self.conn.connect(plan)

        def done(result=None, error=None):
            if not error:
                self._connected_chain = plan
                self._chain_exit = None
            self._on_conn_done(result, error)
            self._reload_chains()

        self._run_async(work, done)

    def _test_chain(self, uid):
        if self._chain_cancel is not None:
            return
        chain = self.chain_store.get(uid)
        if chain is None:
            return
        try:
            plan = chains.resolve(chain, self.store.list())
        except ValueError as exc:
            self.chains_page.progress.setText(str(exc))
            self.chains_page.progress.show()
            return
        cancel = self._chain_cancel = threading.Event()
        self.chains_page.set_testing(True, uid)
        cfg = self.settings['speedtest']

        def work():
            return chain_test.test_chain(plan, mode=cfg.get('mode', 'warm'),
                url=cfg['url'], download_url=cfg.get('download_url', chain_test.DEFAULT_DOWNLOAD_URL),
                timeout=cfg.get('timeout_s', 10), cancel=cancel,
                on_progress=self.chainProgress.emit)

        def done(result=None, error=None):
            self._chain_cancel = None
            self._reload_chains()
            self.chains_page.progress.setText(error or (tr("Test cancelled")
                if result and result.verdict == 'CANCELLED' else ''))
            self.chains_page.progress.setVisible(bool(self.chains_page.progress.text()))

        self._run_async(work, done)

    def _cancel_chain_test(self):
        if self._chain_cancel is not None:
            self._chain_cancel.set()

    def _connect(self) -> None:
        if self._busy:
            return
        profile = self._active_profile()
        if not profile:
            QMessageBox.information(
                self, tr("No profile"),
                tr("Import or select a profile first."))
            return
        self.store.set_active(profile.uid)
        self._cancel_auto_retries()  # a manual Connect wins over the retry
        # What the tunnel is built from, and what the user chose: never
        # derived from whatever was there before.
        self._chosen_target = self._live_target = profile
        self._set_busy(True)
        self.log.append_line(
            f"Connecting to {profile.name} ({profile.endpoint})…")
        self._run_async(lambda: self.conn.connect(profile),
                        self._on_conn_done)

    def _disconnect(self) -> None:
        if self._busy:
            # An automatic attempt is running: do not queue behind it and do
            # not ignore the click. Remember it, and let the attempt's own
            # done handler run the teardown as soon as it lands.
            if self._auto_pending:
                self._auto_stop_requested = True
                self.step_label.setText(tr("Disconnecting..."))
            return
        self._set_busy(True)
        # Immediate feedback on the UI thread: the worker only reports
        # "Disconnecting..." once it is scheduled, which left the button
        # feeling dead on a loaded machine. The header keeps showing
        # Connected until the teardown actually finishes (see _on_conn_done),
        # so nobody acts on a network that is not safe yet.
        self.step_label.setText(tr("Disconnecting..."))
        self._cancel_auto_retries()  # a manual Disconnect ends the incident
        # conn.disconnect() also lifts the guard the kill switch holds while
        # a reconnect is pending, so the internet comes back with it.
        self._run_async(self.conn.disconnect, self._on_conn_done)

    def _cleanup(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.step_label.setText(tr("Disconnecting..."))
        self._run_async(self.conn.cleanup, self._on_conn_done)

    def _on_conn_done(self, result=None, error: str | None = None) -> None:
        self._reconnect_to_active = False
        self._reset_steering()
        self._set_busy(False)
        # Whatever the tunnel now carries is the reference the quiet bar
        # compares the store with. Read after the run, so it is the tunnel
        # that actually came up -- and cleared when nothing did.
        self._remember_running_lanes()
        # The map's speeds are the tunnel's: a disconnect takes them off the
        # lines with it, and a new tunnel starts counting from its own zero.
        self._clear_route_rates()
        # The bar reads it, so redraw the page: a reconnect that made the
        # store and the tunnel agree again takes the bar away with it.
        self._refresh_routes()
        if error:
            # The detail is a raw core exception string: keep it verbatim but
            # give it a translated prefix and an LTR isolate, so it doesn't
            # leak bare English into the fa UI or break its RTL flow.
            self.step_label.setText(
                tr("Connection failed: {error}", error=ltr(error)))
            self._show_connect_failed(str(error))
            self._retry_while_blocked()
        # The connection ended either way: nothing left to reconnect, so the
        # whole notice goes, not just its button.
        self.status_card.hide_reconnect()
        # A connect/disconnect that lands while hidden flips what the
        # polling policy must supervise (route check) — re-arm it. The tray
        # already moved via _set_busy()/_refresh_status() above and below.
        self._apply_polling_policy()
        self._refresh_status()
        self._reload_chains()
        # Connected, the tunnel is worth watching again; not connected, the
        # health tick has nothing to do and stops.
        self._sync_health_timer()
        if not error and self.conn.is_connected():
            # A window attached to a tunnel it did not start captured no
            # target: fall back to what is connected, once.
            if self._live_target is None:
                self._live_target = self._heal_target()
            self.routes_page.receipt_applied()
            self._after_connect()
        else:
            self._apply_place()  # a place seen while we were busy

    def _retry_while_blocked(self) -> None:
        """A manual reconnect that failed left the internet blocked, and it
        had cancelled the automatic retries: start them again."""
        if (self._quitting or self._busy or not self._guard_held()
                or not self._selfheal_on() or self._live_target is None):
            return
        self._policy.on_reconnect_failed(time.monotonic())
        self._schedule_retry(self._retry_generation)

    def _after_connect(self) -> None:
        """Everything a freshly connected tunnel needs, whatever built it.

        The user's Connect, the auto-connect at startup and the automatic
        rebuild all land here, so a tunnel is inspected and watched the same
        way whichever route put it up.
        """
        self._detect_exit_after_connect()
        # First leak check right after connecting; the timer keeps the
        # cadence. No-op when the leak check is off.
        self._run_leak_check_now()
        if self._failover_on():
            self._run_async(self._remember_candidates,
                            lambda result=None, error=None: None)
        self._probe_failed = False
        self._apply_place()  # a place seen while we were busy

    def _on_step(self, msg: str) -> None:
        self.step_label.setText(tr(msg))
        self.log.append_line(f">> {msg}")

    # ── tools -------------------------------------------------------------

    def _run_tool(self, fn) -> None:
        if self._busy:
            return
        self.tools.set_busy(True)
        self.tools.set_result(tr("Working…"))

        def done(result=None, error=None):
            self.tools.set_busy(False)
            self.tools.set_result(error if error else str(result))
            if fn == self._diag_fn:
                # The Diagnostics segment shows the same report in full.
                self.activity_page.diagnostics.set_output(
                    error if error else str(result))

        self._run_async(fn, done)

    def _ping_fn(self) -> str:
        from ..core import metrics
        profile = self._active_profile()
        target = self.settings.get("ping_target", "1.1.1.1")
        parts = []
        if profile and profile.address:
            parts.append(f"--- Relay ping ({profile.address}) ---")
            parts.append(metrics.ping(profile.address, 4))
        parts.append(f"--- Internet ping ({target}) ---")
        parts.append(metrics.ping(target, 4))
        return "\n".join(parts)

    def _delay_fn(self) -> str:
        from ..core import metrics
        profile = self._active_profile()
        if not profile:
            return "No active profile."
        d = metrics.tcp_connect_delay(profile.address, profile.port)
        lines = [f"TCP connect to {profile.endpoint}"]
        for i, r in enumerate(d["results"], 1):
            lines.append(
                f"Attempt {i}: {round(r)} ms"
                if r is not None else f"Attempt {i}: failed")
        if d["avg"] is not None:
            lines.append(
                f"\nAvg {round(d['avg'])} ms  "
                f"Min {round(d['min'])} ms  Max {round(d['max'])} ms")
        return "\n".join(lines)

    def _throughput_fn(self) -> str:
        from ..core import metrics
        tun = self.conn.state.tun_index
        if tun is None:
            return "Not connected (no tunnel)."
        seconds = int(self.settings.get("sample_seconds", 5))
        s = metrics.throughput_sample(tun, seconds)
        if not s:
            return "Sampling failed."
        return (f"Adapter {s['name']} (ifIndex {tun})\n"
                f"RX {s['rx']:,} bytes  ~{s['rx_mbps']} Mbit/s\n"
                f"TX {s['tx']:,} bytes  ~{s['tx_mbps']} Mbit/s")

    def _baseline_fn(self) -> str:
        from ..core import metrics
        tun = self.conn.state.tun_index
        if tun is None:
            return "Not connected (no tunnel)."
        seconds = int(self.settings.get("sample_seconds", 5))
        s = metrics.baseline_sample(tun, self.conn.state.alias, seconds)
        if not s:
            return "Sampling failed (Windows only)."
        return metrics.format_baseline(s)

    def _diag_fn(self) -> str:
        from ..core import metrics
        profile = self._active_profile()
        server_ip = self.conn.state.server_ip
        if not server_ip and profile:
            try:
                server_ip = _resolve(profile.address)
            except OSError:
                server_ip = None
        return metrics.diagnostics(
            server_ip, self.conn.state.alias, self.conn.state.tun_index)

    # ── idle policy: nothing UI-only runs while hidden ──────────────────

    def _ui_visible(self) -> bool:
        return self.isVisible() and not self.isMinimized()

    def _apply_polling_policy(self) -> None:
        """Stop UI-only work while hidden or minimised, resume on show.

        The status tick and the log appends only feed on-screen widgets, so
        they pause; the route-health check supervises the tunnel from the
        tray, so while connected it slows to a minute instead of stopping.
        Showing the window resumes everything and refreshes at once.
        """
        if self._ui_visible():
            self.tailer.interval = LogTailer.INTERVAL
            if not self.timer.isActive():
                self.timer.start(_STATUS_MS)
            if (not self.route_timer.isActive()
                    or self.route_timer.interval() != _ROUTE_MS):
                self.route_timer.start(_ROUTE_MS)
            self._flush_pending_log()
            self._telemetry_due = True  # shown again: read at once, then fast
        else:
            self.tailer.interval = LogTailer.IDLE_INTERVAL
            self.timer.stop()
            # With places on, a cafe must be noticed from the tray too.
            if self.conn.is_connected() or self._places_on():
                if (not self.route_timer.isActive()
                        or self.route_timer.interval() != _ROUTE_HIDDEN_MS):
                    self.route_timer.start(_ROUTE_HIDDEN_MS)
            else:
                self.route_timer.stop()
        # The leak check supervises the tunnel like the route check: it runs
        # from the tray too, but only while connected and only when enabled.
        if self.conn.is_connected() and self._leak_check_enabled():
            interval = self._leak_check_interval()
            if (not self._leak_timer.isActive()
                    or self._leak_timer.interval() != interval):
                self._leak_timer.start(interval)
        else:
            self._leak_timer.stop()

    def _on_log_lines(self, lines: list[str]) -> None:
        if not lines:
            return
        if not self._ui_visible():
            # Nobody is watching: keep only the newest batch for the next
            # show instead of laying out text no one sees. The file keeps
            # everything; the view is capped by the document block limit.
            self._pending_log = [*self._pending_log, *lines][-500:]
            return
        self.log.append_lines(lines)

    def _flush_pending_log(self) -> None:
        if self._pending_log:
            pending, self._pending_log = self._pending_log, []
            self.log.append_lines(pending)

    # ── status ------------------------------------------------------------

    def _refresh_status(self) -> None:
        # The tray keeps updating while hidden or minimised (cached icons
        # only); everything below it is on-screen state and stays skipped.
        # Looked up defensively: headless namespace stubs call this unbound.
        refresh_tray = getattr(self, "_refresh_tray", None)
        if callable(refresh_tray):
            refresh_tray()
        visible = self.isVisible() and not self.isMinimized()
        # Hidden in the tray there is nothing on screen to update: skip the
        # background process checks and traffic sampling, which kept a
        # laptop awake for no one. Showing the window
        # refreshes at once.
        self.tailer.interval = LogTailer.INTERVAL if visible else LogTailer.IDLE_INTERVAL
        if not visible:
            return
        connected = self.conn.is_connected()
        self.status_card.set_connected(connected)
        # Connected, this is the server carrying traffic -- not whichever row
        # happens to be selected.
        profile = self._connected_profile() if connected else self._active_profile()
        self.status_card.set("endpoint",
                             profile.endpoint if profile else "—")
        self._show_exit_of_connected()
        plan = self._connected_chain
        if connected and self.conn.state.chain_uid:
            if plan is None or plan.uid != self.conn.state.chain_uid:
                saved = self.chain_store.get(self.conn.state.chain_uid)
                try:
                    plan = chains.resolve(saved, self.store.list()) if saved else None
                except ValueError:
                    plan = None
            self.status_card.set_chain(plan, self.results.load())
        else:
            self.status_card.set_chain(None)
        running = self.conn.xray.is_running()
        self._xray_running = running or self._orphan_running
        self._sync_reconnect_notice(connected)
        if running:
            self._orphan_running = False
        elif (not self._orphan_check_pending
              and time.monotonic() - self._orphan_check_at >= 10):
            self._orphan_check_pending = True

            def done(result=None, error=None):
                self._orphan_check_pending = False
                self._orphan_check_at = time.monotonic()
                self._orphan_running = bool(result) if error is None else False

            self._run_async(is_xray_running, done)
        self.status_card.set(
            "process", tr("RUNNING") if running or self._orphan_running else tr("STOPPED"))
        st = self.conn.state
        self.status_card.set("iface", st.alias or "—")
        self.status_card.set("ip", st.ipv4 or "—")
        self.status_card.set("gateway", st.gateway or "—")
        self.status_card.set("tun",
                             str(st.tun_index) if st.tun_index else "—")
        # The Diagnostics tab mirrors the same readout. Its Tunnel row names
        # the device, with the index alongside where the platform keeps one.
        diag = self.activity_page.diagnostics
        diag.set_detail("process", tr("RUNNING")
                        if running or self._orphan_running else tr("STOPPED"))
        diag.set_detail("iface", st.alias or "—")
        diag.set_detail("ip", st.ipv4 or "—")
        diag.set_detail("gateway", st.gateway or "—")
        diag.set_detail("tun", _tunnel_device_label(self.conn))
        self.btn_connect.setEnabled(not connected and not self._busy)
        # Disconnect also has to work while a reconnect is pending or the
        # guard is held with no tunnel: that is exactly when the user wants
        # their internet back, and the button would otherwise be dead. Both
        # are read defensively: a headless test stub stands in for the
        # window and carries neither.
        pending = bool(getattr(self, "_auto_pending", False))
        self.btn_disconnect.setEnabled(
            connected or pending or bool(getattr(self, "_guard_held", lambda: False)()))
        self._refresh_status_subtitle()
        # The safety alerts (tunnel drop, leak findings) clear the moment the
        # condition is fixed, so they ride the same tick as the status line.
        # Looked up defensively: headless namespace stubs call this unbound.
        check_security = getattr(self, "_check_security_alerts", None)
        if callable(check_security):
            check_security()
        follow_lanes = getattr(self, "_follow_lanes", None)
        if callable(follow_lanes):
            follow_lanes()
        # Same defensiveness: a headless namespace stub stands in here too.
        sync_telemetry = getattr(self, "_sync_telemetry", None)
        if callable(sync_telemetry):
            sync_telemetry(connected)
        sync_fix = getattr(self, "_sync_fix_button", None)
        if callable(sync_fix):
            sync_fix(connected)

    def _check_route_health(self) -> None:
        # Connected or not: a place is noticed on this same tick.
        getattr(self, "_look_for_place", lambda: None)()
        if self._repairing or not self.conn.is_connected():
            return
        self._repairing = True

        def work():
            fixed = (self.conn.repair_route_if_needed(),
                     self.conn.repair_dns_if_needed())
            return [m for m in fixed if m]

        def done(result=None, error=None):
            self._repairing = False
            if error and error != getattr(self, "_route_health_error", None):
                self._on_step(f"WARNING: route health check failed: {error}")
            self._route_health_error = error
            # While hidden the status tick is paused, so the route tick is
            # what keeps the safety alerts (tunnel drop, leak findings)
            # current from the tray. Refresh the process state first: a dead
            # xray under a "connected" flag is exactly the drop to flag.
            self._xray_running = self.conn.xray.is_running() \
                or self._orphan_running
            self._check_security_alerts()
            if result:
                self._refresh_status()
            self._reconnect_after_roam()

        self._run_async(work, done)

    def _reconnect_after_roam(self) -> None:
        """The network moved to another adapter (hotspot to Wi-Fi, a dock, a
        new router). Xray is pinned to the old one, so the tunnel is dead until
        it is rebuilt: do that ourselves instead of waiting for a manual
        disconnect and connect. Spaced out so a flapping link cannot loop.

        The rebuild goes through the same path as a dropped tunnel, so a roam
        that fails is retried on the backoff instead of stranding the user."""
        target = getattr(self.conn, "roamed_to", None)
        if not target or self._busy or not self.conn.is_connected():
            return
        self._place_key = None  # another network: look at it again
        if self._measuring():
            return
        now = time.monotonic()
        if now - getattr(self, "_last_roam_reconnect", -1e9) < _ROAM_COOLDOWN_S:
            return
        self._last_roam_reconnect = now
        self._notify(tr("Network changed"),
                     tr("Reconnecting on {name}.", name=target),
                     QSystemTrayIcon.Information)
        # The same path a dropped tunnel takes, so a roam that fails to
        # rebuild the tunnel is retried instead of stranding the user. The
        # target is the connected server, never whichever row is selected.
        self._auto_reconnect("roam")

    # ── the traffic readout ------------------------------------------------

    def _sync_telemetry(self, connected: bool) -> None:
        """Start, stop and re-pace the traffic readout on its own timer.

        The pace comes from core/telemetry.next_interval: fast while traffic
        moves and someone is watching, slower while quiet, and slower still
        while the window is hidden. Showing the window puts it back to fast
        at once, which is why _apply_polling_policy also calls this.
        """
        if not connected or self._quitting:
            if self._steering_read:
                self._reset_steering()
            self._telemetry_timer.stop()
            self._idle_reads = 0
            # The next tunnel counts from its own zero.
            self._last_counters = None
            self._smooth_down.reset()
            self._smooth_up.reset()
            return
        hidden = not self._ui_visible()
        if hidden and self._idle_reads == 0:
            # The first read after hiding: it has not earned a longer wait.
            self._idle_reads = 1
        interval = telemetry_mod.next_interval(
            not hidden, self._moving(), self._idle_reads)
        if (not self._telemetry_timer.isActive()
                or self._telemetry_timer.interval() != interval * 1000):
            self._telemetry_timer.start(interval * 1000)
        if self._telemetry_due:
            self._telemetry_due = False
            self._sample_live()

    def _moving(self) -> bool:
        """Whether the last two readings moved any byte at all."""
        return bool(self._last_counters
                    and (self._smooth_down.moving or self._smooth_up.moving))

    def _telemetry_tick(self) -> None:
        """One read is due now; never stack a second one on a slow read."""
        if not self._sampling:
            self._sample_live()

    def _sample_live(self) -> None:
        """One read of Xray's counters, off the UI thread."""
        self._sampling = True
        reader = getattr(self.conn, "telemetry", None)
        steering = self._auto_steering()

        def work():
            from ..core import metrics

            stats = metrics.query_stats(reader=reader)
            if stats and steering is not None:
                stats["decision"] = steering.tick(stats.get("observatory"), time.monotonic())
            return stats

        def done(result=None, error=None):
            self._sampling = False
            if error is not None or not result:
                # A read that answered nothing keeps the last figures on
                # screen: a blank would read as "no traffic at all".
                return
            now = time.monotonic()
            counters = (result["up"], result["down"])
            seconds = now - self._last_sample_at
            self._last_sample_at = now
            last, self._last_counters = self._last_counters, counters
            if last is not None and seconds > 0:
                # Bits per second, each direction on its own.
                up, down = (self._smooth_up, self._smooth_down)
                up.update(max(0, counters[0] - last[0]) * 8 / seconds, now)
                down.update(max(0, counters[1] - last[1]) * 8 / seconds, now)
                self.status_card.set(
                    "throughput",
                    f"↓ {_mbit_s(down.rate)}  ↑ {_mbit_s(up.rate)} Mbit/s")
            self._idle_reads = 0 if self._ui_visible() else self._idle_reads + 1
            self.status_card.set(
                "used", f"↓ {human_bytes(result['down'])}  "
                        f"↑ {human_bytes(result['up'])}")
            decision = result.get("decision")
            if decision is not None and steering is self._steering:
                self._announce_auto(decision)
            self._watch_warp(result.get("observatory") or {}, now)
            self._sample_routes(result, now)
            self._sync_telemetry(self.conn.is_connected())

        self._run_async(work, done)

    def _sample_routes(self, stats: dict, now: float) -> None:
        """One line's Mbit/s from the same reading the status card just took:
        the per-outbound counters are read once, here, and handed to the map.
        No new process and no new timer: this rides the status tick."""
        rates = self._routes_rates.update(stats.get("outbounds") or {}, now)
        if self._routes_facts_drawn is not None:
            self.routes_page.set_rates(routes_state.line_rates(
                self._routes_facts_drawn, self.routes_page.map.lines, rates))

    def _clear_route_rates(self) -> None:
        """The map shows nothing without a tunnel: no stale speed stays on a
        line that is off."""
        self._routes_rates.reset()
        self.routes_page.set_rates({})

    # ── settings / routing ------------------------------------------------

    def _needs_reconnect(self, what: str) -> None:
        # One prompt, in the status card with its button: repeating the same
        # sentence in the step line doubled it on screen. Disconnected there
        # is nothing to reconnect, so this stays silent.
        if not self.conn.is_connected():
            return
        self.status_card.show_reconnect(
            tr("{what} — reconnect to apply.", what=what))

    def _toggle_serverless(self, on: bool) -> None:
        self.settings.setdefault("serverless", {})["enabled"] = on
        app_settings.save(self.settings)
        if self.conn.state.profile_uid == serverless.ONLY_UID:
            return  # no server to apply it to
        self._needs_reconnect(tr("Serverless turned on") if on else tr("Serverless turned off"))

    def _toggle_warp(self, on: bool) -> None:
        if on and warp.load() is None:
            self.status_card.set_warp(False)
            if not _ask_warp(self):
                return
            self.status_card.set_warp(True, working=True)
            self.log.append_line("WARP: making an account…")
            self._run_async(lambda: warp.save(warp.register()), self._on_warp_account)
            return
        self._set_warp(on)

    def _on_warp_account(self, result=None, error=None) -> None:
        if error is not None:
            self.status_card.set_warp(False)
            self.log.append_line(f"WARP: no account: {error}")
            QMessageBox.warning(self, tr("WARP"), tr("WARP could not be turned on.") + f"\n\n{error}")
            return
        self._set_warp(True)

    def _set_warp(self, on: bool) -> None:
        self.settings["warp"] = {"enabled": on}
        app_settings.save(self.settings)
        self.status_card.set_warp(on)
        self._needs_reconnect(tr("WARP turned on") if on else tr("WARP turned off"))

    def _watch_warp(self, observatory: dict, now: float) -> None:
        """With every tunnel dead nothing gets through, and nothing else on the
        screen would say why. New tunnels often need a second try, so wait first.
        Said once: a later notice (WARP turned off, say) is not written over."""
        tunnels = [seen[0] for tag, seen in observatory.items() if tag.startswith(warp.PREFIX)]
        if not tunnels or any(tunnels):
            if self._warp_said and self.status_card.notice() == _warp_down_text():
                self.status_card.hide_reconnect()
            self._warp_down_since, self._warp_said = None, False
            return
        if self._warp_down_since is None:
            self._warp_down_since = now
        if now - self._warp_down_since >= WARP_WAIT_S and not self._warp_said:
            self._warp_said = True
            self.status_card.show_reconnect(_warp_down_text())

    def _connect_serverless_only(self) -> None:
        if self._busy or self.conn.is_connected():
            return
        prefs = self.settings.setdefault("serverless", {})
        if not prefs.get("skip_only_warning"):
            go, never_again = _ask_serverless_only(self)
            if not go:
                return
            if never_again:
                prefs["skip_only_warning"] = True
                app_settings.save(self.settings)
        profile = serverless.only_profile()
        self._only_exit = None
        self._cancel_auto_retries()  # a manual Connect wins over the retry
        self._chosen_target = self._live_target = profile
        self._set_busy(True)
        self.log.append_line("Connecting with Serverless only…")
        self._run_async(lambda: self.conn.connect(profile), self._on_conn_done)

    def _sync_reconnect_notice(self, connected: bool) -> None:
        """Offer Reconnect whenever the internet is blocked with no working
        tunnel: Disconnect is the only other way out, and it shows the real IP."""
        blocked = self._guard_held() or (
            connected and self.conn.killswitch_active and not self._xray_running)
        if blocked:
            self._blocked_notice = True
            self.status_card.show_reconnect(tr("Internet is blocked until the VPN is back."))
        elif self._blocked_notice or not connected:
            # Back up, or nothing left to reconnect: no stale notice stays.
            self._blocked_notice = False
            self.status_card.hide_reconnect()

    def _reconnect_now(self) -> None:
        if self._busy:
            return
        if not self.conn.is_connected() and self._live_target is not None:
            # The guard is held with no tunnel: go back to the server that
            # dropped, not to whichever row is selected.
            profile = self._live_target
        elif (not self.conn.state.chain_uid and not self._reconnect_to_active
                and self.conn.state.profile_uid == serverless.ONLY_UID):
            profile = serverless.only_profile()
        else:
            profile = self._connected_chain if self.conn.state.chain_uid else self._active_profile()
        if not profile:
            return
        self._cancel_auto_retries()  # the button replaces the automatic retry
        # The user's own button: whatever it rebuilds, that is now what the
        # tunnel is built from and what they chose.
        self._chosen_target = self._live_target = profile
        self._set_busy(True)
        self.step_label.setText(tr("Disconnecting..."))

        def work():
            self._conn_reconnect(profile)

        self._run_async(work, self._on_conn_done)

    def _open_settings(self) -> None:
        # Local import: the settings window (with geo/updates behind it) opens
        # from a menu, never at launch.
        from .settings_window import SettingsWindow

        old_mtu = self.settings.get("tun_mtu")
        old_log = self.settings.get("log_level")
        old_core = copy.deepcopy(self.settings.get("core"))
        old_exits = copy.deepcopy(self.settings.get("exits"))
        old_forwards = copy.deepcopy(self.settings.get("forwards"))
        old_gateway = copy.deepcopy(self.settings.get("gateway"))
        old_killswitch = copy.deepcopy(self.settings.get("killswitch"))
        old_strict = copy.deepcopy(self.settings.get("strict"))
        old_firewall = copy.deepcopy(self.settings.get("firewall"))
        old_places = self._places_config()
        dlg = SettingsWindow(self.settings, self, profiles=self.store.list(),
                             connection=self.conn)
        # Parented to the settings window so the update sits on top of it
        # rather than behind, and so closing it does not strand the dialog.
        dlg.updateAvailable.connect(
            lambda release: self.open_update_dialog(release, parent=dlg))
        tour_asked = []
        dlg.tourRequested.connect(lambda: tour_asked.append(True))
        accepted = dlg.exec()
        if tour_asked:
            QTimer.singleShot(250, self.start_tour)
        if accepted:
            values = dlg.values()
            self.settings.update(values)
            app_settings.save(self.settings)
            self.toolbar.btn_fragment.setChecked(
                self.settings["core"]["fragment"]["enabled"])
            changed = [label for label, old, new in (
                (tr("MTU"), old_mtu, values["tun_mtu"]),
                (tr("Log level"), old_log, values["log_level"]),
                (tr("Core options"), old_core, values["core"]),
                # Xray reads these at startup, so they need a reconnect too.
                (tr("Multi-exit port"), old_exits, values["exits"]),
                (tr("Port forwarding"), old_forwards, values["forwards"]),
                (tr("Hotspot"), old_gateway, values["gateway"]),
                # These are all read when the connection is made.
                (tr("Kill switch"), old_killswitch, values.get("killswitch", old_killswitch)),
                (tr("Strict mode"), old_strict, values.get("strict", old_strict)),
                # The page leaves the AI lock's switch out; that is no change.
                (tr("OS firewall"), old_firewall,
                 {**(old_firewall or {}), **values.get("firewall", {})}),
            ) if old != new]
            if changed:
                self._needs_reconnect(
                    tr("{items} changed", items=", ".join(changed)))
            elif dlg.geo_updated():
                self._needs_reconnect(tr("Geo data updated"))
            if self._places_config() != old_places:
                self._reset_places()
        if dlg.restored():
            self.settings = app_settings.load()
            self._reload_profiles()
            self._reload_subs()
            self._refresh_routing_combo()
            if self.conn.is_connected():
                self._needs_reconnect(tr("Settings restored from backup"))
        # exec() never deletes the window; without this every close parks
        # another whole settings window behind the main window.
        dlg.deleteLater()

    # ── first-run tour ────────────────────────────────────────────────────

    def maybe_start_tour(self, shown: bool = True) -> None:
        """Start the tour on the first launch that actually shows the window;
        a login launch that stays in the tray waits for a later one."""
        if shown and not self.settings.get("tour_seen"):
            QTimer.singleShot(400, self.start_tour)

    def start_tour(self) -> None:
        if self.tour is not None:
            self.tour.hide()
            self.tour.deleteLater()
        self.tour = SpotlightTour(self, self._tour_steps(), self._show_page)
        self.tour.finished.connect(self._on_tour_finished)
        self.tour.start()

    def _on_tour_finished(self) -> None:
        self.settings["tour_seen"] = True
        app_settings.save(self.settings)

    # ── the first-use hint of the ticket strip ------------------------------

    def _maybe_show_first_use(self) -> None:
        """The one-line hint of the design's first-use frame, shown until the
        first pick or its close button, and remembered in settings: the page
        draws it, and this only decides when it is shown."""
        if self.settings.get("site_hint_seen"):
            return
        if self._current_page == PAGE_ROUTES:
            self.routes_page.show_first_use_hint(True)

    def _on_first_pick(self) -> None:
        """The hint goes away for good on the first pick."""
        if self.settings.get("site_hint_seen"):
            return
        self.settings["site_hint_seen"] = True
        app_settings.save(self.settings)
        self.routes_page.show_first_use_hint(False)

    # ── macOS password-free helper offer -----------------------------------

    def maybe_offer_macos_helper(self) -> None:
        """Once, after a successful password elevation on an installed macOS
        app, ask whether to install the password-free helper.

        Only when the helper is not already healthy (a healthy helper would
        have started this launch without a password), and never again once the
        user has been asked. An installed helper left behind by an app update
        is the exception: it is offered again, once per version. A no-op
        everywhere else.
        """
        if sys.platform != "darwin" or not self._elevated:
            return
        from ..core import macos_helper
        stale = macos_helper.installed()
        seen = (self.settings.get("helper_update_seen") == __version__ if stale
                else self.settings.get("helper_offer_seen"))
        if seen or not macos_helper.should_offer():
            return
        self._show_helper_offer(stale)

    def _show_helper_offer(self, stale: bool = False) -> None:
        # Non-modal: it must not block the window the user just got past the
        # password prompt for. A reference is kept so the dialog is not
        # garbage-collected while it is open.
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(tr("sushTun"))
        if stale:
            box.setText(tr("Update the password-free helper?"))
            box.setInformativeText(tr(
                "The helper is from another version of sushTun, so it asked for "
                "your password again. Updating it takes one password."))
        else:
            box.setText(tr("Skip the password next time?"))
            box.setInformativeText(tr(
                "Install a small background helper (one password) so sushTun opens "
                "without asking again. You can remove it any time."))
        yes = box.addButton(tr("Yes"), QMessageBox.AcceptRole)
        box.addButton(tr("No"), QMessageBox.RejectRole)
        box.addButton(tr("Later"), QMessageBox.ActionRole)
        box.setDefaultButton(yes)
        yes.clicked.connect(self._install_macos_helper)
        self._helper_offer = box
        box.show()
        box.raise_()
        # Marked the moment it is shown, so it is never presented twice even
        # if the dialog is still open.
        self._mark_helper_offer_seen()

    def _install_macos_helper(self) -> None:
        from ..core import macos_helper
        if self._helper_installing:
            return
        self._helper_installing = True

        def done(result=None, error=None):
            self._helper_installing = False
            if error or not result:
                self._on_step(tr("Could not install the password-free helper."))
                return
            self._on_step(tr("Password-free start is on: sushTun will open "
                             "without asking for the password."))

        self._run_async(macos_helper.install, done)

    def _mark_helper_offer_seen(self) -> None:
        self.settings["helper_offer_seen"] = True
        self.settings["helper_update_seen"] = __version__
        app_settings.save(self.settings)

    def _tour_steps(self) -> list[Step]:
        # Where this system cannot share a hotspot (macOS), do not offer one.
        sharing = [Step(tr("Hotspot"),
                        tr("Share the tunnel with your phone: turn this on and join your "
                           "computer's Wi-Fi hotspot."),
                        lambda: self.sidebar._hotspot_row, PAGE_SERVERS)
                   ] if hotspot.supported() else []
        return [
            Step(tr("Welcome to sushTun"),
                 tr("sushTun sends your computer's internet through a server you "
                    "choose, so blocked sites open and your traffic stays private. "
                    "Let's take a quick look around."),
                 page=PAGE_SERVERS),
            Step(tr("Add your servers"),
                 tr("Copy a server link or your provider's subscription URL, then "
                    "press Import. Cmd+V works too. A link looks like vless://…")
                 if sys.platform == "darwin" else
                 tr("Copy a server link or your provider's subscription URL, then "
                    "press Import. Ctrl+V works too. A link looks like vless://…"),
                 lambda: self.servers_page.core.btn_import, PAGE_SERVERS),
            Step(tr("Your server list"),
                 tr("Press Test to see each server's ping and the flag of the "
                    "country it really exits from. Then pick the one you like."),
                 lambda: [self.servers_page.core.btn_import,
                          self.servers_page.frame], PAGE_SERVERS),
            Step(tr("Connect"),
                 tr("One click puts every app on your computer on the tunnel."),
                 lambda: self.status_card, PAGE_SERVERS),
            Step(tr("Routing mode"),
                 tr("Choose what goes through the tunnel. For example: Iranian "
                    "sites open directly, everything else goes through the tunnel."),
                 lambda: self.toolbar.btn_routing_popup, PAGE_SERVERS),
            Step(tr("Anti-filter"),
                 tr("A server connects but nothing loads? Switch this on, then "
                    "reconnect."),
                 lambda: self.toolbar.btn_fragment, PAGE_SERVERS),
            Step(tr("Chains"),
                 tr("Put servers in a row so your traffic hops through each one. "
                    "Test tells you where you exit and which link breaks."),
                 lambda: self.sidebar.item_chains, PAGE_SERVERS),
            *sharing,
            Step(tr("Protect your real IP"),
                 tr("sushTun can stop your real IP from leaking to AI sites. "
                    "Recommended for AI accounts: the kill switch, strict mode "
                    "and the leak check, in Settings → Security. The OS firewall "
                    "is the strongest layer, but it can cut your internet if "
                    "something goes wrong. Nothing is protected before you "
                    "connect or after you disconnect, and Serverless-only always "
                    "uses your real IP."),
                 page=PAGE_SERVERS),
            Step(tr("You're all set"),
                 tr("Hover anything: every control explains itself. You can replay "
                    "this tour from Settings → General."),
                 page=PAGE_SERVERS),
        ]

    def _open_routing(self) -> None:
        dlg = RoutingDialog(self.settings["routing"], self)
        if dlg.exec():
            self.settings["routing"] = dlg.result_routing()
            app_settings.save(self.settings)
            self.toolbar.btn_low.setChecked(
                self.settings["routing"]["low_usage"])
            self._refresh_routing_combo()
            self._needs_reconnect(tr("Routing saved"))
            self._routing_page.load(copy.deepcopy(self.settings["routing"]))
        dlg.deleteLater()

    def _open_dns(self) -> None:
        dlg = DnsDialog(self.settings["dns"],
                        self.settings["routing"], self)
        if dlg.exec():
            self.settings["dns"] = dlg.result_dns()
            app_settings.save(self.settings)
            self._needs_reconnect(tr("DNS saved"))
            self._dns_page.load(copy.deepcopy(self.settings["dns"]),
                                copy.deepcopy(self.settings["routing"]))
        # exec() never deletes the dialog; without this every cycle parks
        # another whole editor behind the window.
        dlg.deleteLater()

    def _on_routing_applied(self, cfg) -> None:
        self.settings["routing"] = cfg
        app_settings.save(self.settings)
        self.toolbar.btn_low.setChecked(
            self.settings["routing"]["low_usage"])
        self._refresh_routing_combo()
        self._needs_reconnect(tr("Routing saved"))

    def _on_dns_applied(self, cfg) -> None:
        self.settings["dns"] = cfg
        app_settings.save(self.settings)
        self._needs_reconnect(tr("DNS saved"))

    def _toggle_low_usage(self, checked: bool) -> None:
        self.settings["routing"]["low_usage"] = checked
        app_settings.save(self.settings)
        self._needs_reconnect(
            tr("Low usage on") if checked else tr("Low usage off"))

    def _toggle_fragment(self, checked: bool) -> None:
        self.settings["core"]["fragment"]["enabled"] = checked
        app_settings.save(self.settings)
        self._needs_reconnect(
            tr("Anti-filter on") if checked else tr("Anti-filter off"))

    # ── routing mode ──────────────────────────────────────────────────────

    def _refresh_routing_combo(self) -> None:
        routing_cfg = self.settings.get("routing", {})
        mode = routing_cfg.get("mode") or "simple"
        self.routing_combo.blockSignals(True)
        self.routing_combo.clear()
        self.routing_combo.addItem(tr("Simple"), "simple")
        for s in routing_cfg.get("sets") or []:
            self.routing_combo.addItem(
                s.get("name") or tr("Unnamed"), s.get("id"))
        idx = self.routing_combo.findData(mode)
        self.routing_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.routing_combo.blockSignals(False)
        self._rebuild_routing_tray_menu()
        # sync the PopupButton
        current_label = self.routing_combo.currentText()
        self.toolbar.btn_routing_popup.set_value(current_label)
        self._build_routing_popup_menu(routing_cfg, mode)

    def _build_routing_popup_menu(self, routing_cfg: dict,
                                  current_mode: str) -> None:
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self.toolbar.btn_routing_popup)
        items = [(tr("Simple"), "simple")] + [
            (s.get("name") or tr("Unnamed"), s.get("id"))
            for s in routing_cfg.get("sets") or []]
        group = QActionGroup(menu)
        group.setExclusive(True)
        self._popup_routing_group = group
        for label, value in items:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == current_mode)
            action.triggered.connect(
                lambda _c=False, v=value: self._set_routing_mode(v))
            group.addAction(action)
            _help_routing_action(action, value)
        menu.setToolTipsVisible(True)
        self.toolbar.btn_routing_popup.set_menu(menu)

    def _on_routing_combo_changed(self, _index: int) -> None:
        mode = self.routing_combo.currentData()
        if mode is not None:
            self._set_routing_mode(mode)

    def _rebuild_servers_tray_menu(self) -> None:
        if self.servers_menu is None:
            return
        self.servers_menu.clear()
        active_uid = self.store.active_uid()
        results = self.results.load()
        group = QActionGroup(self.servers_menu)
        group.setExclusive(True)
        self._servers_action_group = group
        for uid in self.profiles.visible_uids()[:_MAX_TRAY_SERVERS]:
            profile = self.store.get(uid)
            if not profile:
                continue
            delay = (results.get(uid) or {}).get("delay_ms")
            label = (f"{profile.name} · {ltr(f'{delay:.0f} ms')}"
                     if isinstance(delay, (int, float))
                     else profile.name)
            action = self.servers_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(uid == active_uid)
            action.triggered.connect(
                lambda _c=False, u=uid: self._activate_from_tray(u))
            group.addAction(action)

        saved_chains = self.chain_store.list()
        if not self.servers_menu.actions() and not saved_chains:
            # An empty submenu renders as a blank sliver; say so instead.
            empty = self.servers_menu.addAction(tr("No servers"))
            empty.setEnabled(False)
            return
        if saved_chains:
            self.servers_menu.addSeparator()
            submenu = self.servers_menu.addMenu(tr("Chains"))
            for chain in saved_chains:
                action = submenu.addAction(chain.name or tr("Unnamed"))
                action.setToolTip(tr("Connect this saved route; your relay has company."))
                try:
                    plan = chains.resolve(chain, self.store.list())
                except ValueError:
                    action.setEnabled(False)
                    continue
                action.triggered.connect(lambda _c=False, p=plan: self._connect_chain(p))

    def _rebuild_routing_tray_menu(self) -> None:
        if self.routing_menu is None:
            return
        self.routing_menu.clear()
        routing_cfg = self.settings.get("routing", {})
        mode = routing_cfg.get("mode") or "simple"
        items = [(tr("Simple"), "simple")] + [
            (s.get("name") or tr("Unnamed"), s.get("id"))
            for s in routing_cfg.get("sets") or []]
        group = QActionGroup(self.routing_menu)
        group.setExclusive(True)
        self._routing_action_group = group
        for label, value in items:
            action = self.routing_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == mode)
            action.triggered.connect(
                lambda _c=False, v=value: self._set_routing_mode(v))
            group.addAction(action)
            _help_routing_action(action, value)
        self.routing_menu.setToolTipsVisible(True)

    def _set_routing_mode(self, mode: str) -> None:
        if mode == (self.settings["routing"].get("mode") or "simple"):
            return
        self.settings["routing"]["mode"] = mode
        app_settings.save(self.settings)
        idx = self.routing_combo.findData(mode)
        self.routing_combo.blockSignals(True)
        self.routing_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.routing_combo.blockSignals(False)
        self._rebuild_routing_tray_menu()
        label = self.routing_combo.currentText()
        self.toolbar.btn_routing_popup.set_value(label)
        self._build_routing_popup_menu(self.settings["routing"], mode)
        self._needs_reconnect(tr("Routing changed"))

    # ── geo data ----------------------------------------------------------

    def _maybe_auto_update_geo(self) -> None:
        if self._geo_updating:
            return
        geo_cfg = self.settings.get("geo", {})
        hours = geo_cfg.get("auto_update_hours", 0)
        last = geo_cfg.get("last_update", 0)
        # Local import: the geo updater (with its urllib/ssl stack) runs at
        # most hourly, never for showing the window.
        from ..core import geo as geo_mod

        if not geo_mod.is_due(last, hours):
            return
        self._geo_updating = True
        source = geo_cfg.get("source", "Loyalsoldier")

        def done(result=None, error=None):
            self._geo_updating = False
            if error:
                self.log.append_line(
                    f">> Geo auto-update failed: {error}")
                return
            self.settings["geo"]["last_update"] = time.time()
            app_settings.save(self.settings)
            if self.conn.is_connected():
                self._needs_reconnect(tr("Geo data updated"))
            else:
                self.step_label.setText(tr("Geo data updated."))

        self._run_async(lambda: geo_mod.update(source), done)

    def _toggle_gateway(self, checked: bool) -> None:
        gw = self.settings["gateway"]
        gw["enabled"] = checked
        # Made here, not at start, so the sidebar can show it at once and a
        # later save of these settings cannot blank it out again. Not on
        # Windows: there the hotspot already has a name and password of its
        # own, and inventing one would silently rewrite it.
        if checked and not hotspot.IS_WIN and len(gw.get("password") or "") < 8:
            gw["password"] = secrets.token_urlsafe(9)  # WPA2: 8-63 chars
        app_settings.save(self.settings)
        self.sidebar.set_hotspot_state(
            checked, gw.get("ssid") or ("" if hotspot.IS_WIN else "sushTun"),
            gw.get("password") or "")
        if not self.conn.is_connected():
            self.step_label.setText(
                tr("Hotspot sharing on — it starts when you connect.")
                if checked else tr("Hotspot sharing off."))
            return
        if not checked:
            self._run_async(self.conn.stop_gateway, lambda result=None, error=None: None)
            self.step_label.setText(tr("Hotspot sharing off."))
            return
        # Already connected: start it now instead of waiting for a reconnect.
        self.step_label.setText(tr("Starting the hotspot…"))
        self._run_async(self.conn.start_gateway, self._on_gateway_started)

    def _on_gateway_started(self, result=None, error=None) -> None:
        if error is None:
            self.step_label.setText(tr("Hotspot is on."))
            return
        # Say why and put the switch back, instead of showing "on" for a
        # hotspot that never started.
        self.settings["gateway"]["enabled"] = False
        app_settings.save(self.settings)
        self.sidebar.set_hotspot_state(False)
        self.step_label.setText(tr("Hotspot could not start: {error}", error=error))

    # ── worker plumbing ---------------------------------------------------

    def _run_async(self, fn, done) -> None:
        from .workers import Worker
        worker = Worker(fn)

        def finish(result=None, error=None):
            try:
                self._workers.discard(worker)
                done(result=result, error=error)
            except RuntimeError:
                pass  # the window died between start and delivery

        worker.signals.finished.connect(lambda r: finish(result=r))
        worker.signals.error.connect(lambda e: finish(error=e))
        self._workers.add(worker)
        self.pool.start(worker)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.btn_connect.setEnabled(not busy)
        self.btn_reconnect.setEnabled(not busy)
        # Disconnect stays reachable while an automatic reconnect runs: the
        # user must always be able to get their internet back. The click is
        # remembered (_auto_stop_requested) and runs when the attempt lands.
        self.btn_disconnect.setEnabled(not busy or self._auto_pending)
        if self.status_card.btn_more is not None:
            self.status_card.btn_more.setEnabled(not busy)
        # Entering/leaving the connecting state while disconnected.
        self._refresh_tray()

    # ── doctor, speed, places ─────────────────────────────────────────────

    def _init_helpers(self) -> None:
        self._doctor_dialog: DoctorDialog | None = None
        self._speed_dialog: SpeedDialog | None = None
        self._offer_box: QMessageBox | None = None
        self._failed_box: QMessageBox | None = None
        self._offer_other = False
        self._test_delays: dict[str, float] = {}
        self._probe_failed = False
        self._tray_click = None
        self._previous_connections: tuple[str, int] | None = None
        # The network last looked at: the cheap (adapter, gateway) pair and
        # the fingerprint, and what is still to be done about it.
        self._place_key = None
        self._place_fp: str | None = None
        self._place_net = None
        self._place_looking = False
        self._place_todo = False
        self._place_ask = False
        self._place_told = False
        self._place_dialog: NewPlaceDialog | None = None

    def _on_tray_message(self) -> None:
        action, self._tray_click = self._tray_click, None
        if action is not None:
            self._show_window()
            action()

    def _fix_from_tray(self) -> None:
        self._show_window()
        self._open_doctor()

    def _show_connect_failed(self, error: str) -> None:
        box = QMessageBox(QMessageBox.Warning, tr("Connection"), error, parent=self)
        fix = box.addButton(tr("Fix it for me"), QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Ok)
        fix.clicked.connect(lambda _checked=False: self._open_doctor())
        self._failed_box = box
        box.open()

    def _sync_fix_button(self, connected: bool) -> None:
        """Hidden only while connected, alive and not seen failing."""
        silent = self._last_counters is not None and self._last_counters[1] == 0
        self.status_card.set_trouble(
            not connected or not self._xray_running or self._guard_held()
            or self._auto_pending or self._probe_failed or silent)

    # -- the doctor --

    def _doctor_context(self) -> doctor.Context:
        conn = self.conn
        return doctor.Context(
            is_connected=conn.is_connected,
            guard_held=self._guard_held,
            killswitch_active=lambda: conn.killswitch_active,
            xray_running=lambda: bool(conn.xray.is_running()) or is_xray_running(),
            alias=lambda: conn.state.alias,
            profile=self._connected_profile() or self._active_profile(),
            subscriptions=self.subs.list,
            get_profile=self.store.get,
            site_routes=copy.deepcopy(self.settings.get("site_routes") or []),
            routing=copy.deepcopy(self.settings.get("routing") or {}))

    def _open_doctor(self) -> None:
        if self._doctor_dialog is None:
            dialog = DoctorDialog(parent=self, context=self._doctor_context())
            dialog.actionRequested.connect(self._doctor_action)
            dialog.finished.connect(self._doctor_closed)
            self._doctor_dialog = dialog
        self._doctor_dialog.show()
        self._doctor_dialog.raise_()

    def _doctor_closed(self, _result: int) -> None:
        dialog, self._doctor_dialog = self._doctor_dialog, None
        if dialog is not None:
            dialog.deleteLater()

    def _doctor_actions(self) -> dict:
        """Finding.action -> handler(site). "retry" stays inside the dialog."""
        return {
            "connect": lambda _site: self._connect(),
            "reconnect": lambda _site: self._reconnect_same(),
            "switch_server": lambda _site: self._test_and_offer(),
            "try_other_server": lambda _site: self._test_and_offer(),
            "open_subscription": lambda _site: self._open_subscription(),
            "open_routes": lambda _site: self._show_page(PAGE_ROUTES),
            "send_through_tunnel": self._send_through_tunnel,
            "speed_test": lambda _site: self._open_speed(),
        }

    def _doctor_action(self, action: str, site: str) -> None:
        if self._doctor_dialog is not None:
            self._doctor_dialog.accept()
        self._doctor_actions()[action](site)

    def _reconnect_same(self) -> None:
        """Rebuild on what the tunnel is built from; connect when on nothing."""
        up = self.conn.is_connected()
        target = self._heal_target() if up else self._live_target
        if target is not None and (up or self._guard_held()):
            self._switch_to(target)
        else:
            self._connect()

    def _switch_to(self, target) -> None:
        """The normal reconnect path, to *target*."""
        if self._busy:
            return
        self._cancel_auto_retries()
        self._chosen_target = self._live_target = target
        self._set_busy(True)
        self.step_label.setText(tr("Reconnecting…"))
        self._run_async(lambda: self._conn_reconnect(target), self._on_conn_done)

    def _current_uid(self) -> str:
        profile = self._connected_profile() or self._active_profile()
        return profile.uid if profile else ""

    def _test_and_offer(self) -> None:
        """The existing delay test, then the best OTHER server by name."""
        current = self._current_uid()
        uids = [p.uid for p in self.store.list() if p.uid != current]
        if not uids:
            self._offer(tr("You have no other server. Add one first."),
                        tr("Add a server"), self._import)
            return
        self._show_page(PAGE_SERVERS)
        self._offer_other = True
        if self._test_cancel is None:
            self._start_test(uids, True)
        if self._test_cancel is None:
            self._offer_other = False  # it did not start
        else:
            self.step_label.setText(tr("Testing your other servers…"))

    def _offer_best_other(self) -> None:
        current = self._current_uid()
        others = [(delay, uid) for uid, delay in self._test_delays.items()
                  if uid != current and self.store.get(uid)]
        if not others:
            self._offer(tr("None of your other servers answered."),
                        tr("Check again"), self._open_doctor)
            return
        delay, uid = min(others)
        name = self.store.get(uid).name
        self._offer(tr("{name} answers fastest ({ms}).", name=name,
                       ms=ltr(f"{delay:.0f} ms")),
                    tr("Switch to {name}", name=name), lambda: self._use_server(uid))

    def _offer(self, text: str, button: str, action) -> None:
        box = QMessageBox(QMessageBox.Information, "sushTun", text, parent=self)
        yes = box.addButton(button, QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel).setText(tr("Cancel"))
        box.setDefaultButton(yes)
        yes.clicked.connect(lambda _checked=False: action())
        self._offer_box = box
        box.open()

    def _use_server(self, uid: str) -> None:
        profile = self.store.get(uid)
        if profile is None or self._busy:
            return
        self._activate_quietly(uid)
        if self.conn.is_connected() or self._guard_held():
            self._switch_to(profile)
        else:
            self._connect()

    def _activate_quietly(self, uid: str) -> None:
        """Make it the active server without the "reconnect to apply" prompt."""
        self.store.set_active(uid)
        self.profiles.set_active(uid)
        self._rebuild_servers_tray_menu()

    def _open_subscription(self) -> None:
        """Its page, with the row of the server's subscription outlined."""
        uid = self._current_uid()
        sub = next((s for s in self.subs.list() if uid in s.profile_uids), None)
        self._show_page(PAGE_SUBS)
        rows = self.subs_panel._rows
        for index in range(rows.count()):
            row = rows.itemAt(index).widget()
            chosen = sub is not None and row.uid == sub.uid
            row.setProperty("selected", chosen)
            row.setStyleSheet(
                f"QFrame#Card {{ border: 2px solid {ACCENT}; }}" if chosen else "")

    def _send_through_tunnel(self, site: str) -> None:
        """A drop of *site* on the server in use: same receipt and Undo."""
        profile = self._connected_profile() or self._active_profile()
        if profile is None or not site:
            return
        saved = self.settings.get("site_routes") or []
        if serverless.is_only(profile):  # no server to name: follow the main one
            items = siteroutes.release(saved, site=site)
        else:
            items = siteroutes.assign(saved, site=site, target="server",
                                      profile_uid=profile.uid)
        self._show_page(PAGE_ROUTES)
        self._save_site_routes(items, tr("{name} is saved for {server}.", name=site,
                                         server=profile.name or profile.address))

    # -- why am I slow --

    def _measuring(self) -> bool:
        dialog = getattr(self, "_speed_dialog", None)
        return dialog is not None and dialog.measuring

    def _open_speed(self) -> None:
        if self._speed_dialog is None:
            connected = self.conn.is_connected()
            profile = self._connected_profile() if connected else self._active_profile()
            chain = connected and bool(self.conn.state.chain_uid)
            dialog = SpeedDialog(
                self,
                is_xhttp=bool(profile and not chain and profile.network == "xhttp"),
                connections=profile.xhttp_connections if profile else 0,
                server_name=(profile.name or profile.address) if profile else "",
                connected=connected)
            uid = profile.uid if profile else ""
            dialog.fixRequested.connect(lambda n: self._fix_speed(uid, n))
            dialog.undoRequested.connect(self._undo_speed)
            dialog.testServersRequested.connect(self._test_from_speed)
            dialog.measured.connect(lambda line: self.log.append_line(f">> {line}"))
            dialog.finished.connect(self._speed_closed)
            self._speed_dialog = dialog
        self._speed_dialog.show()
        self._speed_dialog.raise_()

    def _speed_closed(self, _result: int) -> None:
        dialog, self._speed_dialog = self._speed_dialog, None
        if dialog is not None:
            dialog.deleteLater()

    def _set_connections(self, uid: str, count: int) -> int | None:
        """Save it and reconnect the normal way; the old number, or None."""
        profile = self.store.get(uid)
        if profile is None or self._busy:
            return None
        old, profile.xhttp_connections = profile.xhttp_connections, count
        try:
            self.store.save(profile)
        except OSError:
            return None
        self._reload_profiles()
        if self.conn.is_connected():
            self._switch_to(profile)
        return old

    def _fix_speed(self, uid: str, count: int) -> None:
        old = self._set_connections(uid, count)
        if old is not None:
            self._previous_connections = (uid, old)
        if self._speed_dialog is not None:
            self._speed_dialog.fix_result(old is not None)

    def _undo_speed(self) -> None:
        if self._previous_connections is None:
            return
        if self._set_connections(*self._previous_connections) is None:
            self.step_label.setText(tr("The setting could not be changed."))
        else:
            self._previous_connections = None

    def _test_from_speed(self) -> None:
        self._show_page(PAGE_SERVERS)
        self._start_test([p.uid for p in self.store.list()], True)

    # -- places --

    def _places_on(self) -> bool:
        return bool(self.settings.get("places_enabled"))

    def _places_config(self) -> tuple:
        return (self._places_on(), json.dumps(self.settings.get("places") or [],
                                              sort_keys=True))

    def _reset_places(self) -> None:
        """The place settings changed: forget what was seen and look again."""
        self._place_key = self._place_fp = None
        self._place_todo = self._place_ask = self._place_told = False
        if not self._places_on():
            self.conn.state.set_place("")
            self.status_card.set_place_line("")
        self._apply_polling_policy()
        self._look_for_place()

    def _look_for_place(self) -> None:
        """One cheap read of (adapter, gateway) off the UI thread; the full
        look (places.current) only when that pair changed."""
        if not self._places_on() or self._quitting or self._place_looking:
            return
        self._place_looking = True
        seen = self._place_key

        def work():
            iface = network.detect_interface()
            if iface is None:
                return None, None, False
            key = (iface.alias, iface.gateway)
            if key == seen:
                return key, None, False
            return key, places.current(), True

        def done(result=None, error=None):
            self._place_looking = False
            if error is not None or not self._places_on():
                return
            key, net, changed = result
            self._place_key = key  # None offline: the next join looks again
            if changed:
                self._place_changed(net)
            else:
                self._apply_place()

        self._run_async(work, done)

    def _place_changed(self, net) -> None:
        fp = places.fingerprint(net)
        if fp is not None and fp == self._place_fp:
            self._apply_place()
            return
        asked = {**self.settings,
                 "places_skipped": self.conn.state.skipped_places()}
        verdict = places.decide(self._place_fp, fp, asked, self.conn.is_connected())
        self._place_fp, self._place_net = fp, net
        self._place_ask = verdict == "ask"
        self._place_told = False
        self._place_todo = True  # also for "no place": its protection ends
        self._apply_place()

    def _apply_place(self) -> None:
        """Do what the current network's place says, once it is safe to."""
        if not self._place_todo or not self._places_on() or self._quitting:
            return
        # Never while blocked with no tunnel: leaving a public place must not
        # open the kill switch.
        blocked = self._guard_held() or (
            self.conn.is_connected()
            and not (self.conn.xray.is_running() or self._orphan_running))
        if self._busy or self._measuring() or self._auto_pending or blocked:
            return
        place = places.match(self.settings.get("places"), self._place_fp)
        if place is None:
            self.conn.state.set_place("")
            self.status_card.set_place_line("")
            if self._place_ask:
                self._ask_place()
            else:
                self._place_todo = False
            return
        self._place_todo = self._place_ask = False
        self.conn.state.set_place(str(place.get("id")))
        adds = self._place_adds(place)
        self._show_place_line(place, adds)
        uid = place.get("profile_uid")
        server = self.store.get(uid) if uid else None
        if server is not None and server.uid != self.store.active_uid():
            self._activate_quietly(server.uid)
        name = str(place.get("name") or "")
        if self.conn.is_connected():
            moving = server is not None and server.uid != self.conn.state.profile_uid
            missing = ("killswitch" in adds and not self.conn.killswitch_active) or (
                "firewall" in adds and not getattr(self.conn, "firewall_on", False))
            target = server if moving else self._heal_target()
            if (moving or missing) and target is not None:
                text = tr("{place}: connecting to {name}.", place=name,
                          name=target.name)
                self._notify("sushTun", text, QSystemTrayIcon.Information)
                self._switch_to(target)
                self.step_label.setText(text)
        elif place.get("auto_connect") is True and self._active_profile():
            target = self._active_profile()
            self._connect()
            self.step_label.setText(tr("{place}: connecting to {name}.", place=name,
                                       name=target.name))

    def _place_adds(self, place: dict) -> set[str]:
        """What the place turns on beyond the user's own settings."""
        adds = {key for key in ("killswitch", "firewall")
                if place.get(key) is True
                and not (self.settings.get(key) or {}).get("enabled")}
        if place.get("auto_connect") is True \
                and not (self.settings.get("startup") or {}).get("auto_connect"):
            adds.add("auto_connect")
        return adds

    def _show_place_line(self, place: dict, adds: set[str]) -> None:
        name = str(place.get("name") or "")
        if {"killswitch", "firewall"} <= adds:
            text = tr("{place}: the kill switch and the firewall are on here", place=name)
        elif "killswitch" in adds:
            text = tr("{place}: the kill switch is on here", place=name)
        elif "firewall" in adds:
            text = tr("{place}: the firewall is on here", place=name)
        elif "auto_connect" in adds:
            text = tr("{place}: connects by itself here", place=name)
        else:
            text = ""
        self.status_card.set_place_line(text)

    def _ask_place(self) -> None:
        """Ask once; from the tray, say so and ask when the window is shown."""
        if self._place_dialog is not None:
            return
        if not self._ui_visible():
            if not self._place_told:
                self._place_told = True
                self._notify(tr("New network"), tr("Click to say where you are."),
                             QSystemTrayIcon.Information)
                self._tray_click = self._apply_place
            return
        if QApplication.activeModalWidget() is not None:
            return  # a later tick asks
        dialog = NewPlaceDialog(self)
        fp, net = self._place_fp, self._place_net
        dialog.finished.connect(lambda result: self._place_answered(result, fp, net))
        self._place_dialog = dialog
        dialog.show()

    def _place_answered(self, result: int, fp: str, net) -> None:
        dialog, self._place_dialog = self._place_dialog, None
        if dialog is None or self._quitting:
            return
        kind = dialog.kind
        dialog.deleteLater()
        current = fp == self._place_fp
        if current:
            self._place_ask = self._place_todo = False
        if result != QDialog.Accepted:
            state = self.conn.state
            state.set_skipped_places(places.mark_skipped(state.skipped_places(), fp))
        else:
            label = {"home": tr("Home"), "work": tr("Work"), "public": tr("Cafe")}[kind]
            self.settings["places"] = places.remember(
                self.settings.get("places"), fp,
                getattr(net, "ssid", "") or label, kind)
            self._place_todo = self._place_todo or current
            app_settings.save(self.settings)
        self._apply_place()

    # ── frameless window chrome -------------------------------------------

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._frameless and self._handle is None:
            self._handle = self.windowHandle()
            if self._handle is not None:
                self._handle.installEventFilter(self)
        if self._frameless and sys.platform == "win32":
            titlebar.allow_snap(int(self.winId()))
        self._apply_polling_policy()
        self._refresh_status()
        if self._place_ask:
            QTimer.singleShot(0, self._apply_place)

    def hideEvent(self, event) -> None:  # noqa: N802 – Qt convention
        super().hideEvent(event)
        if self._quitting:
            return  # closeEvent just stopped the timers; don't re-arm them
        self._apply_polling_policy()

    def _edges_at(self, pos) -> Qt.Edge:
        edges = Qt.Edge(0)
        if self.isMaximized() or self.isFullScreen():
            return edges
        m = _RESIZE_MARGIN
        if pos.x() < m:
            edges |= Qt.LeftEdge
        elif pos.x() >= self.width() - m:
            edges |= Qt.RightEdge
        if pos.y() < m:
            edges |= Qt.TopEdge
        elif pos.y() >= self.height() - m:
            edges |= Qt.BottomEdge
        return edges

    def eventFilter(self, obj, event) -> bool:
        if obj is not self._handle or self._handle is None:
            return super().eventFilter(obj, event)
        kind = event.type()
        if kind == QEvent.MouseMove and event.buttons() == Qt.NoButton:
            edges = self._edges_at(event.position().toPoint())
            if edges:
                self.setCursor(_EDGE_CURSORS[edges])
                self._edge_cursor = True
            elif self._edge_cursor:
                self.unsetCursor()
                self._edge_cursor = False
        elif (kind == QEvent.MouseButtonPress
              and event.button() == Qt.LeftButton):
            edges = self._edges_at(event.position().toPoint())
            if edges and self._handle.startSystemResize(edges):
                return True
        return super().eventFilter(obj, event)

    def nativeEvent(self, event_type, message):  # noqa: N802
        if (self._frameless and sys.platform == "win32"
                and titlebar.keeps_frame_as_client(int(message))):
            return True, 0
        return False, 0  # QWidget's own answer

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            # Minimising hides the widgets as surely as hide(): pause the
            # UI-only polling, and resume on restore. macOS has no titlebar
            # but still minimises, so this runs before the titlebar guard.
            self._apply_polling_policy()
        if self.titlebar is None:
            return
        if event.type() == QEvent.ActivationChange:
            self.titlebar.set_active(self.isActiveWindow())
        if self.frame is not None and event.type() == QEvent.WindowStateChange:
            maximized = self.isMaximized() or self.isFullScreen()
            self.frame.setProperty("maximized", maximized)
            self.frame.style().unpolish(self.frame)
            self.frame.style().polish(self.frame)

    def closeEvent(self, event) -> None:
        # macOS keeps the app in the Dock, so closing hides even with no
        # tray icon (the Dock or a second launch brings it back); quitting
        # the tunnel stays Cmd+Q / Quit, which arrives with _quitting set.
        if (self.tray is not None or sys.platform == "darwin") \
                and not self._quitting:
            event.ignore()
            self.hide()
            self._hidden_to_tray = True
            if not self._told_about_tray:
                self._told_about_tray = True
                if self.tray is not None:
                    # The icon lives in the menu bar on macOS, and Quit is
                    # Cmd+Q there (Qt shows "Ctrl+Q" on other platforms).
                    hint = (tr("Still running in the menu bar. Quit from this icon's "
                               "menu, or press Cmd+Q.")
                            if sys.platform == "darwin" else
                            tr("Still running here. Quit from this icon's menu, "
                               "or press Ctrl+Q."))
                    self.tray.showMessage(
                        "sushTun", hint, QSystemTrayIcon.Information, 5000)
            return
        for t in (self.timer, self.alert_timer, self.autorefresh_timer,
                  self.route_timer, self.geo_timer, self.update_check_timer,
                  self._health_timer):
            t.stop()
        # No retry survives the app, and the guard goes with it: leaving the
        # tunnel held means leaving the internet blocked.
        self._cancel_auto_retries()
        if self._guard_held():
            try:
                self.conn.disconnect()
            except Exception:
                pass
        self.tailer.stop()
        leakcheck_mod.stop_probe()
        for dialog in (self._doctor_dialog, self._speed_dialog):
            if dialog is not None:
                dialog.reject()  # cancels the run behind it
        if self._test_cancel is not None:
            self._test_cancel.set()
        self._cancel_chain_test()
        self.pool.waitForDone(2000)
        super().closeEvent(event)
