"""The Routes page's detail panel: what one line is, and what you can do with
it. 310 px on the trailing side of the map, inside the map's frame.

A lane gets its name, its kind, its state in words, an on/off switch, its
ranges as a list -- one field to add a range, a button to remove each -- a
colour, and a Delete. The fixed lines get a word on what goes through them
and one button to the page that owns them.

Nothing is saved here. The panel reports -- `enabledChanged`, `rangeAdded`,
`rangeRemoved`, `colorChanged`, `deleteRequested`, `openPageRequested`,
`closed` -- and its owner writes to `core/lanes/store.py` and refreshes the
map. Its owner also hands over `set_lane_records()`: every saved lane, so a
range or a colour another lane holds can be named by the planner and by its
owner."""
from __future__ import annotations

import ipaddress

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.lanes import plan as plan_mod
from ..i18n import ltr, tr
from .help import set_help
from .mac import IconButton, Switch
from .routes_model import RouteLine
from .routes_state import wants_of
from .theme import ACCENT, LINE, MUTED, SUNKEN, SURFACE, TEXT

# The page a line's own button opens, by role: main is set on a server, so the
# Servers page, and so are the proxy and site lines (they are set by
# right-clicking a server there); direct and blocked are rule sets, so the
# Routing page. A line of no role here -- an external VPN -- gets no button.
_PAGE_OF_ROLE = {"main": "servers", "direct": "routing", "block": "routing",
                 "proxy": "servers"}

# The button's own label, a record's kind in words ("wireguard" is WireGuard,
# "openvpn" is OpenVPN), and the one sentence for a line no page owns.
_PAGE_NAMES = {"servers": "Servers", "routing": "Routing"}
_KIND_WORDS = {"wireguard": "WireGuard", "openvpn": "OpenVPN"}
_ANOTHER_PROGRAM = "Another program made this route."

# The state in words. A state this app does not know reads as "Off", never as
# a guess.
_STATE_WORDS = {
    "up": "Connected",
    "off": "Off",
    "connecting": "Connecting…",
    "retrying": "Connecting…",
    "failed": "Dropped",
    "blocked": "Blocked",
}

# The panel's four colour swatches, in the order they are offered, each with
# the design's own hex and the design's own name. The record
# stores the name, never the hex.
_SWATCHES = (("purple", "#bf5af2", "Purple"),
             ("pink", "#ff375f", "Pink"),
             ("indigo", "#5e5ce6", "Indigo"),
             ("warn", "#ffb340", "Orange"))
# The design's own colour names, read straight off the module by the AST
# scan of tr() literals (tests/test_i18n_coverage.py): the panel builds its
# swatch labels from the table above, so the scan never sees those keys.
_SWATCH_WORDS = _SWATCHES
_SWATCH = 18


def _is_cidr(text: str) -> bool:
    """A network, host bits and all: what `record.wants` holds."""
    import ipaddress
    try:
        ipaddress.ip_network(text.strip(), strict=False)
    except ValueError:
        return False
    return True


def _with_wants(record, wants: list[str]):
    """A copy of a saved lane with *wants* in place of its own: the typed
    text is judged as one more range of this lane, and nothing on the record
    is touched until the user's range is accepted."""
    import copy as _copy
    twin = _copy.copy(record)
    twin.wants = list(wants)
    return twin


