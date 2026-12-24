"""Reusable UI pieces: status card, profile panel, log view."""
from __future__ import annotations

import html
from collections.abc import Callable

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableView,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core import share as share_mod
from ..core.profiles import Profile
from ..i18n import ltr, tr
from . import clipboard_bridge, server_actions
from .flags import FLAG_H, FLAG_W
from .help import set_help
from .server_table import (
    COL_ACTIVE,
    COL_DELAY,
    COL_NAME,
    COL_SUB,
    COL_TYPE,
    COL_USED,
    OPTIONAL_COLUMNS,
    ProfileFilterProxy,
    ProfileTableModel,
    QrDialog,
    ServerUse,
    UsedForDelegate,
)
from .theme import ERR, MUTED, OK, WARN


class AlertBanner(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setVisible(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 8, 8)
        self._label = QLabel("")
        self._label.setWordWrap(True)
        self._action = QPushButton("")
        self._action.setVisible(False)
        self._action_connected = False
        close = QPushButton("✕")
        close.setFixedWidth(28)
        # A bare glyph means nothing to a screen reader or a hovering user.
        close.setToolTip(tr("Close"))
        close.setAccessibleName(tr("Close"))
        close.clicked.connect(lambda: self.setVisible(False))
        row.addWidget(self._label, 1)
        row.addWidget(self._action)
        row.addWidget(close)

    def show_alert(self, level: str, message: str, action_label: str = "",
                   action: Callable[[], None] | None = None) -> None:
        color = ERR if level == "critical" else WARN
        self.setStyleSheet(
            f"QFrame{{background:rgba(0,0,0,0.25);border:1px solid {color};"
            f"border-radius:10px;}} QLabel{{color:{color};font-weight:600;}}"
        )
        self._label.setText(message)
        # A banner shown twice with a fresh action must not also carry the
        # previous one's connection -- track whether one is connected since
        # disconnect() with nothing attached raises.
        if self._action_connected:
            self._action.clicked.disconnect()
            self._action_connected = False
        if action_label and action is not None:
            self._action.setText(action_label)
            self._action.clicked.connect(action)
            self._action_connected = True
            self._action.setVisible(True)
        else:
            self._action.setVisible(False)
        self.setVisible(True)


def _row(label: str) -> tuple[QLabel, QLabel]:
    key = QLabel(label)
    key.setObjectName("Muted")
    val = QLabel("—")
    return key, val


class StatusCard(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Card")
        grid = QGridLayout(self)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)

        title = QLabel(tr("Connection"))
        title.setObjectName("H1")
        self.pill = QLabel(tr("DISCONNECTED"))
        self.pill.setObjectName("PillOff")
        self.pill.setAlignment(Qt.AlignCenter)
        top = QHBoxLayout()
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(self.pill)
        grid.addLayout(top, 0, 0, 1, 2)

        self._vals: dict[str, QLabel] = {}
        rows = [
            (tr("Relay"), "endpoint"),
            (tr("Xray process"), "process"),
            (tr("Interface"), "iface"),
            (tr("Source IPv4"), "ip"),
            (tr("Gateway"), "gateway"),
            (tr("Tunnel ifIndex"), "tun"),
            (tr("Throughput"), "throughput"),
            (tr("Used this session"), "used"),
        ]
        for i, (label, key) in enumerate(rows, start=1):
            k, v = _row(label)
            self._vals[key] = v
            grid.addWidget(k, i, 0)
            grid.addWidget(v, i, 1)
        grid.setColumnStretch(1, 1)

    def set(self, key: str, value: str) -> None:
        if key in self._vals:
            # Throughput/usage figures ("↓ 4.2 ↑ 0.3 Mbit/s" in fa) hold
            # numbers with Latin units; an LTR isolate keeps them ordered.
            self._vals[key].setText(ltr(value or "—"))

    def set_connected(self, connected: bool) -> None:
        self.pill.setText(tr("CONNECTED") if connected else tr("DISCONNECTED"))
        self.pill.setObjectName("PillOn" if connected else "PillOff")
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)


