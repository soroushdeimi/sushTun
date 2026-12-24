"""The Network page: who owns which route, what carries the traffic, and a
warning before a tunnel would clash with the LAN or another VPN.

Read-only. `open()` puts the read on a worker thread (only `_load` runs there)
and draws the result in the done callback on the UI thread; a generation
counter drops an older result that lands after a newer request.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QAbstractTableModel, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ...core import netview
from ...i18n import ltr, tr
from .. import clipboard_bridge
from ..help import set_help

# Owner keys in display order; the table groups by them.
_OWNER_ORDER = ("sushtun", "vpn", "system")
_OWNER_LABELS = {"sushtun": "sushTun", "vpn": "VPN", "system": "System"}

# The top line shows at most three warnings, then "and {n} more".
_MAX_WARNINGS = 3

# Interfaces the page never cards unless "Show all" is on: the system keeps
# these up with nothing to report (awdl/llw/anpi/ap/bridge, and the loopback).
_HIDDEN_NAME_PREFIXES = ("awdl", "llw", "anpi", "ap1", "bridge")


def _addr_label(addr: str) -> str:
    """An address as an LTR isolate, so it keeps its order inside RTL text."""
    return ltr(addr) if addr else "—"


def route_cell(route: netview.Route, key: str) -> str:
    """One cell's text. An address stays LTR-isolated so it keeps its order
    inside an RTL row. A blackhole route shows as "Blocked"; the owner is
    translated ("System" -> "سیستم" in Persian)."""
    if key == "dest":
        return tr("Blocked") if route.blocked else ltr(route.dest)
    if key == "iface":
        return ltr(route.iface)
    if key == "owner":
        return tr(_OWNER_LABELS.get(route.owner, route.owner))
    if key == "metric":
        return ltr(str(route.metric))
    if key == "gateway":
        return ltr(route.gateway) if route.gateway else "—"
    return ""


class _IfaceCard(QFrame):
    """One interface: name, kind, address, DNS, up/down."""

    def __init__(self, iface: netview.Iface) -> None:
        super().__init__()
        self.setObjectName("Card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(4)

        head = QHBoxLayout()
        head.setSpacing(8)
        name = QLabel(iface.label or iface.name)
        name.setObjectName("GroupRowLabel")
        name.setWordWrap(True)
        head.addWidget(name, 1)
        pill = QLabel(tr("Up") if iface.up else tr("Down"))
        pill.setObjectName("PillOn" if iface.up else "PillOff")
        pill.setAlignment(Qt.AlignCenter)
        head.addWidget(pill)
        outer.addLayout(head)

        self._body: list[QLabel] = []

        def body(text: str, object_name: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName(object_name)
            label.setWordWrap(True)
            outer.addWidget(label)
            self._body.append(label)
            return label

        body(tr(iface.kind), "Muted")
        addresses = " · ".join(
            _addr_label(a) for a in (iface.ipv4, iface.ipv6) if a)
        if addresses:
            body(addresses, "Mono")
        if iface.dns:
            body(ltr(", ".join(iface.dns)), "Mono")
        if iface.mtu:
            body(tr("MTU {n}", n=ltr(str(iface.mtu))), "Muted")

    def align_body(self) -> None:
        """Align the body to the leading edge. A QLabel's default alignment is
        physically left, which sits wrong on the leading edge in an RTL card;
        this reads the (now inherited) layout direction and fixes it. Called
        once the card is parented, so the direction is the window's."""
        align = (Qt.AlignRight if self.layoutDirection() == Qt.RightToLeft
                 else Qt.AlignLeft) | Qt.AlignVCenter
        for label in self._body:
            label.setAlignment(align)


class _RouteTableModel(QAbstractTableModel):
    """Backing for the "Who carries what" table. The page rebuilds the whole
    table on every snapshot (filter, details, new data), so a plain row list
    reloaded wholesale is simpler than incremental edits."""

    def __init__(self, columns: list[tuple[str, str]]) -> None:
        super().__init__()
        self.rows: list[netview.Route] = []
        self._columns = columns

    def set_columns(self, columns: list[tuple[str, str]]) -> None:
        self._columns = columns
        self.layoutChanged.emit()

    def rowCount(self, parent=None) -> int:  # noqa: N802 - Qt API
        return len(self.rows)

    def columnCount(self, parent=None) -> int:  # noqa: N802 - Qt API
        return len(self._columns)

    def data(self, index, role):  # noqa: N802 - Qt API
        if not index.isValid():
            return None
        route = self.rows[index.row()]
        key = self._columns[index.column()][0]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return route_cell(route, key)
        return None

    def headerData(self, section, orientation, role):  # noqa: N802 - Qt API
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return tr(self._columns[section][1])
        return None


