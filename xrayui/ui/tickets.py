"""The row of site tickets above the Routes map.

One ticket per ready-made group, then the user's own typed sites, then
"+ Site address". A ticket is a real QToolButton -- flat, sunken, 38 px high,
with the group's mark, its name, a perforated stub and a six-dot grip -- so
Tab reaches it, arrow keys move over it, Enter picks it and a screen reader
reads it. The strip pages horizontally when the tickets do not fit.

Nothing is saved here: the tickets report what was picked (`picked`) and what
the address field says (`addressChanged`), and the owner decides. The strip
draws its own tickets; the drag that follows is `ui/route_drag.py`'s."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core import sitepresets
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


def _name_font(base: QFont) -> QFont:
    font = QFont(base)
    font.setPixelSize(13)
    font.setWeight(QFont.Medium)
    return font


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
        self._start: QPoint | None = None
        self._dragging = False

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton:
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
        mark = MARK_SIZE + 8 if self._icon_name else 0
        # Room for the name up to 180 px, then it is cut with an ellipsis.
        return QSize(TICKET_PADDING + mark + min(name, 180) + 16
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
        mid_y = box.center().y()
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
        if self._icon_name:
            pixmap = icons.icon(self._icon_name, None, MARK_SIZE).pixmap(
                QSize(MARK_SIZE, MARK_SIZE))
            if not pixmap.isNull():
                painter.drawPixmap(int(x - MARK_SIZE if rtl else x),
                                   int(mid_y - MARK_SIZE / 2), pixmap)
            x += MARK_SIZE + 8 if not rtl else -(MARK_SIZE + 8)
        name = metrics.elidedText(self.text(), Qt.ElideRight,
                                  int(abs(tear_x - x)) - 8)
        painter.setPen(QColor(TEXT))
        align = Qt.AlignLeft | Qt.AlignVCenter if not rtl \
            else Qt.AlignRight | Qt.AlignVCenter
        room = QRectF(min(x, tear_x), box.top(),
                      abs(tear_x - x), box.height())
        painter.drawText(room, align, name)
        painter.end()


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

    *items* is the saved site route list; the user's own typed sites come from
    there, in the stored order, after the ready-made groups. `picked(ticket)`
    is the ticket's key ("preset:<key>" or "site:<domain>"), emitted by a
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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TicketStrip")
        self._tickets: list[_Ticket] = []
        self._keys: list[tuple[str, str, str]] = []
        self._picked_key = ""
        self._address_open = False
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
        self.address.setVisible(False)
        self.address.returnPressed.connect(self._commit_address)
        self.address.textChanged.connect(self._on_address_text)
        row.addStretch(1)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(TICKET_GAP)
        for widget in (self.btn_prev, self._scroll, self.btn_next,
                       self.btn_add, self.address):
            bar.addWidget(widget)
        outer.addLayout(bar)

        # -- the one-line hint at the other end of the strip.
        self.hint = QLabel(tr("Drag to a line or click a site, then a line."))
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(False)
        outer.addWidget(self.hint)

        self.set_items([])

    # -- the contract -------------------------------------------------------

    def set_items(self, items) -> None:
        """The ready-made groups first, then the user's own typed sites, in
        the stored order. The page refreshes every few seconds: the tickets
        are only made again when they really are others, so that a press or
        the focus on one of them survives."""
        keys = [("preset", preset.key, preset.name) for preset in sitepresets.PRESETS]
        for item in items or []:
            for entry in (item.get("domains") or []) if isinstance(item, dict) else []:
                host = _host_of(entry)
                if host and ("site", host, host) not in keys:
                    keys.append(("site", host, host))
        if keys == self._keys:
            return
        self._keys = keys
        for ticket in self._tickets:
            self._row.removeWidget(ticket)
            ticket.setParent(None)
            ticket.deleteLater()
        self._tickets = []
        for index, (kind, name_key, label) in enumerate(keys):
            ticket = _Ticket(self._page)
            key = f"{kind}:{name_key}"
            ticket.setProperty("ticketKey", key)
            ticket.setText(tr(label) if kind == "preset" else ltr(tr(label)))
            ticket.set_mark(_MARKS.get(name_key, "routing")
                            if kind == "preset" else "routing")
            ticket.setAccessibleName(self._accessible(kind, label))
            ticket.setCheckable(True)
            ticket.setChecked(key == self._picked_key)
            ticket.clicked.connect(lambda _on=False, key=key: self.picked.emit(key))
            ticket.pressed_at.connect(lambda at, key=key: self.pressed.emit(key, at))
            ticket.dragged_to.connect(self.dragged)
            ticket.released_at.connect(self.released)
            self._row.insertWidget(index, ticket)
            self._tickets.append(ticket)
        self._sync_arrows()

    def set_picked(self, key: str | None) -> None:
        """Show *key* as the picked ticket ("preset:<key>" or "site:<host>"),
        None for none. Nothing is emitted: this is the drawing of a state the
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
        """The middle of a ticket in *other*'s coordinates. A site that has no
        ticket yet starts at the address button."""
        ticket = self._ticket(key) or self.btn_add
        middle = ticket.mapToGlobal(ticket.rect().center())
        return float(min(max(other.mapFromGlobal(middle).x(), 0), other.width()))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().resizeEvent(event)
        self._sync_arrows()

    def set_hint(self, text: str) -> None:
        """The strip's own one-line hint. "" hides it; the default sentence
        comes back with `set_hint("")`'s caller, never from here."""
        self.hint.setText(text)
        self.hint.setVisible(bool(text))
        self._hint_text = text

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
        bar.setValue(bar.value() - direction * step)

    def _sync_arrows(self) -> None:
        """The arrows show only while the tickets do not fit: the whole row
        (tickets, arrows, the add button) against the strip's own width."""
        total = sum(ticket.sizeHint().width() + TICKET_GAP
                    for ticket in self._tickets)
        total += self.btn_add.sizeHint().width()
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