class _ServerTableCore(QWidget):
    """The server table's reusable core: model, proxy, multi-select table,
    context menu, header menu and share/QR, extracted from ProfilePanel so
    the old panel and the new ServersPage behave identically. The filter
    input and the toolbar buttons exist here as widgets but the consumer
    places them in its own layout (the panel puts the toolbar below the
    table, the page above it)."""

    importRequested = Signal()
    editRequested = Signal(str)
    duplicateRequested = Signal(str)
    deleteRequested = Signal(str)
    activated = Signal(str)
    deleteManyRequested = Signal(list)
    testRealDelayRequested = Signal(list)
    tcpPingRequested = Signal(list)
    cancelTestRequested = Signal()
    useFastestRequested = Signal(str)
    removeFailedRequested = Signal()
    removeDuplicatesRequested = Signal()
    connectServerRequested = Signal(str)
    localProxyRequested = Signal(str)
    siteRoutesRequested = Signal(str)
    chainRequested = Signal(str)
    dialogDone = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        if not hasattr(self, "_layout"):
            self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)

        # Widgets the consumer arranges itself; parenting them here stops
        # a consumer that skips one from leaving it orphaned and top-level.
        self.filter_edit = QLineEdit(self)
        self.filter_edit.setPlaceholderText(tr("Filter by name or address…"))
        set_help(self.filter_edit,
                 tr("Shows only the servers whose name or address contains what you "
                    "type. Test works on just the ones shown."),
                 tr("Type \"de\" to see only your German servers."))

        self.model = ProfileTableModel()
        self.proxy = ProfileFilterProxy()
        self.proxy.setSourceModel(self.model)
        self.filter_edit.textChanged.connect(self.proxy.set_needle)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setIconSize(QSize(FLAG_W, FLAG_H))

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        for col in (COL_ACTIVE, COL_DELAY, *[c for c, _ in OPTIONAL_COLUMNS]):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setStretchLastSection(False)
        # Sampling keeps ResizeToContents fast on thousands of rows.
        header.setResizeContentsPrecision(30)
        # Transport already implies Type; both stay in the header menu.
        self.table.setColumnHidden(COL_TYPE, True)
        self.table.setColumnHidden(COL_SUB, True)
        self.table.setItemDelegateForColumn(COL_USED, UsedForDelegate(self.table))
        header.setContextMenuPolicy(Qt.CustomContextMenu)
        header.customContextMenuRequested.connect(self._show_header_menu)

        self.table.setSortingEnabled(True)
        # setSortingEnabled(True) sorts by section 0 immediately; undo that
        # so the table keeps the store's order until a header is clicked.
        header.setSortIndicator(-1, Qt.AscendingOrder)

        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_menu)
        self.table.doubleClicked.connect(lambda _i: self._emit_current(self.editRequested))
        self.table.selectionModel().selectionChanged.connect(self._on_selection_changed)
        self._layout.addWidget(self.table, 1)

        # An empty table says what to do next instead of showing a blank grid.
        self.empty_hint = QLabel(self.table.viewport())
        self.empty_hint.setObjectName("Muted")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setMinimumWidth(320)
        hint_layout = QVBoxLayout(self.table.viewport())
        hint_layout.addWidget(self.empty_hint, 0, Qt.AlignCenter)
        for signal in (self.proxy.rowsInserted, self.proxy.rowsRemoved,
                       self.proxy.modelReset, self.proxy.layoutChanged):
            signal.connect(self._update_empty_hint)
        self._update_empty_hint()

        # Toolbar buttons, placed by the consumer's own layout.
        self._testing = False
        self.btn_import = QPushButton(tr("Import"), self)
        self.btn_import.setObjectName("Primary")
        self.btn_import.clicked.connect(self.importRequested)
        set_help(self.btn_import,
                 tr("Adds servers: paste a link or a subscription address, a config, "
                    "or load a QR image."),
                 tr("A friend sent you a vless:// link? Paste it here and you're done."))

        self.btn_test = QToolButton(self)
        self.btn_test.setText(tr("Test"))
        self.btn_test.setPopupMode(QToolButton.MenuButtonPopup)
        self.btn_test.clicked.connect(lambda: self._start_test(real=True))
        set_help(self.btn_test,
                 tr("Checks how quickly the servers in the list answer and fills the "
                    "Delay column. While it runs, this button becomes Cancel."),
                 tr("Back from a trip? Re-test to see which servers still work."))
        test_menu = QMenu(self.btn_test)
        real = test_menu.addAction(tr("Real delay"), lambda: self._start_test(real=True))
        set_help(real,
                 tr("Loads a small page through each server, like a real visit. "
                    "Slower, but it shows what you will actually get."),
                 tr("A server that answers ping yet won't open pages? This catches it."))
        ping = test_menu.addAction(tr("TCP ping"), lambda: self._start_test(real=False))
        set_help(ping,
                 tr("Only checks that each server's port answers, without loading "
                    "anything. Quick, but it can't tell whether the server really works."),
                 tr("Hundreds of servers? Ping them first to weed out the dead ones."))
        test_menu.setToolTipsVisible(True)
        self.btn_test.setMenu(test_menu)

        self.btn_fastest = QPushButton(tr("Use fastest"), self)
        self.btn_fastest.clicked.connect(self._use_fastest)
        set_help(self.btn_fastest,
                 tr("Switches to the server with the lowest delay in your last test. "
                    "Run Test first, otherwise there is nothing to compare."),
                 tr("Twenty servers and no idea which one? One click picks the quickest."))

        self.btn_more = QToolButton(self)
        self.btn_more.setText("⋯")
        self.btn_more.setPopupMode(QToolButton.InstantPopup)
        more_menu = QMenu(self.btn_more)
        # addAction takes a callable; a SignalInstance is not one, so trigger
        # it via a lambda or the menu action dies with "not callable".
        failed = more_menu.addAction(
            tr("Remove failed"), lambda checked=False: self.removeFailedRequested.emit()
        )
        set_help(failed,
                 tr("Deletes the servers whose last test failed, except the active "
                    "one. You are asked first."),
                 tr("Imported 80 servers and half are dead? Test, then sweep them away."))
        dupes = more_menu.addAction(
            tr("Remove duplicates"),
            lambda checked=False: self.removeDuplicatesRequested.emit(),
        )
        set_help(dupes,
                 tr("Deletes extra copies of the same server (same protocol, address, "
                    "port and ID) and keeps one. You are asked first."),
                 tr("Imported the same subscription twice? This tidies up."))
        more_menu.setToolTipsVisible(True)
        self.btn_more.setMenu(more_menu)
        set_help(self.btn_more,
                 tr("Cleanup tools for the server list."),
                 tr("Tidy up after a big import in two clicks."),
                 title=tr("More server actions"))

        self.btn_import.setAccessibleName(tr("Import"))
        self.btn_test.setAccessibleName(tr("Test"))
        self.btn_fastest.setAccessibleName(tr("Use fastest"))
        self.btn_more.setAccessibleName(tr("More server actions"))

    def set_filter_text(self, text: str) -> None:
        self.filter_edit.setText(text)

    # -- population ----------------------------------------------------
    def _update_empty_hint(self, *_args) -> None:
        if self.proxy.rowCount():
            self.empty_hint.hide()
            return
        if self.model.rowCount():
            self.empty_hint.setText(tr("No servers match the filter."))
        else:
            self.empty_hint.setText(tr("No servers yet. Import a link, or add a subscription."))
        self.empty_hint.show()

    def set_profiles(self, profiles: list[Profile], active_uid: str | None) -> None:
        # A full reload (import/edit/delete/subscription refresh) must not
        # collapse a multi-selection down to one row: keep whatever's still
        # selectable, or fall back to the active row on a first load.
        previous = self.selected_uids()
        self.model.set_profiles(profiles, active_uid)
        self.proxy.reapply_sort()  # fresh rows arrive in store order
        keep = [u for u in previous if self.model.row_of_uid(u) is not None]
        if not keep and active_uid and self.model.row_of_uid(active_uid) is not None:
            keep = [active_uid]
        self._reselect(keep)

    def set_active(self, uid: str) -> None:
        # Just the ● marker moves, no reset -- selecting a row to activate
        # it must not disturb a multi-selection made for Test/Delete.
        self.model.set_active_uid(uid)
        if self.proxy.sorted_column in (COL_ACTIVE, COL_USED):
            self.proxy.reapply_sort()

    def set_results(self, results: dict) -> None:
        self.model.set_results(results)
        if self.proxy.sorted_column == COL_DELAY:
            self.proxy.reapply_sort()

    def set_sub_names(self, names: dict) -> None:
        self.model.set_sub_names(names)
        if self.proxy.sorted_column == COL_SUB:
            self.proxy.reapply_sort()

    def set_uses(self, uses: dict[str, ServerUse]) -> None:
        self.model.set_uses(uses)
        if self.proxy.sorted_column == COL_USED:
            self.proxy.reapply_sort()

    def update_result(
        self, uid: str, delay_ms: float | None, error: str | None, skipped: bool = False,
    ) -> None:
        self.model.update_result(uid, delay_ms, error, skipped)
        if self.proxy.sorted_column == COL_DELAY:
            self.proxy.reapply_sort()

    def update_detail(self, uid: str, fields: dict) -> None:
        self.model.update_detail(uid, fields)

    def set_testing(self, active: bool) -> None:
        self._testing = active
        self.btn_test.setText(tr("Cancel") if active else tr("Test"))
        self.btn_fastest.setEnabled(not active)
        self.btn_more.setEnabled(not active)

    def _reselect(self, uids: list[str]) -> None:
        if not uids:
            return
        selection = QItemSelection()
        last_col = self.model.columnCount() - 1
        first_proxy_idx = None
        for uid in uids:
            row = self.model.row_of_uid(uid)  # a *source* row; map both ends from it
            if row is None:
                continue
            start = self.proxy.mapFromSource(self.model.index(row, 0))
            end = self.proxy.mapFromSource(self.model.index(row, last_col))
            if not start.isValid():
                continue
            selection.select(start, end)
            first_proxy_idx = first_proxy_idx or start
        if first_proxy_idx is None:
            return
        # Programmatic reselect after a reload must not re-fire `activated`
        # (that would re-persist the same active uid on every refresh, and
        # a multi-row reselect would collapse straight back to one anyway).
        sel_model = self.table.selectionModel()
        sel_model.blockSignals(True)
        sel_model.select(selection, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        # QTableView.setCurrentIndex() applies its own ClearAndSelect command
        # and would collapse the multi-row selection just made above; set
        # the current index on the selection model directly instead, with
        # NoUpdate so it doesn't touch the selection at all.
        sel_model.setCurrentIndex(first_proxy_idx, QItemSelectionModel.NoUpdate)
        sel_model.blockSignals(False)

    # -- selection / lookups ---------------------------------------------
    def current_uid(self) -> str | None:
        idx = self.table.currentIndex()
        if not idx.isValid():
            return None
        p = self.model.profile_at(self.proxy.mapToSource(idx).row())
        return p.uid if p else None

    def selected_uids(self) -> list[str]:
        uids = []
        for idx in self.table.selectionModel().selectedRows():
            p = self.model.profile_at(self.proxy.mapToSource(idx).row())
            if p:
                uids.append(p.uid)
        return uids

    def visible_uids(self) -> list[str]:
        """Uids in the table's current visible order (post header-sort)."""
        uids = []
        for row in range(self.proxy.rowCount()):
            p = self.model.profile_at(self.proxy.mapToSource(self.proxy.index(row, 0)).row())
            if p:
                uids.append(p.uid)
        return uids

    def _profile(self, uid: str) -> Profile | None:
        row = self.model.row_of_uid(uid)
        return self.model.profile_at(row) if row is not None else None

    def _emit_current(self, signal) -> None:
        uid = self.current_uid()
        if uid:
            signal.emit(uid)

    def _on_selection_changed(self, *_args) -> None:
        # Only a single selected row means "activate this one": a Ctrl-click
        # extending the selection to two rows must not immediately persist
        # whichever of them happens to be `current`, or Test/Delete could
        # never see more than one uid (the very next reload would reselect
        # just the newly-"activated" row).
        uids = self.selected_uids()
        if len(uids) == 1:
            self.activated.emit(uids[0])

    # -- toolbar / menu actions -------------------------------------------
    def _start_test(self, real: bool) -> None:
        if self._testing:
            self.cancelTestRequested.emit()
            return
        uids = self.visible_uids()
        if not uids:
            return
        (self.testRealDelayRequested if real else self.tcpPingRequested).emit(uids)

    def _use_fastest(self) -> None:
        uid = self.model.fastest_uid()
        if uid:
            self.useFastestRequested.emit(uid)

    def _delete_selected(self, uids: list[str]) -> None:
        if len(uids) == 1:
            self.deleteRequested.emit(uids[0])
        else:
            self.deleteManyRequested.emit(uids)

    def _no_share_link(self) -> None:
        QMessageBox.information(self, tr("No share link"),
                                tr("No share link for this server type."))

    def _copy_link(self, uid: str) -> None:
        p = self._profile(uid)
        if not p:
            return
        link = share_mod.share_link(p)
        if link is None:
            self._no_share_link()
            return
        clipboard_bridge.set_text(link)

    def _show_qr(self, uid: str) -> None:
        p = self._profile(uid)
        if not p:
            return
        link = share_mod.share_link(p)
        if link is None:
            self._no_share_link()
            return
        dlg = QrDialog(p.name, link, self)
        dlg.exec()
        dlg.deleteLater()

    # -- the three "use at the same time" dialogs -------------------------
    # What each dialog reads is filled in by the consumer (the window owns the
    # settings and the chain store); a bare table simply offers nothing extra.
    dialog_data: Callable[[str], dict] | None = None

    def _run_dialog(self, kind: str, uid: str) -> None:
        """Run one of the server_actions dialogs and hand it back to the
        consumer through dialogDone. A cancelled dialog does nothing, and so
        does one the user left without an outcome."""
        p = self._profile(uid)
        data = (self.dialog_data(uid) if self.dialog_data else {}) or {}
        make = {
            "local": lambda: server_actions.LocalProxyDialog(
                p, data.get("ports", set()), data.get("existing"), self),
            "sites": lambda: server_actions.SiteRoutesDialog(
                p, data.get("owners", {}), data.get("routes", []), self),
            "chain": lambda: server_actions.ChainDialog(
                p, data.get("chains", []), data.get("profiles", []), self),
        }[kind]()
        if not make.exec():
            make.deleteLater()
            return
        outcome = make.outcome
        make.deleteLater()
        if outcome is None:
            return
        self.dialogDone.emit((make, outcome))

    def _build_context_menu(self, uids: list[str]) -> QMenu | None:
        if not uids:
            return None
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        if len(uids) == 1:
            uid = uids[0]
            set_help(menu.addAction(tr("Connect to this server"),
                                    lambda: self.connectServerRequested.emit(uid)),
                     tr("Makes this the active server and connects in one click, so "
                        "everything on this computer uses it."),
                     tr("Found a quick one? Right-click it and connect."))
            set_help(menu.addAction(tr("Set active"), lambda: self.activated.emit(uid)),
                     tr("Makes this the server that Connect uses."),
                     tr("Found a quick one? Set it active, then connect."))
            menu.addSeparator()
            at_once = menu.addMenu(tr("Use at the same time"))
            set_help(at_once.menuAction(),
                     tr("Ways to use this server besides the main connection: a port "
                        "of its own, some sites of their own, or a chain."),
                     tr("One app on its own port while the rest stays on the tunnel."))
            set_help(at_once.addAction(tr("Local proxy on a port…"),
                                       lambda: self._run_dialog("local", uid)),
                     tr("A port of its own on 127.0.0.1, speaking SOCKS5 and HTTP, "
                        "that always leaves through this server."),
                     tr("Give your download manager a port and keep the rest."))
            set_help(at_once.addAction(tr("Send sites through this server…"),
                                       lambda: self._run_dialog("sites", uid)),
                     tr("Lists the sites that always leave through this server; every "
                        "other site is untouched."),
                     tr("The sites that only open from this country."))
            set_help(at_once.addAction(tr("Add to chain…"),
                                       lambda: self._run_dialog("chain", uid)),
                     tr("Adds this server as the last hop of a chain, or starts a new "
                        "chain with it."),
                     tr("A relay inside the country, then this server abroad."))
            at_once.setToolTipsVisible(True)
        set_help(menu.addAction(tr("Test real delay"),
                                lambda: self.testRealDelayRequested.emit(uids)),
                 tr("Loads a small page through the selected server(s) and times it."),
                 tr("Select your three favourites and see which one is quickest today."))
        set_help(menu.addAction(tr("TCP ping"), lambda: self.tcpPingRequested.emit(uids)),
                 tr("Only checks that the selected server(s) answer, without loading "
                    "anything."),
                 tr("A quick \"is it even awake?\" check."))
        if len(uids) == 1:
            set_help(menu.addAction(tr("Copy share link"), lambda: self._copy_link(uids[0])),
                     tr("Puts this server's link on your clipboard. Anyone who has "
                        "it can use the server, so share it with care."),
                     tr("Paste it into a chat to give a friend the same server."))
            set_help(menu.addAction(tr("Show QR"), lambda: self._show_qr(uids[0])),
                     tr("Shows this server's link as a QR code another phone can scan."),
                     tr("Set up your phone by pointing its camera at the screen."))
            menu.addSeparator()
            set_help(menu.addAction(tr("Edit"), lambda: self.editRequested.emit(uids[0])),
                     tr("Opens this server's details so you can change them."),
                     tr("Fix a typo in the name, or swap in a new port."))
            set_help(menu.addAction(tr("Clone"),
                                    lambda: self.duplicateRequested.emit(uids[0])),
                     tr("Makes a copy you can tweak without touching the original."),
                     tr("Try a different port on a copy, and keep the working one safe."))
        menu.addSeparator()
        set_help(menu.addAction(tr("Delete"), lambda: self._delete_selected(uids)),
                 tr("Removes the selected server(s) from your list."),
                 tr("Get rid of the ones that never worked."))
        return menu

    def _show_menu(self, pos) -> None:
        menu = self._build_context_menu(self.selected_uids())
        if menu is None:
            return
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _build_header_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for col, label in OPTIONAL_COLUMNS:
            action = menu.addAction(tr(label))
            action.setCheckable(True)
            action.setChecked(not self.table.isColumnHidden(col))
            action.toggled.connect(lambda checked, c=col: self.table.setColumnHidden(c, not checked))
            set_help(action,
                     tr("Shows or hides the {column} column.", column=tr(label)),
                     tr("Too cluttered? Hide what you never look at."))
        return menu

    def _show_header_menu(self, pos) -> None:
        menu = self._build_header_menu()
        menu.exec(self.table.horizontalHeader().viewport().mapToGlobal(pos))


class ProfilePanel(_ServerTableCore):
    # Thin layout wrapper around _ServerTableCore: heading, filter, then the
    # toolbar under the table, exactly as before the extraction.
    def __init__(self) -> None:
        super().__init__()
        layout = self._layout
        header = QLabel(tr("Servers"))
        header.setObjectName("H1")
        layout.insertWidget(0, header)
        layout.insertWidget(1, self.filter_edit)

        toolbar = QHBoxLayout()
        for w in (self.btn_import, self.btn_test, self.btn_fastest, self.btn_more):
            toolbar.addWidget(w)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)


