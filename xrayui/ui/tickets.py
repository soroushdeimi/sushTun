"""The row of tickets above the Routes map: sites or apps.

Sites: one ticket per ready-made group, then the user's own typed sites, then
"+ Site address". Apps: the installed programs, listed once in a pool thread
when the tab is first opened, with a search and a refresh. A ticket is a real QToolButton -- flat, sunken, 38 px high,
with the group's mark, its name, a perforated stub and a six-dot grip -- so
Tab reaches it, arrow keys move over it, Enter picks it and a screen reader
reads it. The strip pages horizontally when the tickets do not fit.

Nothing is saved here: the tickets report what was picked (`picked`) and what
the address field says (`addressChanged`), and the owner decides. The strip
draws its own tickets; the drag that follows is `ui/route_drag.py`'s."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import (
    QFileInfo,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileIconProvider,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core import apps as apps_mod
from ..core import sitepresets, siteroutes
from ..i18n import ltr, tr
from . import icons
from .theme import ACCENT, LINE, MUTED, SUNKEN, TEXT

# The design's own numbers (drag.css `.ticket`, `.rack`).
TICKET_HEIGHT = 38          # px: `.ticket{height:38px}`
TICKET_GAP = 10             # px: `.rack{gap:10px}`
TICKET_PADDING = 12         # px: `.ticket{padding:0 12px}`
TEAR_GAP = 23               # px: `.ticket:before{inset-inline-end:23px}`
TEAR_W = 8                  # px: the perforated half circles' width
TEAR_H = 4                  # px: the same, their depth
TICKET_RADIUS = 5           # px: `.ticket`'s corners, the tear's too
GRIP_GAP = 5                # px: `.ticket .grip{padding-inline-start:5px}`
STRIP_VPAD = 10             # px: `.rack{padding:10px 12px}`
STRIP_HPAD = 12             # px: the same, horizontally
MARK_SIZE = 20              # px: the design's own `icon(mark,20)`
# The six-dot grip's own dot size and spacing.
GRIP_DOT = 2.0              # px
GRIP_STEP = 5               # px
NOTE_PX = 11                # px: the sentence under a greyed app's name
SEARCH_WIDTH = 150          # px
ADDRESS_WIDTH = 260  # enough to read the site being typed


def _name_font(base: QFont) -> QFont:
    font = QFont(base)
    font.setPixelSize(13)
    font.setWeight(QFont.Medium)
    return font


def _note_font(base: QFont) -> QFont:
    font = QFont(base)
    font.setPixelSize(NOTE_PX)
    return font


@lru_cache(maxsize=512)
def _app_icon(path: str) -> QPixmap:
    """An app's own icon, decoded once; null when the file gives none."""
    if not path:
        return QPixmap()
    if path.lower().endswith((".exe", ".dll")):
        info = QFileInfo(path)
        icon = QFileIconProvider().icon(info) if info.exists() else QIcon()
    else:
        icon = QIcon(path)
    return icon.pixmap(QSize(MARK_SIZE, MARK_SIZE))