class _SwatchButton(QToolButton):
    """One colour: a dot and its name. The chosen one has a ring around the
    dot; a colour another lane holds is hollow with a slash."""

    def __init__(self, hex_: str) -> None:
        super().__init__()
        self._hex = hex_
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(100, 30)

    def minimumSizeHint(self) -> QSize:
        return QSize(60, 30)

    def paintEvent(self, _event) -> None:  # noqa: N802 -- Qt convention
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self.hasFocus() or (self.underMouse() and self.isEnabled()):
            painter.setPen(QPen(QColor(ACCENT), 1.5) if self.hasFocus() else Qt.NoPen)
            painter.setBrush(QColor(152, 152, 157, 30))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)
        rtl = self.layoutDirection() == Qt.RightToLeft
        room = _SWATCH / 2 + 7
        centre = QPointF(self.width() - room if rtl else room, self.height() / 2)
        radius = _SWATCH / 2 - 2
        painter.setPen(QPen(QColor(self._hex), 2))
        painter.setBrush(QColor(self._hex) if self.isEnabled() else Qt.NoBrush)
        painter.drawEllipse(centre, radius, radius)
        if not self.isEnabled():
            reach = QPointF(radius * 0.7, -radius * 0.7)
            painter.drawLine(centre - reach, centre + reach)
        elif self.isChecked():
            painter.setPen(QPen(QColor(TEXT), 1.5))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(centre, radius + 3, radius + 3)
        side = int(room + _SWATCH / 2 + 5)
        box = self.rect().adjusted(6 if rtl else side, 0, -side if rtl else -6, 0)
        painter.setPen(QColor(TEXT if self.isEnabled() else MUTED))
        edge = Qt.AlignRight if rtl else Qt.AlignLeft
        painter.drawText(box, edge | Qt.AlignAbsolute | Qt.AlignVCenter,
                         self.fontMetrics().elidedText(self.text(), Qt.ElideRight, box.width()))


def _box(layout) -> QFrame:
    """A rounded box around *layout*, like the cards of the rest of the app."""
    frame = QFrame()
    frame.setObjectName("PanelBox")
    layout.setContentsMargins(12, 8, 12, 8)
    frame.setLayout(layout)
    return frame