class LogView(QTextEdit):
    """The live log: a capped buffer with a debounced text filter.

    Filtering must stay cheap on a 5000-line buffer: typing only restarts a
    single-shot timer (one full re-render per pause, never one per
    keystroke), and lines appended while a filter is active are matched
    incrementally instead. The timer is single-shot, so nothing ticks while
    the view sits idle or hidden.
    """

    _MAX_LINES = 5000  # mirrors the maximumBlockCount below
    _FILTER_DELAY_MS = 250

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Log")
        self.setReadOnly(True)
        self.setFont(QFont("Cascadia Code", 10))
        self.document().setMaximumBlockCount(5000)
        # Every line kept (oldest first, newest win the cap) plus what the
        # view shows right now, so Copy reproduces exactly the visible text
        # without an HTML round-trip and the filter can re-render from it.
        self._lines: list[str] = []
        self._shown: list[str] = []
        self._needle = ""
        self._pending_filter = ""
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self._FILTER_DELAY_MS)
        self._debounce.timeout.connect(self._on_filter_timeout)
        # An empty log says what to do next instead of a blank panel (same
        # viewport-overlay pattern as the server table's empty hint).
        self.empty_hint = QLabel(self.viewport())
        self.empty_hint.setObjectName("Muted")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setMinimumWidth(280)
        self.empty_hint.setText(tr("Connect to see xray's output here."))
        hint_layout = QVBoxLayout(self.viewport())
        hint_layout.addWidget(self.empty_hint, 0, Qt.AlignCenter)
        self._update_hint()

    @staticmethod
    def _markup(line: str) -> str:
        color = MUTED
        if "[Warning]" in line or "failed" in line:
            color = WARN
        if "[Error]" in line or "panic" in line:
            color = ERR
        if "started" in line:
            color = OK
        return f'<span style="color:{color}">{html.escape(line)}</span>'

    def append_line(self, line: str) -> None:
        self.append_lines([line])

    def append_lines(self, lines: list[str]) -> None:
        # One append per batch: per-line appends stall the UI on busy logs.
        if not lines:
            return
        self._lines.extend(lines)
        del self._lines[:-self._MAX_LINES]  # cap, newest kept; empty slice when short
        show = [ln for ln in lines
                if not self._needle or self._needle in ln.lower()]
        self._shown.extend(show)
        del self._shown[:-self._MAX_LINES]
        self._update_hint()
        if not show:
            return
        self.append("<br>".join(self._markup(ln) for ln in show))
        self.moveCursor(QTextCursor.End)

    def set_filter(self, text: str) -> None:
        # A keystroke only restarts the timer; the expensive re-render waits
        # until typing pauses (see _on_filter_timeout).
        self._pending_filter = text
        self._debounce.start()

    def _on_filter_timeout(self) -> None:
        if self._pending_filter.strip().lower() == self._needle:
            return
        self._apply_filter()

    def _apply_filter(self) -> None:
        self._needle = self._pending_filter.strip().lower()
        self._shown = [ln for ln in self._lines
                       if not self._needle or self._needle in ln.lower()]
        self.clear()
        if self._shown:
            self.append("<br>".join(self._markup(ln) for ln in self._shown))
            self.moveCursor(QTextCursor.End)
        self._update_hint()

    def visible_text(self) -> str:
        """What the view shows right now (filter applied), as plain text."""
        return "\n".join(self._shown)

    def copy_visible(self) -> None:
        clipboard_bridge.set_text(self.visible_text())

    def clear_log(self) -> None:
        self._lines.clear()
        self._shown.clear()
        self.clear()
        self._update_hint()

    def _update_hint(self) -> None:
        # The hint tracks real output, not the filter: a filter matching
        # nothing leaves a blank view, which is an answer, not an invitation.
        self.empty_hint.setVisible(not self._lines)