class _Ticket(QToolButton):
    """One ticket: an icon, a name and a grip on a perforated stub. The whole
    ticket is the button; a press that moves drags it, and is no click."""

    pressed_at = Signal(QPoint)
    dragged_to = Signal(QPoint)
    released_at = Signal(QPoint)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.setCheckable(True)
        self.setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(TICKET_HEIGHT)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self._icon_name = ""
        self.icon_path: str | None = None  # None: a site, else an app
        self.note = ""                     # why an app cannot be dragged
        self._start: QPoint | None = None
        self._dragging = False

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton and not self.note:
            self._start = event.globalPosition().toPoint()
            self._dragging = False
            self.pressed_at.emit(self._start)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt convention
        if self._start is None:
            super().mouseMoveEvent(event)
            return
        at = event.globalPosition().toPoint()
        if (at - self._start).manhattanLength() >= QApplication.startDragDistance():
            self._dragging = True
            self.setDown(False)
        if self._dragging:
            self.dragged_to.emit(at)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt convention
        if event.button() == Qt.LeftButton and self._start is not None:
            self._start = None
            self.released_at.emit(event.globalPosition().toPoint())
            if self._dragging:
                self._dragging = False
                self.setDown(False)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def set_mark(self, icon_name: str) -> None:
        """The ticket's own mark, drawn in its own colour (the design's marks
        keep their colour; the grip does not)."""
        self._icon_name = icon_name
        self.setIcon(icons.icon(icon_name, None, MARK_SIZE))
        self.setIconSize(QSize(MARK_SIZE, MARK_SIZE))

    def sizeHint(self) -> QSize:
        name = QFontMetrics(_name_font(self.font())).horizontalAdvance(self.text())
        mark = MARK_SIZE + 8 if self._icon_name or self.icon_path is not None else 0
        # Room for the name up to 180 px, then it is cut with an ellipsis.
        width = min(name, 180)
        if self.note:
            note = QFontMetrics(_note_font(self.font())).horizontalAdvance(self.note)
            width = max(width, note)
        return QSize(TICKET_PADDING + mark + width + 16
                     + TEAR_GAP + TEAR_W // 2, TICKET_HEIGHT)

    def paintEvent(self, _event) -> None:  # noqa: N802 -- Qt convention
        """Flat 38 px: a SUNKEN rectangle with a 1 px LINE edge, the mark and
        the name, then the tear line -- two opposing half circles cut out of
        the edge, a dashed divider and the six-dot grip beyond it. The picked
        ticket and the hovered one keep the design's border."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rtl = self.layoutDirection() == Qt.RightToLeft
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        edge = QColor(ACCENT if self.isChecked() or self.underMouse() else LINE)
        painter.setPen(QPen(edge, 1.0))
        painter.setBrush(QBrush(QColor(SUNKEN)))
        painter.drawRoundedRect(box, TICKET_RADIUS, TICKET_RADIUS)
        # The tear line: TEAR_GAP px in from the trailing edge. The two
        # half circles are cut out of the edge with the background colour,
        # and the divider is dashed between them.
        tear_x = box.right() - TEAR_GAP - TEAR_W / 2 if not rtl \
            else box.left() + TEAR_GAP + TEAR_W / 2
        mid_y = box.center().y()
        if not self.note:  # no stub: it cannot be torn off
            painter.setPen(QPen(edge, 1.0))
            for centre_y, start in ((box.top(), 180.0), (box.bottom(), 0.0)):
                painter.drawArc(QRectF(tear_x - TEAR_W / 2, centre_y - TEAR_H,
                                       TEAR_W, 2 * TEAR_H),
                                start * 16, 180 * 16)
                # Cut the notch out of the edge itself.
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor(SUNKEN)))
                painter.drawEllipse(QPointF(tear_x, centre_y),
                                    TEAR_W / 2 - 0.5, TEAR_H)
                painter.setPen(QPen(edge, 1.0))
                painter.setBrush(Qt.NoBrush)
            pen = QPen(edge, 1.0)
            pen.setStyle(Qt.DashLine)
            pen.setDashPattern([1.0, 2.0])
            painter.setPen(pen)
            painter.drawLine(QPointF(tear_x, box.top() + TEAR_H + 1),
                             QPointF(tear_x, box.bottom() - TEAR_H - 1))
            # The grip: six dots, past the divider on the trailing side.
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor(MUTED)))
            grip_x = tear_x + (TEAR_W / 2 + GRIP_GAP + 3) if not rtl \
                else tear_x - (TEAR_W / 2 + GRIP_GAP + 3)
            for row in (-1, 0, 1):
                for column in (-1, 1):
                    painter.drawEllipse(
                        QPointF(grip_x + column * GRIP_STEP,
                                mid_y + row * GRIP_STEP), GRIP_DOT, GRIP_DOT)
        # The mark and the name, on the leading side.
        font = _name_font(self.font())
        painter.setFont(font)
        metrics = QFontMetrics(font)
        left = box.left() + TICKET_PADDING if not rtl \
            else box.right() - TICKET_PADDING
        x = left
        if self._icon_name or self.icon_path is not None:
            at = QRectF(x - MARK_SIZE if rtl else x, mid_y - MARK_SIZE / 2,
                        MARK_SIZE, MARK_SIZE).toRect()
            pixmap = (_app_icon(self.icon_path) if self.icon_path is not None
                      else icons.icon(self._icon_name, None, MARK_SIZE).pixmap(
                          QSize(MARK_SIZE, MARK_SIZE)))
            if self.note:
                painter.setOpacity(0.45)
            if not pixmap.isNull():
                painter.drawPixmap(at, pixmap)
            elif self.icon_path is not None:
                _draw_generic(painter, at)
            painter.setOpacity(1.0)
            x += MARK_SIZE + 8 if not rtl else -(MARK_SIZE + 8)
        name = metrics.elidedText(self.text(), Qt.ElideRight,
                                  int(abs(tear_x - x)) - 8)
        painter.setPen(QColor(MUTED if self.note else TEXT))
        align = Qt.AlignLeft | Qt.AlignVCenter if not rtl \
            else Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter
        room = QRectF(min(x, tear_x), box.top(),
                      abs(tear_x - x), box.height())
        if self.note:
            half = room.height() / 2
            painter.drawText(room.adjusted(0, 2, 0, -half), align, name)
            painter.setFont(_note_font(self.font()))
            painter.drawText(room.adjusted(0, half - 1, 0, -2), align,
                             QFontMetrics(painter.font()).elidedText(
                                 self.note, Qt.ElideRight, int(room.width()) - 8))
        else:
            painter.drawText(room, align, name)
        painter.end()


def _draw_generic(painter: QPainter, at) -> None:
    """A plain window, for an app with no icon of its own."""
    painter.save()
    painter.setPen(QPen(QColor(MUTED), 1.4))
    painter.setBrush(Qt.NoBrush)
    box = QRectF(at).adjusted(1.5, 2.5, -1.5, -2.5)
    painter.drawRoundedRect(box, 3, 3)
    painter.drawLine(QPointF(box.left(), box.top() + 4),
                     QPointF(box.right(), box.top() + 4))
    painter.restore()


class _TicketButton(QToolButton):
    """A plain flat button of the strip: "+ Site address", a paging arrow.
    28 px tall at least, teal when it is an action."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.setFixedHeight(TICKET_HEIGHT)
        self.setFocusPolicy(Qt.TabFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            f"QToolButton{{background:transparent;border:none;"
            f"color:{ACCENT};font-weight:600;padding:0 6px;}}"
            f"QToolButton:hover{{color:{TEXT};}}")


class TicketStrip(QWidget):
    """The row of tickets above the map.

    *items* is the saved site route list; the user's own typed sites and the
    saved apps come from there. `picked(ticket)` is the ticket's key
    ("preset:<key>", "site:<domain>" or "app:<key>"), emitted by a
    click, Enter or Space. `addressChanged(host)` carries the host the address
    field will add -- "" while the field is empty or invalid.
    """

    picked = Signal(str)
    addressChanged = Signal(str)
    addressEntered = Signal(str)     # Enter in the field: the host to place
    # A press on a ticket, its moves and its release, in screen coordinates.
    pressed = Signal(str, QPoint)
    dragged = Signal(QPoint)
    released = Signal(QPoint)
    modeChanged = Signal(str)        # "site" or "app"
    _found_apps = Signal(object)     # the list, from the pool thread

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TicketStrip")
        self._tickets: list[_Ticket] = []
        self._keys: list[tuple[str, str, str]] = []
        self._picked_key = ""
        self._address_open = False
        self._mode = "site"
        self._items: list = []
        self._found: list | None = None   # None until the first scan lands
        self._scanning = False
        self._apps_off = False
        self._site_hint = tr("Drag to a line or click a site, then a line.")
        self._found_apps.connect(self._show_found)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(STRIP_HPAD, STRIP_VPAD, STRIP_HPAD,
                                STRIP_VPAD)
        outer.setSpacing(6)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(TICKET_GAP)
        self._row = row

        # -- the tickets, in a horizontal scroll area: the strip is one row,
        # pinned above the map, and pages horizontally when it overflows.
        self._scroll = QScrollArea()
        self._scroll.setObjectName("TicketScroll")
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setWidgetResizable(True)
        self._scroll.setSizePolicy(QSizePolicy.Expanding,
                                   QSizePolicy.Fixed)
        self._scroll.setStyleSheet(
            "QScrollArea#TicketScroll{background:transparent;}")
        self._page = QWidget()
        self._page.setStyleSheet("background:transparent;")
        self._page.setLayout(row)
        self._scroll.setWidget(self._page)
        self._scroll.viewport().setMouseTracking(True)
        self._scroll.setFixedHeight(TICKET_HEIGHT)
        # A click on a ticket must not hand the focus to the area around it.
        self._scroll.setFocusPolicy(Qt.NoFocus)

        # -- the paging arrows: one at each end, shown only while the tickets
        # overflow. They page the strip by one ticket.
        self.btn_prev = _TicketButton(self)
        self.btn_prev.setText("‹")
        self.btn_prev.setAccessibleName(tr("Previous tickets"))
        self.btn_prev.clicked.connect(lambda: self._page_by(1))
        self.btn_next = _TicketButton(self)
        self.btn_next.setText("›")
        self.btn_next.setAccessibleName(tr("Next tickets"))
        self.btn_next.clicked.connect(lambda: self._page_by(-1))

        # -- the "+ Site address" button and the address field: the button
        # turns the strip into a field, the field shows the host that will be
        # added, and Enter starts the selection.
        self.btn_add = _TicketButton(self)
        self.btn_add.setText("+ " + tr("Add site"))
        self.btn_add.setIcon(icons.icon("plus", ACCENT, 16))
        self.btn_add.setAccessibleName(tr("Add site"))
        self.btn_add.clicked.connect(self._open_address)
        self.btn_add.setFixedHeight(TICKET_HEIGHT)

        self.address = QLineEdit(self)
        self.address.setObjectName("SiteAddress")
        self.address.setClearButtonEnabled(False)
        self.address.setPlaceholderText(tr("example.com or a full link"))
        self.address.setAccessibleName(tr("A site address"))
        self.address.setLayoutDirection(Qt.LeftToRight)
        self.address.setFixedHeight(TICKET_HEIGHT)
        self.address.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        # The tickets beside it take the row, leaving room for four letters.
        self.address.setMinimumWidth(ADDRESS_WIDTH)
        self.address.setVisible(False)
        self.address.returnPressed.connect(self._commit_address)
        self.address.textChanged.connect(self._on_address_text)
        # -- the switch, and what only the apps tab has.
        self.switch = QWidget(self)
        switch_row = QHBoxLayout(self.switch)
        switch_row.setContentsMargins(0, 0, 0, 0)
        switch_row.setSpacing(0)
        self.btn_sites = _TicketButton(self.switch)
        self.btn_apps = _TicketButton(self.switch)
        for button, text, mode in ((self.btn_sites, tr("Sites"), "site"),
                                   (self.btn_apps, tr("Apps"), "app")):
            button.setText(text)
            button.setCheckable(True)
            button.setChecked(mode == "site")
            button.setStyleSheet(
                f"QToolButton{{background:transparent;border:none;color:{MUTED};"
                "border-bottom:2px solid transparent;padding:0 8px;}"
                f"QToolButton:checked{{color:{TEXT};border-bottom-color:{ACCENT};"
                "font-weight:600;}")
            button.clicked.connect(lambda _on=False, mode=mode: self.set_mode(mode))
            switch_row.addWidget(button)

        self.search = QLineEdit(self)
        self.search.setObjectName("AppSearch")
        self.search.setPlaceholderText(tr("Search your apps"))
        self.search.setAccessibleName(tr("Search your apps"))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedSize(SEARCH_WIDTH, TICKET_HEIGHT)
        self.search.textChanged.connect(self._filter)
        self.btn_refresh = _TicketButton(self)
        self.btn_refresh.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.btn_refresh.setIcon(icons.icon("refresh", ACCENT, 16))
        self.btn_refresh.setAccessibleName(tr("Look for apps again"))
        self.btn_refresh.setToolTip(tr("Look for apps again"))
        self.btn_refresh.clicked.connect(self._scan)
        self.search.hide()
        self.btn_refresh.hide()

        row.addStretch(1)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(TICKET_GAP)
        for widget in (self.switch, self.btn_prev, self._scroll, self.btn_next,
                       self.btn_add, self.address, self.search, self.btn_refresh):
            bar.addWidget(widget)
        outer.addLayout(bar)

        # -- the one-line hint at the other end of the strip.
        self.hint = QLabel(self._site_hint)
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(False)
        outer.addWidget(self.hint)

        self.set_items([])

    # -- the contract -------------------------------------------------------

    def set_items(self, items) -> None:
        """The saved list. The page refreshes every few seconds: tickets are
        only made again when they really are others, so that a press or the
        focus on one of them survives."""
        self._items = list(items or [])
        self._rebuild()

    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        """Show sites or apps. The first look at the apps starts the scan."""
        self.btn_sites.setChecked(mode == "site")
        self.btn_apps.setChecked(mode == "app")
        if mode == self._mode:
            return
        self._mode = mode
        apps = mode == "app"
        self._address_open = False
        self.address.hide()
        self.btn_add.setVisible(not apps)
        self.search.setVisible(apps)
        self.btn_refresh.setVisible(apps)
        self._rebuild()
        if apps and self._found is None:
            self._scan()
        self._show_hint()
        self.modeChanged.emit(mode)

    def set_apps_off(self, off: bool) -> None:
        """The running connection leaves the app rules out."""
        self._apps_off = off
        self._show_hint()

    def app(self, key: str) -> dict | None:
        """What gets saved for one app, None when it cannot be recognised."""
        for found in self._found or ():
            if found.key == key and not found.note:
                return {"key": key, "name": found.name, "matchers": list(found.matchers)}
        return self._saved_apps().get(key)

    def _saved_apps(self) -> dict[str, dict]:
        return {app["key"]: app for item in self._items
                for app in siteroutes.apps_of(item)}

    def _specs(self) -> list[tuple[str, str, str, str, str]]:
        """(kind, key, label, icon, note) per ticket, in order. O(items + apps)."""
        if self._mode == "app":
            specs = [("app", a.key, a.name, a.icon, a.note) for a in self._found or ()]
            listed = {spec[1] for spec in specs}
            # An uninstalled app keeps the name it was saved with.
            specs += [("app", key, app["name"], "", "")
                      for key, app in self._saved_apps().items() if key not in listed]
            return specs
        specs = [("preset", p.key, p.name, "", "") for p in sitepresets.PRESETS]
        hosts: dict[str, None] = {}
        for item in self._items:
            for entry in (item.get("domains") or []) if isinstance(item, dict) else []:
                host = _host_of(entry)
                if host:
                    hosts[host] = None
        return specs + [("site", host, host, "", "") for host in hosts]

    def _rebuild(self) -> None:
        keys = self._specs()
        if keys == self._keys:
            return
        self._keys = keys
        for ticket in self._tickets:
            self._row.removeWidget(ticket)
            ticket.hide()
            ticket.setParent(None)
            ticket.deleteLater()
        self._tickets = []
        for index, spec in enumerate(keys):
            ticket = self._make(*spec)
            self._row.insertWidget(index, ticket)
            self._tickets.append(ticket)
        self._filter()

    def _make(self, kind: str, name_key: str, label: str, icon: str,
              note: str) -> _Ticket:
        ticket = _Ticket(self._page)
        key = f"{kind}:{name_key}"
        ticket.setProperty("ticketKey", key)
        if kind == "app":
            ticket.setText(label)
            ticket.icon_path = icon
            ticket.note = tr(note) if note else ""
            ticket.setAccessibleName(f"{label}. {ticket.note}" if note
                                     else tr("{app} ticket", app=ltr(label)))
        else:
            ticket.setText(tr(label) if kind == "preset" else ltr(tr(label)))
            ticket.set_mark(_MARKS.get(name_key, "routing")
                            if kind == "preset" else "routing")
            ticket.setAccessibleName(self._accessible(kind, label))
        if note:
            # Never picked: a click only says why.
            ticket.setCheckable(False)
            ticket.setCursor(Qt.ArrowCursor)
            ticket.setToolTip(ticket.note)
            ticket.clicked.connect(lambda _on=False, t=ticket: self.hint.setText(t.note))
            return ticket
        ticket.setCheckable(True)
        ticket.setChecked(key == self._picked_key)
        ticket.clicked.connect(lambda _on=False, key=key: self.picked.emit(key))
        ticket.pressed_at.connect(lambda at, key=key: self.pressed.emit(key, at))
        ticket.dragged_to.connect(self.dragged)
        ticket.released_at.connect(self.released)
        return ticket

    def _filter(self, _text: str = "") -> None:
        wanted = self.search.text().strip().casefold() if self._mode == "app" else ""
        for ticket in self._tickets:
            ticket.setVisible(wanted in ticket.text().casefold())
        self._scroll.horizontalScrollBar().setValue(0)
        self._show_hint()
        self._sync_arrows()

    # -- the apps scan ------------------------------------------------------

    def _scan(self) -> None:
        if self._scanning:
            return
        self._scanning = True
        self.btn_refresh.setEnabled(False)
        self._show_hint()
        emit = self._found_apps.emit

        def work() -> None:
            found = apps_mod.list_apps()  # never raises
            try:
                emit(found)
            except RuntimeError:
                pass  # the window closed meanwhile

        QThreadPool.globalInstance().start(work)

    def _show_found(self, found) -> None:
        self._found, self._scanning = list(found), False
        self.btn_refresh.setEnabled(True)
        self._rebuild()
        self._show_hint()

    def _show_hint(self) -> None:
        if self._mode != "app":
            self.hint.setText(self._site_hint)
            self.hint.setVisible(bool(self._site_hint))
            return
        wanted = self.search.text().strip().casefold()
        if self._scanning:
            text = tr("Looking for your apps…")
        elif wanted and not any(wanted in t.text().casefold() for t in self._tickets):
            text = tr("No app by that name.")
        elif self._apps_off:
            text = tr("Apps cannot be told apart on this connection, so they follow "
                      "your other rules.")
        elif not self._tickets:
            text = tr("No apps found. Press refresh to look again.")
        else:
            text = tr("Drag to a line or click an app, then a line.")
        self.hint.setText(text)
        self.hint.setVisible(True)

    def set_picked(self, key: str | None) -> None:
        """Show *key* as the picked ticket, None for none. Nothing is emitted: this is the drawing of a state the
        owner already holds."""
        self._picked_key = key or ""
        for ticket in self._tickets:
            ticket.setChecked(ticket.property("ticketKey") == self._picked_key)

    def pick(self) -> str:
        """The ticket the user picked, "" when none is."""
        return self._picked_key

    def add_site_open(self) -> bool:
        return self._address_open

    # -- internals ----------------------------------------------------------

    def _accessible(self, kind: str, label: str) -> str:
        if kind == "preset":
            return tr("{group} ticket", group=tr(label))
        return tr("{site} ticket", site=ltr(tr(label)))

    def _ticket(self, key: str) -> _Ticket | None:
        return next((t for t in self._tickets if t.property("ticketKey") == key), None)

    def focus_ticket(self, key: str) -> None:
        ticket = self._ticket(key)
        if ticket is not None and ticket.isVisible():
            ticket.setFocus(Qt.OtherFocusReason)

    def ticket_x(self, key: str, other: QWidget) -> float:
        """The middle of a ticket in *other*'s coordinates. Without a shown
        ticket it starts at the switch or the address button."""
        ticket = self._ticket(key)
        if ticket is None or ticket.isHidden():
            ticket = self.switch if self._mode == "app" else self.btn_add
        middle = ticket.mapToGlobal(ticket.rect().center())
        return float(min(max(other.mapFromGlobal(middle).x(), 0), other.width()))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().resizeEvent(event)
        self._sync_arrows()

    def set_hint(self, text: str) -> None:
        """The sites tab's one-line hint. "" hides it."""
        self._site_hint = self._hint_text = text
        self._show_hint()

    @property
    def hint_text(self) -> str:
        return getattr(self, "_hint_text", self.hint.text())

    def _open_address(self) -> None:
        """The strip turns into a field: the button hides, the field takes the
        row, and the hint tells what to do."""
        self._address_open = True
        self.btn_add.setVisible(False)
        self.address.setVisible(True)
        self.address.setFocus()
        self.address.selectAll()
        self.hint.setText(tr("Type a site address, then press Enter."))

    def _commit_address(self) -> None:
        """Enter in the field: the host it shows starts the selection."""
        host = _host_of(self.address.text())
        if not host:
            self.hint.setText(tr("That is not a site address."))
            self.address.setFocus()
            return
        self.address.setVisible(False)
        self._address_open = False
        self.btn_add.setVisible(True)
        self.address.clear()
        self.hint.setText(tr("Drag to a line or click a site, then a line."))
        self.addressEntered.emit(host)

    def _on_address_text(self, _text: str) -> None:
        """A pasted link shows the host that will be added, as the design's
        add-site frame does: "only example.org gets added"."""
        host = _host_of(self.address.text())
        if not host:
            self.addressChanged.emit("")
            return
        self.addressChanged.emit(host)

    def _page_by(self, direction: int) -> None:
        bar = self._scroll.horizontalScrollBar()
        step = max(1, (self._tickets[0].width() + TICKET_GAP)
                   if self._tickets else 120)
        if self._mode == "app":  # hundreds of apps: a screenful at a time
            step = max(step, int(self._scroll.viewport().width() * 0.8))
        bar.setValue(bar.value() - direction * step)

    def _sync_arrows(self) -> None:
        """The arrows show only while the tickets do not fit: the whole row
        (switch, tickets, what follows them) against the strip's own width."""
        total = sum(ticket.sizeHint().width() + TICKET_GAP
                    for ticket in self._tickets if not ticket.isHidden())
        total += self.switch.sizeHint().width() + TICKET_GAP
        total += (SEARCH_WIDTH + self.btn_refresh.sizeHint().width()
                  if self._mode == "app" else self.btn_add.sizeHint().width())
        overflow = total > max(self.width(), 1) - 2 * STRIP_HPAD
        self.btn_prev.setVisible(overflow)
        self.btn_next.setVisible(overflow)


def _host_of(entry) -> str:
    """The host a pasted entry means: a link keeps its host, an address keeps
    its name. The same normalisation core/siteroutes.py does, so what the
    field promises is what gets saved."""
    from ..core import siteroutes
    normed = siteroutes.normalise_domains([entry])
    if not normed:
        return ""
    text = normed[0]
    for prefix in ("domain:", "full:", "geosite:", "regexp:", "keyword:",
                   "ext:"):
        if text.startswith(prefix):
            return text[len(prefix):]
    return text


# The mark each ready-made group shows, by its own key.
_MARKS = {"ai": "shield-check", "youtube": "youtube",
          "instagram": "instagram", "telegram": "telegram",
          "github": "github"}