class RoutePanel(QFrame):
    """One line's details. `show_line(line, record=None)` fills it in."""

    enabledChanged = Signal(str, bool)
    rangeAdded = Signal(str, str)
    rangeRemoved = Signal(str, str)
    colorChanged = Signal(str, str)
    deleteRequested = Signal(str)
    openPageRequested = Signal(str)
    closed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RoutePanel")
        # The app's stylesheet paints every widget in the window's colour;
        # inside the panel only the boxes have one of their own.
        self.setStyleSheet(
            f"QFrame#RoutePanel{{background:{SUNKEN};border:0;"
            f"border-left:1px solid {LINE};border-right:1px solid {LINE};}}"
            "RoutePanel QLabel, QWidget#PanelBody, RoutePanel QScrollArea"
            "{background:transparent;}"
            f"QFrame#PanelBox{{background:{SURFACE};border:1px solid {LINE};"
            "border-radius:10px;}")
        self._line: RouteLine | None = None
        self._record = None
        # Every saved lane, from the owner's `set_lane_records()`; empty
        # until it is called, so a panel alone knows only its own record.
        self._records: list = []
        # {swatch name: the button}. Rebuilt by `_fill_body()`.
        self._swatches: dict[str, QToolButton] = {}
        # The colours the user picked in this panel, by lane uid, before the
        # owner has saved them: the swatch a lane holds stays free for it.
        self._chosen: dict[str, str] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        # -- the head: the line's name, and the way out of the panel. Both
        # are held by the panel itself, never by a row widget, so a test can
        # find them where they are shown.
        self.name_label = QLabel("")
        self.name_label.setObjectName("H1")
        self.name_label.setWordWrap(True)
        self.close_btn = IconButton("close", tr("Close the line's details"))
        set_help(self.close_btn,
                 tr("Closes this panel and puts the focus back on the line."),
                 tr("Changed your mind? Close it and the map is yours again."))
        self.close_btn.clicked.connect(self._close)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(self.name_label, 1)
        head.addWidget(self.close_btn, 0, Qt.AlignTop)
        outer.addLayout(head)

        # -- the lane's own row: its kind, its state in words, the switch.
        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(8)
        self.kind_label = QLabel("")
        self.kind_label.setWordWrap(True)
        self.state_label = QLabel("")
        self.state_label.setObjectName("Muted")
        self.state_label.setWordWrap(True)
        self.switch = Switch()
        self.switch.setAccessibleName(tr("This tunnel is on"))
        set_help(self.switch,
                 tr("Turns this tunnel's ranges on or off."),
                 tr("Off keeps the ranges on the map and carries nothing."))
        self.switch.toggled.connect(self._on_toggled)
        self.toggle_row = _box(toggle_row)
        toggle_row.addWidget(self.kind_label, 1)
        toggle_row.addWidget(self.state_label, 0, Qt.AlignVCenter)
        toggle_row.addWidget(self.switch, 0, Qt.AlignVCenter)
        outer.addWidget(self.toggle_row)
        self.note_label = QLabel("")
        self.note_label.setWordWrap(True)
        outer.addWidget(self.note_label)

        # -- a scroll area: a lane with many ranges is longer than the panel.
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("PanelBody")
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(10)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)

    # -- the contract -------------------------------------------------------

    def show_line(self, line: RouteLine, record=None) -> None:
        """Fill the panel for *line*. *record* is the saved lane behind it,
        when the line is a lane; without one there is no switch, no range
        list and no Delete."""
        self._line = line
        self._record = record
        self.name_label.setText(line.name or line.key)
        self.name_label.setToolTip(line.full or line.name)
        self.setAccessibleName(line.full or line.name)
        is_lane = record is not None
        self.toggle_row.setVisible(is_lane)
        # A lane's kind and state must not stay readable while the panel
        # shows a line that is not a lane. The state reads for every line;
        # the kind only for a lane.
        self.kind_label.setText("")
        self.show_state(line)
        if is_lane:
            self.kind_label.setText(
                ltr(tr(_KIND_WORDS.get(record.kind, record.kind))))
            # Blocking the signal: filling the switch in is not the user
            # turning the lane off, so nothing may be saved here.
            self.switch.blockSignals(True)
            self.switch.setChecked(bool(record.enabled))
            self.switch.blockSignals(False)
        self._fill_body(line, record)

    def show_state(self, line: RouteLine) -> None:
        """The state in words. A lane that is switched on and not running is
        "Disconnected": "Off" beside a switch that is on would be wrong."""
        word = _STATE_WORDS.get(line.state, "Off")
        if word == "Off" and self._record is not None and self._record.enabled:
            word = "Disconnected"
        self.state_label.setText(tr(word))
        self.note_label.setText(line.note)
        self.note_label.setVisible(bool(line.note))

    def set_lane_records(self, records) -> None:
        """Every saved lane, so a taken range or colour can name its owner.
        Called by the owner before `show_line()`; the panel never reads the
        store itself."""
        self._records = list(records or [])
        if self._line is not None:
            self._fill_body(self._line, self._record)

    @property
    def key(self) -> str:
        """The line's key, "" before the first `show_line()`."""
        return self._line.key if self._line is not None else ""

    @property
    def record(self):
        """The saved lane the panel shows, None for a line that is not a
        lane. Its `wants` and `color` carry what the user just changed, so
        the owner saves this very object."""
        return self._record

    # -- internals ----------------------------------------------------------

    def _fill_body(self, line: RouteLine, record) -> None:
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            if item.widget():
                # Hidden now: the old text would show through the new one
                # until the event loop deletes it.
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout() is not None:
                self._drop_layout(item.layout())
        self._swatches = {}

        if record is not None:
            self._fill_lane(line, record)
            self.body_layout.addStretch(1)
            return

        what = QLabel(line.caption or line.detail or line.full or "")
        what.setWordWrap(True)
        self.body_layout.addWidget(what)
        page = _PAGE_OF_ROLE.get(line.role, "")
        if page:
            button = QPushButton(tr(_PAGE_NAMES[page]))
            button.setObjectName("Primary")
            button.clicked.connect(self._open_page)
            self.body_layout.addWidget(button)
        elif line.role == "external":
            # Another program owns this route: one sentence, and no button.
            said = QLabel(tr(_ANOTHER_PROGRAM))
            said.setObjectName("Muted")
            said.setWordWrap(True)
            self.body_layout.addWidget(said)
        self.body_layout.addStretch(1)

    def _fill_lane(self, line: RouteLine, record) -> None:
        title = QLabel(tr("Ranges that go through this tunnel"))
        title.setWordWrap(True)
        self.body_layout.addWidget(title)

        self.range_rows = QVBoxLayout()
        self.range_rows.setSpacing(2)
        self.body_layout.addWidget(_box(self.range_rows))
        self._draw_ranges(record)

        self.range_error = QLabel("")
        self.range_error.setObjectName("Muted")
        self.range_error.setWordWrap(True)
        self.range_error.setVisible(False)
        self.body_layout.addWidget(self.range_error)

        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("10.20.0.0/16")
        self.range_edit.setAccessibleName(tr("A range, like 10.20.0.0/16"))
        set_help(self.range_edit,
                 tr("One range that goes through this tunnel. Press Enter or "
                    "Add."),
                 tr("10.20.0.0/16 sends everything on it through the tunnel."))
        self.range_edit.setLayoutDirection(Qt.LeftToRight)
        self.range_edit.returnPressed.connect(self._add)
        add = QPushButton(tr("Add"))
        add.setObjectName("Primary")
        add.clicked.connect(self._add)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.range_edit, 1)
        row.addWidget(add, 0, Qt.AlignVCenter)
        self.body_layout.addLayout(row)

        colour = QLabel(tr("Line colour"))
        colour.setWordWrap(True)
        self.body_layout.addWidget(colour)
        colours = QGridLayout()
        colours.setSpacing(4)
        for index, (name, hex_, _word) in enumerate(_SWATCHES):
            button = _SwatchButton(hex_)
            button.clicked.connect(lambda _=False, c=name: self._pick(c))
            colours.addWidget(button, index // 2, index % 2)
            self._swatches[name] = button
        self.body_layout.addWidget(_box(colours))

        delete = QPushButton(tr("Delete"))
        delete.setObjectName("DangerQuiet")
        delete.clicked.connect(self._delete)
        self.body_layout.addWidget(delete)

        self._refresh_colour(record)

    # -- the ranges ---------------------------------------------------------

    def _ranges(self, record) -> list[str]:
        """What the tunnel carries: the user's own ranges, else the ones its
        server or its file gave. Adding one keeps those instead of silently
        replacing them."""
        return [str(w) for w in wants_of(record)]

    def _draw_ranges(self, record) -> None:
        """The list under the ranges title, one row per range. Built on every
        change, so each row's button reports its own range's text."""
        wants = self._ranges(record)
        if not wants:
            none = QLabel(tr("No range yet."))
            none.setObjectName("Muted")
            none.setWordWrap(True)
            self.range_rows.addWidget(none)
            return
        for text in wants:
            row = QHBoxLayout()
            row.setSpacing(6)
            label = QLabel(ltr(text))
            label.setObjectName("Mono")
            label.setWordWrap(True)
            # A range is data to read or copy, not a control.
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            remove = IconButton("close", tr("Remove {range}", range=text))
            set_help(remove, tr("Removes this range from the tunnel."),
                     tr("The range goes back to the main server."))
            remove.clicked.connect(lambda _=False, w=text: self._remove(w))
            row.addWidget(label, 1)
            row.addWidget(remove, 0, Qt.AlignTop)
            self.range_rows.addLayout(row)

    def _show_error(self, text: str) -> None:
        self.range_error.setText(text)
        self.range_error.setVisible(bool(text))

    def _add(self) -> None:
        """Add the field's text: a range another lane holds reads as the
        planner's own problem, with that lane's name; one this lane already
        holds says so; anything else joins `record.wants`.

        The planner is run over the lanes as they are saved -- the typed
        text is judged on its own, so one bad entry already on the record
        never hides the answer to the one being typed."""
        if self._line is None or self._record is None:
            return
        text = self.range_edit.text().strip()
        if not text:
            return
        typed = _with_wants(self._record, [text])
        problems = self._plan_problems([typed])
        own = [p for p in problems if p.lane == typed.uid]
        bad = next((p for p in own if p.code == "bad-cidr"), None)
        if bad is not None:
            self._show_error(self._problem_text(bad))
            return
        wants = self._ranges(self._record)
        if text in wants:
            self._show_error(tr("This tunnel already has {range}.",
                                range=ltr(text)))
            return
        # The planner names the loser in `lane` and the winner in `other`; which
        # one this tunnel is depends on the uids, and it is refused either way.
        prefix = str(ipaddress.ip_network(text, strict=False))
        shared = next((p for p in problems if p.code == "shared-prefix"
                       and p.prefix == prefix
                       and typed.uid in (p.lane, p.other)), None)
        if shared is not None:
            self._show_error(self._problem_text(shared))
            return
        wants.append(text)
        self._record.wants = wants
        self.range_edit.clear()
        self._show_error("")
        self.rangeAdded.emit(self._line.key, text)

    def _remove(self, text: str) -> None:
        if self._line is None or self._record is None:
            return
        wants = self._ranges(self._record)
        if text in wants:
            wants.remove(text)
            self._record.wants = wants
        self._show_error("")
        self.rangeRemoved.emit(self._line.key, text)

    def _lanes(self) -> list[plan_mod.Lane]:
        """Every saved lane as the planner's own input, this lane's record
        with its typed ranges already in it."""
        records = list(self._records)
        if self._record is not None and \
                all(rec.uid != self._record.uid for rec in records):
            records.append(self._record)
        return [plan_mod.Lane(uid=rec.uid, kind=rec.kind, name=rec.name,
                              wants=self._ranges(rec), mode=rec.mode,
                              priority=rec.priority, allow_lan=rec.allow_lan,
                              server_ip=rec.server_ip)
                for rec in records]

    def _plan_problems(self, extra: list | None = None) -> list[plan_mod.Problem]:
        lanes = self._lanes()
        if extra:
            lanes.extend(extra)
        return plan_mod.plan(lanes).problems

    def _problem_text(self, problem: plan_mod.Problem) -> str:
        """The planner's problem in the planner's words, with every lane it
        names under the name this app shows that lane under."""
        text = problem.text
        for rec in self._records:
            if rec.name and rec.uid and rec.uid != rec.name:
                text = text.replace(rec.uid, rec.name)
        return text

    # -- the colour ---------------------------------------------------------

    def _own_colour(self, record) -> str:
        """The colour this lane holds: one the user just picked here wins
        over the saved one, until the owner has saved it."""
        return str(self._chosen.get(record.uid, "") or record.color or "")

    def _colour_owners(self, own_uid: str) -> dict[str, str]:
        """{colour name: the lane that holds it} among the other saved
        lanes. This lane's own colour is left out: it is about to change."""
        out: dict[str, str] = {}
        for rec in self._records:
            if rec.uid == own_uid:
                continue
            color = str(rec.color or "")
            if color and color not in out:
                out[color] = rec.name or rec.uid
        return out

    def _refresh_colour(self, record) -> None:
        """One swatch per colour: pressed for this lane's own, disabled for
        a colour another lane holds with its owner's name as its tooltip.
        The lane's own choice is never taken, so a lane may move from one
        colour to another and back."""
        chosen = self._own_colour(record)
        owners = self._colour_owners(record.uid)
        for name, _, word in _SWATCHES:
            button = self._swatches[name]
            owner = owners.get(name, "")
            taken = bool(owner) and name != chosen
            label = tr(word) if not taken else owner
            # Blocking the signals: filling a swatch in is not the user
            # picking a colour, so nothing is saved here.
            button.blockSignals(True)
            button.setChecked(name == chosen)
            button.blockSignals(False)
            button.setEnabled(not taken)
            button.setText(label)
            button.setToolTip(label)
            button.setAccessibleName(label)

    def _pick(self, color: str) -> None:
        if self._line is None or self._record is None:
            return
        self._chosen[self._record.uid] = color
        self._record.color = color
        self._refresh_colour(self._record)
        self.colorChanged.emit(self._line.key, color)

    def _drop_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                # Hidden now: the old text would show through the new one
                # until the event loop deletes it.
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout() is not None:
                self._drop_layout(item.layout())

    def _on_toggled(self, on: bool) -> None:
        if self._line is not None:
            self.enabledChanged.emit(self._line.key, bool(on))

    def _delete(self) -> None:
        if self._line is not None:
            self.deleteRequested.emit(self._line.key)

    def _open_page(self) -> None:
        """The button only exists for a line whose role names a page, so the
        role is the one thing to look up here."""
        if self._line is None:
            return
        page = _PAGE_OF_ROLE.get(self._line.role, "")
        if page:
            self.openPageRequested.emit(page)

    def _close(self) -> None:
        if self._line is not None:
            self.closed.emit(self._line.key)