class NetworkPage(QWidget):
    """The read-only Network page."""

    backRequested = Signal()   # the way out of a page that is not in the sidebar

    def __init__(self, load_snapshot=None, run_async=None) -> None:
        super().__init__()
        # load_snapshot() -> Snapshot; injectable so a test can fake it.
        self._load = load_snapshot or netview.snapshot
        # run_async(work, done) puts the read on a worker thread; the window
        # supplies it so the Refresh button never blocks the UI either.
        self._run_async = run_async
        self._snapshot: netview.Snapshot | None = None
        self._error: str | None = None
        self._generation = 0
        self._build()

    # -- construction ------------------------------------------------------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)

        # The way back. This page is not a sidebar item -- the Routes page
        # opens it -- so its only way out of here is this button.
        head = QHBoxLayout()
        head.setSpacing(8)
        self.btn_back = QPushButton(tr("Back to Routes"))
        self.btn_back.clicked.connect(self.backRequested)
        set_help(self.btn_back,
                 tr("Goes back to the Routes page."),
                 tr("Seen enough? Back to your lines."))
        head.addWidget(self.btn_back, 0, Qt.AlignLeading)
        head.addStretch(1)
        outer.addLayout(head)

        # Top: one plain sentence + warnings.
        self.summary = QLabel("")
        self.summary.setObjectName("H1")
        self.summary.setWordWrap(True)
        outer.addWidget(self.summary)
        self.warnings = QLabel("")
        self.warnings.setObjectName("Muted")
        self.warnings.setWordWrap(True)
        outer.addWidget(self.warnings)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText(tr("Filter…"))
        self.filter_edit.textChanged.connect(self._apply_filter)
        set_help(self.filter_edit,
                 tr("Shows only the routes whose destination, interface or owner "
                    "contains what you type."),
                 tr("Type \"192.168\" to see only the local-network routes."))
        toolbar.addWidget(self.filter_edit, 1)
        self.btn_details = QPushButton(tr("Show details"))
        self.btn_details.setCheckable(True)
        self.btn_details.toggled.connect(self._toggle_details)
        set_help(self.btn_details,
                 tr("Adds the technical columns (metric and gateway) to the route "
                    "table."),
                 tr("Need the exact numbers? Show details."))
        toolbar.addWidget(self.btn_details)
        self.btn_copy = QPushButton(tr("Copy report"))
        self.btn_copy.clicked.connect(self._copy_report)
        set_help(self.btn_copy,
                 tr("Puts a text report of the whole network on your clipboard."),
                 tr("Paste it into a message when someone asks how your network looks."))
        toolbar.addWidget(self.btn_copy)
        self.btn_refresh = QPushButton(tr("Refresh"))
        self.btn_refresh.clicked.connect(self.open)
        set_help(self.btn_refresh,
                 tr("Reads the network again, right now."),
                 tr("Changed something outside the app? Refresh to see it."))
        toolbar.addWidget(self.btn_refresh)
        outer.addLayout(toolbar)

        # "Connections": one card per real or VPN interface.
        conn_head = QHBoxLayout()
        conn_title = QLabel(tr("Connections"))
        conn_title.setObjectName("H1")
        conn_head.addWidget(conn_title)
        conn_head.addStretch(1)
        self.btn_show_all = QPushButton(tr("Show all"))
        self.btn_show_all.setCheckable(True)
        self.btn_show_all.toggled.connect(self._toggle_show_all)
        set_help(self.btn_show_all,
                 tr("Shows the loopback and idle virtual interfaces too."),
                 tr("Curious about every interface? Show all."))
        conn_head.addWidget(self.btn_show_all)
        outer.addLayout(conn_head)
        self.cards_host = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(8)
        outer.addWidget(self.cards_host)

        # "Who carries what": the route table.
        route_head = QLabel(tr("Who carries what"))
        route_head.setObjectName("H1")
        outer.addWidget(route_head)
        self.table = QTableView()
        self.table.setModel(_RouteTableModel(self._columns(False)))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_menu)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setStretchLastSection(True)
        outer.addWidget(self.table, 1)

        # "Include my addresses" for the report.
        self.chk_addresses = QCheckBox(tr("Include my addresses"))
        self.chk_addresses.setChecked(False)
        set_help(self.chk_addresses,
                 tr("Puts your own IP addresses in the copied report. Off, they "
                    "are replaced with x.x.x.x so the report stays shareable."),
                 tr("Sharing the report with a friend? Leave this off."))
        outer.addWidget(self.chk_addresses)

        self._rebuild()

    # -- loading -----------------------------------------------------------
    def open(self) -> None:
        """Read the network and draw it. The generation is taken here, on the
        UI thread, before the read starts; only `_load` runs on the worker, and
        the assign-and-draw happens in the done callback on the UI thread. An
        older result that lands after a newer request is dropped."""
        self._generation += 1
        generation = self._generation

        def work():
            return self._load()

        def done(result=None, error=None):
            if generation != self._generation:
                return
            self._error = error
            self._snapshot = None if error is not None else result
            self._rebuild()

        if self._run_async is not None:
            self._run_async(work, done)
        else:
            try:
                done(result=work())
            except Exception as exc:
                done(error=str(exc))

    # -- rendering ---------------------------------------------------------
    def _rebuild(self) -> None:
        if self._error is not None:
            self.summary.setText(tr("Could not read the network."))
            self.warnings.setText("")
            return
        snap = self._snapshot
        if snap is None:
            self.summary.setText(tr("Loading the network…"))
            self.warnings.setText("")
            return
        self._render_summary(snap)
        self._render_cards(snap)
        self._render_table(snap)

    def _render_summary(self, snap: netview.Snapshot) -> None:
        winner = netview.default_route(snap.routes, snap.ifaces)
        if winner is not None and winner.blocked:
            # The kill switch's blackhole is the only route left: nothing gets
            # out until the tunnel is back.
            self.summary.setText(tr("Internet is blocked until the tunnel is back."))
        elif snap.ifaces and not any(i.up for i in snap.ifaces):
            # Interfaces exist but none is up: the machine has no way out.
            self.summary.setText(tr("You are offline."))
        else:
            owner = self._owner_iface(snap)
            if owner is None:
                self.summary.setText(tr("No route carries the traffic yet."))
            elif owner.is_ours:
                # The tunnel carries the traffic over the physical link: name
                # sushTun as the carrier and the uplink as the way out, the way
                # the task's example reads ("through sushTun, over Wi-Fi").
                uplink = self._uplink(snap)
                self.summary.setText(tr(
                    "Traffic leaves through sushTun, over {uplink}.",
                    uplink=uplink.label or uplink.name if uplink
                    else tr("your network")))
            else:
                self.summary.setText(tr(
                    "Traffic leaves through {owner}, over {kind}.",
                    owner=owner.label or owner.name,
                    kind=self._kind_word(owner.kind)))
        # Warnings first and capped on their own; the command errors follow and
        # never push a warning out of the three shown.
        warnings = [self._problem_word(p) for p in self._problems(snap)]
        lines = self._cap(warnings)
        errors = [ltr(e) for e in snap.errors]
        if errors:
            lines = (lines + "\n" if lines else "") + "\n".join(errors)
        self.warnings.setText(lines)

    def _cap(self, lines: list[str]) -> str:
        """At most _MAX_WARNINGS lines, then "and {n} more"."""
        if len(lines) <= _MAX_WARNINGS:
            return "\n".join(lines)
        shown = lines[:_MAX_WARNINGS]
        shown.append(tr("and {n} more", n=len(lines) - _MAX_WARNINGS))
        return "\n".join(shown)

    def _owner_iface(self, snap: netview.Snapshot) -> netview.Iface | None:
        for iface in snap.ifaces:
            if iface.name == snap.default_iface:
                return iface
        return None

    @staticmethod
    def _uplink(snap: netview.Snapshot) -> netview.Iface | None:
        """The interface of the physical default route with the lowest metric:
        the uplink under the tunnel."""
        kinds = {i.name: i.kind for i in snap.ifaces}
        best: netview.Route | None = None
        for route in snap.routes:
            if route.dest not in ("0.0.0.0/0", "::/0"):
                continue
            if kinds.get(route.iface) not in ("wifi", "ethernet"):
                continue
            if best is None or route.metric < best.metric:
                best = route
        if best is None:
            return None
        for iface in snap.ifaces:
            if iface.name == best.iface:
                return iface
        return None

    @staticmethod
    def _kind_word(kind: str) -> str:
        return tr(kind)

    def _problems(self, snap: netview.Snapshot) -> list[netview.Problem]:
        return netview.page_warnings(snap)

    @staticmethod
    def _problem_word(problem: netview.Problem) -> str:
        if problem.kind == "second-default":
            return tr(
                "{prefix} is already the default on {iface}.",
                prefix=ltr(problem.prefix), iface=ltr(problem.iface))
        if problem.kind == "vpn-overlap":
            return tr(
                "{prefix} overlaps another VPN's route on {iface}.",
                prefix=ltr(problem.prefix), iface=ltr(problem.iface))
        return tr(
            "{prefix} overlaps your local network on {iface}.",
            prefix=ltr(problem.prefix), iface=ltr(problem.iface))

    def _render_cards(self, snap: netview.Snapshot) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        show_all = self.btn_show_all.isChecked()
        for iface in snap.ifaces:
            if not show_all and self._is_hidden_card(iface):
                continue
            card = _IfaceCard(iface)
            self.cards_layout.addWidget(card)
            card.align_body()  # the direction is only inherited once parented
        if not self.cards_layout.count():
            empty = QLabel(tr("No interfaces found."))
            empty.setObjectName("Muted")
            self.cards_layout.addWidget(empty)

    @staticmethod
    def _is_hidden_card(iface: netview.Iface) -> bool:
        # The loopback, the system's own virtual devices (awdl/llw/anpi/ap/
        # bridge), any interface without an address, and a virtual interface
        # that is down or carries only a link-local address -- all hide under
        # "Show all". A utun with a real IPv4 (or a global IPv6) is a VPN.
        if iface.kind == "loopback":
            return True
        if iface.name.startswith(_HIDDEN_NAME_PREFIXES):
            return True
        if not iface.ipv4 and not iface.ipv6:
            return True
        if iface.kind == "virtual":
            global_v6 = bool(iface.ipv6) and not iface.ipv6.startswith("fe80::")
            return not iface.up or (not iface.ipv4 and not global_v6)
        return False

    def _render_table(self, snap: netview.Snapshot) -> None:
        needle = self.filter_edit.text().strip().lower()
        rows = [r for r in snap.routes
                if not needle or needle in self._row_text(r).lower()]
        rows.sort(key=lambda r: (_OWNER_ORDER.index(r.owner)
                                 if r.owner in _OWNER_ORDER else 99, r.dest))
        model = self.table.model()
        model.set_columns(self._columns(self.btn_details.isChecked()))
        model.beginResetModel()
        model.rows = rows
        model.endResetModel()

    def _columns(self, show_details: bool) -> list[tuple[str, str]]:
        base = [("dest", "Destination"), ("iface", "Goes through"),
                ("owner", "Owner")]
        if show_details:
            base += [("metric", "Metric"), ("gateway", "Gateway")]
        return base

    def _row_text(self, route: netview.Route) -> str:
        return " ".join([route.dest, route.iface, route.owner,
                         _OWNER_LABELS.get(route.owner, route.owner)])

    def _apply_filter(self, _text: str) -> None:
        if self._snapshot is not None:
            self._render_table(self._snapshot)

    def _toggle_details(self, on: bool) -> None:
        if self._snapshot is not None:
            self._render_table(self._snapshot)

    def _toggle_show_all(self, _on: bool) -> None:
        if self._snapshot is not None:
            self._render_cards(self._snapshot)

    # -- context menu ------------------------------------------------------
    def _show_menu(self, pos) -> None:
        menu = self._menu_for(pos)
        if menu is not None:
            menu.exec(self.table.viewport().mapToGlobal(pos))

    def _menu_for(self, pos):
        """The row's context menu, or None when the click hit no row."""
        index = self.table.indexAt(pos)
        if not index.isValid():
            return None
        model = self.table.model()
        rows = getattr(model, "rows", [])
        if index.row() >= len(rows):
            return None
        route = rows[index.row()]
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        copy_addr = menu.addAction(tr("Copy address"))
        set_help(copy_addr,
                 tr("Puts this route's destination on your clipboard."),
                 tr("Paste it into a ping to test just this network."))
        copy_addr.triggered.connect(lambda: clipboard_bridge.set_text(route.dest))
        copy_row = menu.addAction(tr("Copy row"))
        set_help(copy_row,
                 tr("Puts the whole row (destination, interface, owner) on your "
                    "clipboard."),
                 tr("Handy for a message about one route."))
        copy_row.triggered.connect(
            lambda: clipboard_bridge.set_text(self._row_text(route)))
        return menu

    # -- report ------------------------------------------------------------
    def _copy_report(self) -> None:
        snap = self._snapshot
        if snap is None:
            return
        clipboard_bridge.set_text(self._report(snap))

    def _report(self, snap: netview.Snapshot) -> str:
        include = self.chk_addresses.isChecked()
        lines: list[str] = []
        if snap.ifaces and not any(i.up for i in snap.ifaces):
            lines.append(tr("You are offline."))
        else:
            owner = self._owner_iface(snap)
            if owner is not None:
                if owner.is_ours:
                    uplink = self._uplink(snap)
                    lines.append(tr(
                        "Traffic leaves through sushTun, over {uplink}.",
                        uplink=uplink.label or uplink.name if uplink
                        else tr("your network")))
                else:
                    lines.append(tr(
                        "Traffic leaves through {owner}, over {kind}.",
                        owner=owner.label or owner.name,
                        kind=self._kind_word(owner.kind)))
        for problem in self._problems(snap):
            lines.append(self._problem_word(problem))
        lines.append("")
        lines.append(tr("Connections:"))
        for iface in snap.ifaces:
            state = tr("Up") if iface.up else tr("Down")
            addrs = " ".join(a for a in (iface.ipv4, iface.ipv6) if a)
            if not include:
                addrs = _mask_addresses(addrs)
            dns = ", ".join(iface.dns) if include else ""
            entry = f"  {iface.name} ({iface.kind}, {state})"
            if addrs:
                entry += f" {addrs}"
            if dns:
                entry += f" dns {dns}"
            lines.append(entry)
        lines.append("")
        lines.append(tr("Who carries what:"))
        for route in sorted(snap.routes,
                            key=lambda r: (_OWNER_ORDER.index(r.owner)
                                           if r.owner in _OWNER_ORDER else 99,
                                           r.dest)):
            dest = tr("Blocked") if route.blocked else route.dest
            if not include:
                dest = _mask_token(dest)
            lines.append(f"  {dest} -> {route.iface} ({route.owner})")
        return "\n".join(lines)


