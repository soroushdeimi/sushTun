"""The Routes page: the connection card, the row of site tickets, the map of
every line that leaves this computer, the two small ways in, and the 310 px
detail panel beside the map. The panel also lists the apps on its line.

The map is its own widget, `ui/route_map.py`; `map_factory` lets a test put a
probe with the same signals in its place. The tickets are `ui/tickets.py`'s
and the drag that follows one is `ui/route_drag.py`'s."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core import siteroutes
from ...i18n import tr
from ..help import set_help
from ..route_drag import ANOTHER_KEY, PickBar, RouteDrag, item_of, offers
from ..route_map import RouteMap
from ..routes_model import MapState, RouteLine
from ..routes_panel import RoutePanel
from ..routes_state import apps_on
from ..theme import LINE, MUTED, SUNKEN, SURFACE
from ..tickets import TicketStrip

# The panel's width, from the design: 310 px on the trailing side.
PANEL_WIDTH = 310
# A frame narrower than this has no room for both: the panel covers the map.
PANEL_BESIDE_FROM = 830
RIM = 4                  # px: keeps the frame's corners clear of the map
SMALL_ACTION_HEIGHT = 28


class RoutesPage(QWidget):
    lineSelected = Signal(str)
    laneRecordsRequested = Signal()
    hotspotRequested = Signal()
    importRequested = Signal(str)   # "link" | "qr" | "file"
    droppedFile = Signal(str)       # a local file path, from a drop
    networkDetailsRequested = Signal()
    openPageRequested = Signal(str)
    reconnectRequested = Signal()   # the quiet bar's button
    testRequested = Signal()        # "Test my servers"
    # A saved site route changed, by the drag: the window saves the list,
    # refreshes the map and the badges, and offers the reconnect.
    siteRoutesChanged = Signal(list, str)  # the list, what the receipt says
    # The receipt's Undo: the window puts the exact list back.
    undoRequested = Signal()
    # The first-use hint was dismissed (a pick, or its close button): the
    # window remembers it in settings.
    firstUseSeen = Signal()

    def __init__(self, map_factory=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._map = (map_factory or RouteMap)()
        # The lines of the last state drawn, so `select()` can show a line's
        # own name without the window handing them over again.
        self._lines: list[RouteLine] = []
        # Whether the first-use hint is on screen: a pick turns it off and
        # reports it once, so the window never shows it twice.
        self._first_use = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)

        # The connection card: the window puts it here, above everything else
        # on the page. The map goes directly below it.
        self.header_slot = QVBoxLayout()
        self.header_slot.setContentsMargins(0, 0, 0, 0)
        self.header_slot.setSpacing(10)
        outer.insertLayout(0, self.header_slot)

        # -- the page's own top row: the two ways in, small, on the trailing
        # side. The window's title row already says which page this is.
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        top.addStretch(1)

        self.btn_network_details = QPushButton(tr("Network details"))
        self.btn_network_details.setObjectName("SmallAction")
        set_help(self.btn_network_details,
                 tr("Which interface carries your traffic, and which route owns "
                    "each destination."),
                 tr("Wondering whether a site goes through the tunnel? Look here."))
        self.btn_network_details.clicked.connect(self.networkDetailsRequested)
        self.btn_network_details.setFixedHeight(SMALL_ACTION_HEIGHT)
        top.addWidget(self.btn_network_details)

        # The "+" button: the three ways a line gets here, and nothing else.
        self.btn_add = QToolButton(self)
        self.btn_add.setText(tr("Add a tunnel"))
        self.btn_add.setPopupMode(QToolButton.InstantPopup)
        self.btn_add.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.btn_add.setMenu(self._add_menu())
        self.btn_add.setAccessibleName(tr("Add a tunnel"))
        self.btn_add.setObjectName("SmallAction")
        set_help(self.btn_add,
                 tr("Adds a line to the map: paste a share link, read a QR "
                    "picture, or open a WireGuard .conf or an OpenVPN .ovpn."),
                 tr("Your provider sent you a file or a link? Add it here."))
        self.btn_add.setFixedHeight(SMALL_ACTION_HEIGHT)
        top.addWidget(self.btn_add)
        outer.addLayout(top)

        # -- the row of site tickets, pinned above the map: the ready-made
        # groups, the user's own typed sites, then "+ Site address".
        self.tickets = TicketStrip(self)
        outer.addWidget(self.tickets)

        # -- the drag that follows a picked ticket, over this page's map.
        self._facts = None
        self._servers = lambda: ()
        self.pick_bar = PickBar(self)
        self._drag = RouteDrag(self.tickets, self._map, self.pick_bar,
                               self._judge, parent=self)
        self._drag.dropped.connect(self._site_dropped)
        self._drag.anotherRequested.connect(self._choose_server)
        self._drag.started.connect(self._first_picked)
        self._drag.testRequested.connect(self.testRequested)
        self.tickets.addressEntered.connect(lambda host: self._drag.pick(f"site:{host}"))
        self.tickets.modeChanged.connect(lambda _mode: self._drag.cancel())

        # A file dropped anywhere on the page. AcceptDrops is on the page, not
        # on the map: the map draws the file, it does not take it.
        self.setAcceptDrops(True)

        # -- the quiet bar: the saved lanes are not what the running tunnel
        # carries. One line, one button, and the button is the only way it is
        # ever applied -- nothing here reconnects on its own.
        self.bar = QFrame()
        self.bar.setObjectName("ReconnectBar")
        self.bar.setStyleSheet(
            f"QFrame#ReconnectBar{{background:{SURFACE};"
            f"border:1px solid {LINE};border-radius:10px;}}"
            f"QFrame#ReconnectBar QLabel{{background:transparent;color:{MUTED};}}"
        )
        self.bar.setVisible(False)
        bar_row = QHBoxLayout(self.bar)
        bar_row.setContentsMargins(12, 8, 12, 8)
        bar_row.setSpacing(10)
        self.bar_label = QLabel(tr("Reconnect to apply"))
        self.bar_label.setObjectName("Muted")
        self.bar_label.setWordWrap(True)
        bar_row.addWidget(self.bar_label, 1)
        self.btn_reconnect = QPushButton(tr("Reconnect"))
        self.btn_reconnect.setObjectName("Primary")
        self.btn_reconnect.clicked.connect(self.reconnectRequested)
        set_help(self.btn_reconnect,
                 tr("Restarts the connection so the change you just made takes "
                    "effect."),
                 tr("Changed a tunnel while connected? Press this and it "
                    "applies in a few seconds."))
        bar_row.addWidget(self.btn_reconnect)
        outer.addWidget(self.bar)

        # -- the receipt bar: what a drop saved, with Undo and the existing
        # Reconnect. The clock means saved; only the check means applied, and
        # the page never decides that on its own -- the window tells it.
        self.receipt = QFrame()
        self.receipt.setObjectName("SiteReceipt")
        self.receipt.setStyleSheet(
            f"QFrame#SiteReceipt{{background:{SURFACE};"
            f"border:1px solid {LINE};border-radius:10px;}}"
            f"QFrame#SiteReceipt QLabel{{background:transparent;}}"
        )
        self.receipt.setVisible(False)
        receipt_row = QHBoxLayout(self.receipt)
        receipt_row.setContentsMargins(12, 8, 12, 8)
        receipt_row.setSpacing(10)
        self.receipt_label = QLabel("")
        self.receipt_label.setWordWrap(True)
        receipt_row.addWidget(self.receipt_label, 1)
        self.btn_undo = QPushButton(tr("Undo"))
        self.btn_undo.clicked.connect(self.undoRequested)
        set_help(self.btn_undo,
                 tr("Puts the site back where it was before this drop."),
                 tr("Dropped a site on the wrong line? Undo and drop it "
                    "again."))
        receipt_row.addWidget(self.btn_undo)
        self.btn_receipt_reconnect = QPushButton(tr("Reconnect"))
        self.btn_receipt_reconnect.setObjectName("Primary")
        self.btn_receipt_reconnect.clicked.connect(self.reconnectRequested)
        receipt_row.addWidget(self.btn_receipt_reconnect)
        self.btn_receipt_test = QPushButton(tr("Test my servers"))
        self.btn_receipt_test.setObjectName("Primary")
        self.btn_receipt_test.clicked.connect(self.testRequested)
        self.btn_receipt_test.hide()
        receipt_row.addWidget(self.btn_receipt_test)
        self._news = False   # the bar holds news, not a saved change
        outer.addWidget(self.receipt)

        # -- the map in a sunken frame, like the Servers table's; the
        # four-pixel rim keeps the frame's corners clear of the map's edges.
        self.frame = QFrame()
        self.frame.setObjectName("RouteMapFrame")
        self.frame.setStyleSheet(
            f"QFrame#RouteMapFrame{{background:{SUNKEN};"
            f"border:1px solid {LINE};border-radius:10px;}}"
        )
        # A map with many lines is taller than a small window: it scrolls.
        self.map_scroll = QScrollArea()
        self.map_scroll.setObjectName("RouteMapScroll")
        self.map_scroll.setStyleSheet(
            "QScrollArea#RouteMapScroll, QWidget#RouteMap{background:transparent;}")
        self._map.setObjectName("RouteMap")
        self.map_scroll.setFrameShape(QScrollArea.NoFrame)
        self.map_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.map_scroll.setWidgetResizable(True)
        self.map_scroll.setWidget(self._map)
        self._frame_layout = QVBoxLayout(self.frame)
        self._frame_layout.setContentsMargins(RIM, RIM, RIM, RIM)
        self._frame_layout.addWidget(self.map_scroll)

        # -- the detail panel: empty and hidden until a line is selected. It is
        # placed by hand, beside the map or over it (`_place_panel`).
        self.panel = RoutePanel(self.frame)
        self.panel.setFixedWidth(PANEL_WIDTH)
        self.panel.setVisible(False)
        self.panel.closed.connect(self._panel_closed)
        self.panel.openPageRequested.connect(self.openPageRequested)
        # The line's apps, each with Move and Remove, above the panel's body.
        self.line_apps = QWidget(self.panel)
        self.line_apps.setStyleSheet("background:transparent;")
        QVBoxLayout(self.line_apps).setContentsMargins(0, 0, 0, 0)
        self.panel.layout().insertWidget(
            self.panel.layout().indexOf(self.panel.scroll), self.line_apps)
        self.line_apps.hide()
        self._line_apps_shown: list = []

        self.frame.installEventFilter(self)
        outer.addWidget(self.frame, 1)
        # Last on the page, always in the same place under the map.
        outer.addWidget(self.pick_bar)

        # The map's own signals, forwarded to the page's. A map that carries
        # none of them (another widget through `map_factory`) simply forwards
        # nothing, rather than failing to build the page.
        for name, target in (("lineActivated", self.lineSelected),
                             ("hotspotActivated", self.hotspotRequested),
                             ("importRequested", self.importRequested)):
            source = getattr(self._map, name, None)
            if source is not None:
                source.connect(target)

    # -- public API ----------------------------------------------------------

    def select(self, key: str | None, record=None) -> None:
        """Show one line's details; None closes the panel.

        *record* is the saved lane behind a `lane:<uid>` line, so the panel can
        show its ranges and its switch. The window hands it over: the page does
        not read the store, and a line that is not a lane takes None."""
        if key is None:
            self._close_panel()
            return
        self._map.set_selected(key)
        line = self.line_for(key)
        if line is None:
            # A key nothing drew. The panel says the key and nothing else,
            # rather than keeping the last line's name beside a new one.
            line = RouteLine(key=key, role="", name=key, caption="",
                             state="off")
        self.panel.show_line(line, record)
        self._fill_line_apps()
        self.panel.setVisible(True)
        self._place_panel()
        # The owner hands the panel every saved lane through this signal,
        # after the body is built: a taken range or colour then names its
        # owner, and the panel never reads the store itself.
        self.laneRecordsRequested.emit()

    def line_for(self, key: str) -> RouteLine | None:
        """The RouteLine the page's own map drew for *key*, or None. Kept here
        because only the page knows what state it last drew."""
        return next((item for item in self._lines if item.key == key), None)

    def set_state(self, state: MapState) -> None:
        """Draw *state*, and keep its lines for `select()`."""
        before = [line.key for line in self._lines]
        self._lines = list(state.lines)
        self._map.set_state(state)
        if before != [line.key for line in self._lines]:
            self._drag.lines_changed()
        shown = self.line_for(self.panel.key)
        if shown is not None:
            self.panel.show_state(shown)

    def set_sites(self, items) -> None:
        """The saved site routes for the ticket strip: the user's own typed
        sites are tickets of their own, after the ready-made groups."""
        self.tickets.set_items(items)

    def set_facts(self, facts, servers) -> None:
        """What the rules of a drop read. *servers* gives the saved servers as
        (uid, name) and is only called when the user wants another one: it
        reads files."""
        self._facts, self._servers = facts, servers
        self.tickets.set_apps_off(facts.apps_off)
        self._fill_line_apps()

    def _judge(self, ticket: str, keys) -> dict:
        if not self._facts:
            return {}
        item = item_of(ticket)
        if item["kind"] == "app":
            item["app"] = self.tickets.app(item["key"])
            if item["app"] is None:
                return {}
        return offers(self._facts, item, keys)

    def _fill_line_apps(self) -> None:
        apps = apps_on(self._facts, self.panel.key) if self._facts else []
        shown = [(app["key"], app["name"]) for app in apps]
        self.line_apps.setVisible(bool(shown))
        if shown == self._line_apps_shown:
            return  # a refresh must not take the focus from a button
        self._line_apps_shown = shown
        layout = self.line_apps.layout()
        while layout.count():
            old = layout.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        title = QLabel(tr("Apps on this line"))
        title.setObjectName("Muted")
        layout.addWidget(title)
        for key, name in shown:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            label = QLabel(name)
            label.setWordWrap(True)
            line.addWidget(label, 1)
            for text, action, slot in ((tr("Move"), "move", self._move_app),
                                       (tr("Remove"), "remove", self._remove_app)):
                button = QPushButton(text)
                button.setProperty("appAction", f"{action}:{key}")
                button.setAccessibleName(f"{text} {name}")
                button.clicked.connect(lambda _on=False, slot=slot, key=key,
                                       name=name: slot(key, name))
                line.addWidget(button)
            layout.addWidget(row)

    def _move_app(self, key: str, _name: str) -> None:
        """Pick it up as if its ticket was clicked; the panel gets out of the way."""
        self._close_panel()
        self._drag.pick(f"app:{key}")

    def _remove_app(self, key: str, name: str) -> None:
        self.siteRoutesChanged.emit(
            siteroutes.release(list(self._facts.site_items), app=key),
            tr("{name} follows the main server again.", name=name))

    def _choose_server(self, ticket: str) -> None:
        """The saved servers that may take the ticket, at the bar's place."""
        menu = QMenu(self)
        names = {f"sites:{uid}": name for uid, name in self._servers()}
        for key, offer in self._judge(ticket, names).items():
            if offer.allowed:
                menu.addAction(names[key]).triggered.connect(
                    lambda _on=False, key=key, offer=offer: self._site_dropped(
                        ticket, key, offer.new_site_routes, offer.receipt))
        if menu.isEmpty():
            menu.addAction(tr("You have no other server.")).setEnabled(False)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        button = self.pick_bar.targets[ANOTHER_KEY]
        menu.popup(button.mapToGlobal(button.rect().topLeft()))

    @property
    def map(self) -> QWidget:
        return self._map

    @property
    def drag(self) -> RouteDrag:
        return self._drag

    def set_rates(self, rates: dict[str, float | None]) -> None:
        """Hand one line's speed to the map. The page decides nothing: the
        window has already read the counters and worked out which line each
        outbound's number belongs to."""
        setter = getattr(self._map, "set_rates", None)
        if setter is not None:
            setter(rates)

    def show_reconnect_bar(self, on: bool) -> None:
        """Show the quiet bar. The page never decides on its own when the
        change is applied: only `reconnectRequested` reaches the window."""
        self.bar.setVisible(bool(on))

    def show_receipt(self, text: str, connected: bool = False,
                     undo: bool = True) -> None:
        """What a drop saved, and when it takes effect. "" hides the bar."""
        self._receipt_text, self._news = text, False
        self.btn_receipt_test.hide()
        when = tr("It takes effect after a reconnect.") if connected \
            else tr("It applies the next time you connect.")
        self.receipt_label.setText(f"{text} {when}")
        self.btn_undo.setVisible(undo)
        self.btn_receipt_reconnect.setVisible(connected)
        self.receipt.setVisible(bool(text))

    def show_news(self, text: str, test: bool = False) -> None:
        """One quiet line in the receipt's place: nothing to undo or apply."""
        self._news = True
        self.receipt_label.setText(text)
        self.btn_undo.hide()
        self.btn_receipt_reconnect.hide()
        self.btn_receipt_test.setVisible(test)
        self.receipt.show()

    def can_undo(self) -> bool:
        """A saved change still offers its Undo in the bar."""
        return not self.receipt.isHidden() and not self.btn_undo.isHidden()

    def clear_news(self) -> None:
        if self._news:
            self._news = False
            self.receipt.hide()

    def receipt_applied(self) -> None:
        """The running tunnel carries it now."""
        if not self.receipt.isHidden() and not self._news:
            self.receipt_label.setText(f"✓ {self._receipt_text} {tr('It is active now.')}")
            self.btn_receipt_reconnect.setVisible(False)

    def show_first_use_hint(self, on: bool) -> None:
        """The one-line hint of the first-use frame, over the strip: shown
        until the first pick or its close button, which the window decides."""
        self.tickets.set_hint(tr("Grab a ticket and drag it onto a line.")
                              if on else "")
        self._first_use = bool(on)

    def _first_picked(self, key: str) -> None:
        """The first pick dismisses the hint for good, once: the window
        remembers it in settings."""
        if self._first_use:
            self.show_first_use_hint(False)
            self.firstUseSeen.emit()

    def _site_dropped(self, _ticket: str, _line: str, items: list,
                      receipt: str) -> None:
        """The window owns the save; the page only passes the list on."""
        self.siteRoutesChanged.emit(items, receipt)

    # -- internals -----------------------------------------------------------

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 -- Qt convention
        if watched is self.frame and event.type() in (
                QEvent.Resize, QEvent.Show, QEvent.LayoutDirectionChange):
            self._place_panel()
        return super().eventFilter(watched, event)

    def _place_panel(self) -> None:
        """The panel on the trailing side, full height: beside the map when
        the frame is wide enough, over it when it is not."""
        inside = self.frame.contentsRect()  # without the frame's own border
        left, width = inside.left() + RIM, inside.width() - 2 * RIM
        rtl = self.frame.layoutDirection() == Qt.RightToLeft
        self.panel.setGeometry(left if rtl else left + width - PANEL_WIDTH,
                               inside.top() + RIM, PANEL_WIDTH,
                               max(0, inside.height() - 2 * RIM))
        beside = not self.panel.isHidden() and width >= PANEL_BESIDE_FROM
        room = RIM + (PANEL_WIDTH if beside else 0)
        # Contents margins do not mirror with the layout direction.
        self._frame_layout.setContentsMargins(room if rtl else RIM, RIM,
                                              RIM if rtl else room, RIM)
        self.panel.raise_()

    def _add_menu(self) -> QMenu:
        """The "+" button's own menu: the three ways a line gets added. Each
        one reports through `importRequested`, so the owner -- not the page --
        decides which dialog or import runs."""
        menu = QMenu(self.btn_add)
        file_action = menu.addAction(tr("WireGuard or OpenVPN file"),
                                     lambda: self.importRequested.emit("file"))
        link_action = menu.addAction(tr("Paste a link"),
                                     lambda: self.importRequested.emit("link"))
        qr_action = menu.addAction(tr("QR image"),
                                   lambda: self.importRequested.emit("qr"))
        for action, what, example in (
            (file_action,
             tr("Opens a WireGuard .conf or an OpenVPN .ovpn, reads it once and "
                "asks for the ranges that go through it."),
             tr("Your provider sent you a file? This is the one.")),
            (link_action,
             tr("Reads a share link -- vless://, wireguard:// and the rest -- "
                "and adds the servers it names."),
             tr("A friend sent you a link in a message? Paste it.")),
            (qr_action,
             tr("Reads a link out of a picture of a QR code."),
             tr("A screenshot of the QR code your provider showed you.")),
        ):
            set_help(action, what, example)
        menu.setToolTipsVisible(True)
        return menu

    def dragEnterEvent(self, event) -> None:  # noqa: N802 -- Qt convention
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802 -- Qt convention
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802 -- Qt convention
        """One file at a time, and only one the owner recognises: the first
        URL that is a file, as a path. Anything else is left alone."""
        urls = event.mimeData().urls()
        if not urls:
            return
        event.acceptProposedAction()
        for url in urls:
            if url.isLocalFile():
                self.droppedFile.emit(url.toLocalFile())
                return

    def _close_panel(self) -> None:
        self.panel.setVisible(False)
        self._place_panel()
        self._map.set_selected(None)

    def _panel_closed(self, key: str) -> None:
        """The panel's own close button: hide the panel, clear the map's
        selection, and put the focus back on the line the user closed."""
        self._close_panel()
        self._map.focus_line(key)
