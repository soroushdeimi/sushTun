"""The Routes page: the connection card, the map of every line that leaves
this computer, the two small ways in, and the 310 px detail panel beside the
map.

The map is its own widget, `ui/route_map.py`; `map_factory` lets a test put a
probe with the same signals in its place."""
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

from ...i18n import tr
from ..help import set_help
from ..route_map import RouteMap
from ..routes_model import MapState, RouteLine
from ..routes_panel import RoutePanel
from ..theme import LINE, MUTED, SUNKEN, SURFACE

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

    def __init__(self, map_factory=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._map = (map_factory or RouteMap)()
        # The lines of the last state drawn, so `select()` can show a line's
        # own name without the window handing them over again.
        self._lines: list[RouteLine] = []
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

        self.frame.installEventFilter(self)
        outer.addWidget(self.frame, 1)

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
        self._lines = list(state.lines)
        self._map.set_state(state)
        shown = self.line_for(self.panel.key)
        if shown is not None:
            self.panel.show_state(shown)

    @property
    def map(self) -> QWidget:
        return self._map

    def show_reconnect_bar(self, on: bool) -> None:
        """Show the quiet bar. The page never decides on its own when the
        change is applied: only `reconnectRequested` reaches the window."""
        self.bar.setVisible(bool(on))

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