# The well-known prefixes the report keeps: the default, the /1 and /2 halves,
# the private blocks, loopback, link-local and multicast.
_WELL_KNOWN = frozenset("""
0.0.0.0/0 ::/0
0.0.0.0/1 128.0.0.0/1
0.0.0.0/2 64.0.0.0/2 128.0.0.0/2 192.0.0.0/2
10.0.0.0/8 172.16.0.0/12 192.168.0.0/16
127.0.0.0/8 ::1/128
169.254.0.0/16 fe80::/10
224.0.0.0/4 ff00::/8
""".split())

_MAC_RE = re.compile(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", re.IGNORECASE)
_V4_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2})?\b")
# A v6 token must contain a colon, so it never eats a v4 address's octets.
_V6_RE = re.compile(r"\b(?:[0-9a-f]*:){2,}[0-9a-f]*(?:%\S+)?(?:/\d{1,3})?\b",
                    re.IGNORECASE)


def _mask_token(token: str) -> str:
    """One address/prefix/MAC token: kept when it is a well-known prefix, else
    masked (x.x.x.x for v4, :: for v6, keeping the prefix length)."""
    if token in _WELL_KNOWN:
        return token
    if _MAC_RE.fullmatch(token):
        return "xx:xx:xx:xx:xx:xx"
    addr, _, plen = token.partition("/")
    if ":" in addr:
        masked = "::"
    else:
        masked = "x.x.x.x"
    return f"{masked}/{plen}" if plen else masked


def _mask_addresses(text: str) -> str:
    """Mask every address, prefix and MAC in *text*, keeping the well-known
    prefixes."""
    def sub(match: re.Match) -> str:
        return _mask_token(match.group(0))

    text = _MAC_RE.sub(lambda m: _mask_token(m.group(0)), text)
    text = _V4_RE.sub(sub, text)
    text = _V6_RE.sub(sub, text)
    return text
