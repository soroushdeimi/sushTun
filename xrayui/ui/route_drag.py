"""Drag a site or app ticket onto a line of the Routes map.

One state machine for the mouse and the keyboard: idle -> picked -> idle, or
idle -> aiming -> idle while the button is held. All lines are judged once, at
the pick (`offers()`); aiming and dropping only look the answer up. While a
ticket is picked a sheet lies over the map: it takes the mouse, the keys and
the focus, so the map's own buttons never open a panel in the middle of it.

Nothing is saved here. `dropped` carries the finished list and is only sent
for a line that may take the ticket.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from ..core import routing as routing_mod
from ..core import sitepresets, siteroutes, strict
from ..i18n import ltr, tr
from .theme import ACCENT, LINE, SUNKEN, SURFACE, TEXT

IDLE = "idle"
PICKED = "picked"    # clicked or chosen with the keys; the next click drops
AIMING = "aiming"    # the mouse button is held; its release drops

# The two targets every ticket has, also when the map has no line for them.
BLOCK_KEY = "block"
ANOTHER_KEY = "another"

WIRE_UNDER = 7.0                  # px: the dark stroke under the wire
WIRE_FACE = 2.5                   # px: the wire itself
WIRE_DASH = (8.0, 4.0, 2.0, 4.0)  # px: dash-dot
WIRE_BEND = 14.0                  # px: its corners
WIRE_ASIDE = 30.0                 # px: it comes down beside the lines' ends
DIAMOND = 11.0                    # px: half the diamond at its end


@dataclass(frozen=True)
class Offer:
    """What one line answers for one ticket."""

    allowed: bool
    sentence: str = ""                   # before the drop, or why it may not
    new_site_routes: list | None = None  # the list to save
    receipt: str = ""                    # after the drop
    test: bool = False                   # refused until the servers are tested


class Sheet(QWidget):
    """Lies over the map while a ticket is picked, and draws the wire."""

    moved = Signal(QPointF)
    clicked = Signal(QPointF)
    stepped = Signal(int)
    accepted = Signal()
    cancelled = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._source = self._target = None
        self._inward = 0.0
        self.hide()

    def lay(self) -> None:
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.setFocus(Qt.OtherFocusReason)

    def draw(self, source: QPointF, target: QPointF | None,
             inward: float = 0.0) -> None:
        self._source, self._target, self._inward = source, target, inward
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt convention
        self.moved.emit(event.position())

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt convention
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt convention
        if event.button() == Qt.LeftButton:
            self.clicked.emit(event.position())
        else:
            self.cancelled.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt convention
        key = event.key()
        if key == Qt.Key_Escape:
            self.cancelled.emit()
        elif key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.accepted.emit()
        elif key in (Qt.Key_Down, Qt.Key_Up):
            self.stepped.emit(1 if key == Qt.Key_Down else -1)
        else:
            super().keyPressEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        """Tab walks over the lines; it does not leave the map."""
        self.stepped.emit(1 if forward else -1)
        return True

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().focusOutEvent(event)
        self.cancelled.emit()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt convention
        if self._source is None or self._target is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = wire_path(self._source, self._target, self._inward)
        painter.setPen(QPen(QColor(SUNKEN), WIRE_UNDER, Qt.SolidLine,
                            Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(path)
        pen = QPen(QColor(TEXT), WIRE_FACE, Qt.CustomDashLine, Qt.FlatCap)
        pen.setDashPattern([length / WIRE_FACE for length in WIRE_DASH])
        painter.setPen(pen)
        painter.drawPath(path)
        painter.setPen(QPen(QColor(TEXT), WIRE_FACE))
        painter.setBrush(QColor(SUNKEN))
        x, y = self._target.x(), self._target.y()
        painter.drawPolygon(QPolygonF([
            QPointF(x, y - DIAMOND), QPointF(x + DIAMOND, y),
            QPointF(x, y + DIAMOND), QPointF(x - DIAMOND, y)]))
        painter.end()


def wire_path(source: QPointF, target: QPointF, inward: float = 0.0) -> QPainterPath:
    """Down out of the ticket, across, down, and into the target. *inward* is
    how far beside the target it comes down, clear of the other lines' ends."""
    path = QPainterPath(source)
    column = target.x() + inward
    across = column - source.x()
    bend = min(WIRE_BEND, abs(across) / 2, max(0.0, target.y() - source.y()) / 2)
    side = 1.0 if across >= 0 else -1.0
    y = source.y() + bend
    path.quadTo(source.x(), y, source.x() + side * bend, y)
    path.lineTo(column - side * bend, y)
    path.quadTo(column, y, column, y + bend)
    path.lineTo(column, target.y())
    path.lineTo(target)
    return path


class PickBar(QFrame):
    """Under the map while a ticket is picked: what would happen, the two
    targets that are not lines, and the way out."""

    chosen = Signal(str)
    cancelled = Signal()
    testAsked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PickBar")
        self.setStyleSheet(
            f"QFrame#PickBar{{background:{SURFACE};border:1px solid {LINE};"
            "border-radius:10px;}QFrame#PickBar QLabel{background:transparent;}"
            f"QPushButton[aimed=\"true\"]{{border:2px solid {ACCENT};}}")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(10)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        row.addWidget(self.label, 1)
        self.btn_test = self._button(tr("Test my servers"))
        self.btn_test.setObjectName("Primary")
        self.btn_test.clicked.connect(self.testAsked)
        self.btn_test.hide()
        row.addWidget(self.btn_test)
        self.targets: dict[str, QPushButton] = {}
        for key, text in ((ANOTHER_KEY, tr("Another server...")),
                          (BLOCK_KEY, tr("Block it"))):
            button = self._button(text)
            button.clicked.connect(lambda _on=False, key=key: self.chosen.emit(key))
            self.targets[key] = button
            row.addWidget(button)
        self.btn_cancel = self._button(tr("Cancel"))
        self.btn_cancel.clicked.connect(self.cancelled)
        row.addWidget(self.btn_cancel)
        self.hide()

    @staticmethod
    def _button(text: str) -> QPushButton:
        button = QPushButton(text)
        # The sheet keeps the focus: the keys walk over these as well.
        button.setFocusPolicy(Qt.NoFocus)
        return button

    def target_at(self, at: QPoint) -> str:
        """The target under a global point, "" for none."""
        for key, button in self.targets.items():
            if button.isVisible() and button.rect().contains(button.mapFromGlobal(at)):
                return key
        return ""

    def show_target(self, key: str, sentence: str, test: bool = False) -> None:
        self.label.setText(sentence)
        self.btn_test.setVisible(test)
        for name, button in self.targets.items():
            button.setProperty("aimed", name == key)
            button.style().unpolish(button)
            button.style().polish(button)


class RouteDrag(QObject):
    """Joins the strip, the map and the bar."""

    dropped = Signal(str, str, list, str)  # ticket, line, list to save, receipt
    anotherRequested = Signal(str)         # ticket: the page shows the servers
    started = Signal(str)
    cancelled = Signal()
    testRequested = Signal()

    def __init__(self, strip, map: QWidget, bar: PickBar,
                 judge: Callable[[str, Iterable[str]], dict[str, Offer]],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._strip, self._map, self._bar, self._judge = strip, map, bar, judge
        self._sheet = Sheet(map)
        self._press: tuple[str, QPoint] | None = None
        self._state, self._key, self._target = IDLE, "", ""
        self._offers: dict[str, Offer] = {}
        strip.pressed.connect(self._pressed)
        strip.dragged.connect(self._dragged)
        strip.released.connect(self._released)
        strip.picked.connect(self.pick)
        self._sheet.moved.connect(self._sheet_moved)
        self._sheet.clicked.connect(self._sheet_clicked)
        self._sheet.stepped.connect(self._step)
        self._sheet.accepted.connect(self._accept)
        self._sheet.cancelled.connect(self.cancel)
        bar.chosen.connect(self._drop)
        bar.cancelled.connect(self.cancel)
        bar.testAsked.connect(self._ask_test)

    @property
    def state(self) -> str:
        return self._state

    @property
    def target(self) -> str:
        return self._target

    # -- the states ----------------------------------------------------------

    def pick(self, key: str) -> None:
        """Take a ticket. The picked one again puts it back."""
        again = self._state == PICKED and key == self._key
        if self._state != IDLE:
            self.cancel()
        if again:
            return
        lines = [line.key for line in getattr(self._map, "lines", ())]
        keys = lines + [k for k in (BLOCK_KEY, ANOTHER_KEY) if k not in lines]
        offers = self._judge(key, keys)
        if not offers:
            self._strip.set_picked(None)
            return
        self._offers, self._key, self._state = offers, key, PICKED
        self._map.set_pick({k: "" if offer.allowed else offer.sentence
                            for k, offer in offers.items()})
        self._strip.set_picked(key)
        self._bar.show_target("", tr("Pick a line for it."))
        self._bar.show()
        self._bar.raise_()
        self._sheet.draw(self._source_point(), None)
        self._sheet.lay()
        self.started.emit(key)

    def cancel(self) -> None:
        if self._state == IDLE:
            return
        self._reset()
        self.cancelled.emit()

    def lines_changed(self) -> None:
        """The map has other lines now: the answers no longer fit."""
        self.cancel()

    def _reset(self) -> None:
        key, self._key = self._key, ""
        # Idle first: hiding the sheet takes its focus, which would cancel.
        self._state, self._target, self._offers, self._press = IDLE, "", {}, None
        self._map.set_pick(None)
        self._sheet.hide()
        self._bar.hide()
        self._bar.btn_test.hide()
        self._strip.set_picked(None)
        self._strip.focus_ticket(key)

    def _drop(self, line: str) -> None:
        key, offer = self._key, self._offers.get(line)
        self._reset()
        if offer is not None and offer.allowed and line == ANOTHER_KEY:
            self.anotherRequested.emit(key)
        elif offer is not None and offer.allowed and offer.new_site_routes is not None:
            self.dropped.emit(key, line, offer.new_site_routes, offer.receipt)
        else:
            self.cancelled.emit()

    # -- the mouse, held: Qt sends every event to the ticket -----------------

    def _pressed(self, key: str, at: QPoint) -> None:
        self._press = (key, at)

    def _dragged(self, at: QPoint) -> None:
        if self._press is not None and self._state != AIMING:
            key, start = self._press
            if (at - start).manhattanLength() < QApplication.startDragDistance():
                return
            self.cancel()
            self.pick(key)
            if self._state != PICKED:
                self._press = None
                return
            self._state = AIMING
        if self._state == AIMING:
            self._aim(at)

    def _released(self, at: QPoint) -> None:
        self._press = None
        if self._state == AIMING:
            self._aim(at)
            if self._needs_test(self._target):
                self._state = PICKED  # stays up, so the button can be pressed
            else:
                self._drop(self._target)

    # -- the mouse, free: the sheet gets the events --------------------------

    def _sheet_moved(self, pos: QPointF) -> None:
        if self._state == PICKED:
            self._aim(self._sheet.mapToGlobal(pos.toPoint()))

    def _sheet_clicked(self, pos: QPointF) -> None:
        if self._state != PICKED:
            return
        self._aim(self._sheet.mapToGlobal(pos.toPoint()))
        # A click beside a line, or on one that says no, keeps the ticket: the
        # reason stays readable and the next click can go elsewhere.
        if self._allowed(self._target):
            self._drop(self._target)

    # -- aiming ----------------------------------------------------------------

    def _allowed(self, key: str) -> bool:
        return key in self._offers and self._offers[key].allowed

    def _needs_test(self, key: str) -> bool:
        return key in self._offers and self._offers[key].test

    def _ask_test(self) -> None:
        self.cancel()
        self.testRequested.emit()

    def _aim(self, at: QPoint) -> None:
        pos = self._map.mapFromGlobal(at)
        key = self._bar.target_at(at)
        if not key and self._map.visibleRegion().contains(pos):
            key = self._map.line_at(QPointF(pos)) or ""
        self._show(key if key in self._offers else "", QPointF(pos))

    def _show(self, key: str, pos: QPointF | None = None) -> None:
        self._target = key
        allowed = self._allowed(key)
        self._map.set_pick_hover(key if allowed else None)
        end = self._map.target_point(key) if allowed else None
        # The lines run from the end towards the computer: that side is free.
        side = 1 if self._map.layoutDirection() == Qt.RightToLeft else -1
        self._sheet.draw(self._source_point(), end or pos,
                         side * WIRE_ASIDE if end is not None else 0.0)
        # Off every line, the reason and its button stay: the pointer is on
        # its way to them.
        if key:
            self._bar.show_target(key, self._offers[key].sentence, self._needs_test(key))
        elif self._bar.btn_test.isHidden():
            self._bar.show_target(key, tr("Pick a line for it."))
        self._reveal(end or pos)

    def _reveal(self, point: QPointF | None) -> None:
        """Scroll the map when the pointer or the target nears its edge."""
        view = self._map.parentWidget()
        area = view.parentWidget() if view is not None else None
        if point is not None and hasattr(area, "ensureVisible"):
            area.ensureVisible(int(point.x()), int(point.y()), 0, 40)

    def _step(self, by: int) -> None:
        keys = [key for key in self._offers
                if self._allowed(key) or self._needs_test(key)]
        if self._state == PICKED and keys:
            at = keys.index(self._target) if self._target in keys else (-1 if by > 0 else 0)
            self._show(keys[(at + by) % len(keys)])

    def _accept(self) -> None:
        if self._state != PICKED or not self._target:
            return
        if self._needs_test(self._target):
            self._ask_test()
        else:
            self._drop(self._target)

    def _source_point(self) -> QPointF:
        """Where the wire starts: under the ticket, at the map's top edge."""
        return QPointF(self._strip.ticket_x(self._key, self._map), 0.0)


# -- the rules ----------------------------------------------------------------

# A group counts as blocked when its own site is: a rule against one of its
# ad hosts does not close it, and one against youtube.com does.
_MAIN_SITE = {"youtube": "youtube.com", "instagram": "instagram.com",
              "telegram": "telegram.org", "github": "github.com"}


@dataclass(frozen=True)
class _Subject:
    """One ticket with everything about it that no line changes."""

    preset: str | None
    site: str
    name: str
    owner: tuple[str, str] | None
    blocked: bool    # the user's own routing rules block it
    strict: bool     # strict mode keeps it on the main server
    app: dict | None = None  # what gets saved, for an app


def item_of(ticket: str) -> dict:
    """A ticket's key, "preset:ai", "site:example.com" or "app:<key>", as an item."""
    kind, _, key = ticket.partition(":")
    return {"kind": kind, "key": key}


def offers(facts, item: dict, keys: Iterable[str]) -> dict[str, Offer]:
    """Every line's answer for one ticket. What depends only on the ticket is
    worked out once, so this is one pass over the rules and one per line."""
    subject = _subject(facts, item)
    return {key: _offer(facts, subject, key) for key in keys}


def plan(facts, item: dict, key: str) -> Offer:
    """One line's answer for one ticket."""
    return _offer(facts, _subject(facts, item), key)


def _subject(facts, item: dict) -> _Subject:
    key = str(item.get("key") or "")
    if item.get("kind") == "app":
        app = item["app"]
        owner = siteroutes.owner(facts.site_items, app=key)
        # Isolated: a Latin name first would turn a Persian sentence around.
        return _Subject(None, "", ltr(app["name"]), owner, False, False, app)
    if item.get("kind") == "preset":
        group = sitepresets.get(key)
        hosts = ([_MAIN_SITE[key]] if key in _MAIN_SITE else
                 [_bare(entry) for entry in (group.domains if group else ())])
        name = tr(group.name) if group else key
        owner = siteroutes.owner(facts.site_items, preset=key)
        preset, site = key, ""
    else:
        found = siteroutes.normalise_domains([key])
        preset, site = None, found[0] if found else ""
        hosts = [_bare(site)] if site else []
        name = _bare(site) or key
        owner = siteroutes.owner(facts.site_items, site=site) if site else None
    names = _block_names(facts.routing)
    blocked = bool(hosts) and bool(names) and all(_covered(h, names) for h in hosts)
    kept = strict.is_active(facts.strict) and (
        preset == "ai" or (preset is None and any(
            _covered(h, {_bare(d) for d in strict.protected_domains(facts.strict)})
            for h in hosts)))
    return _Subject(preset, site, name, owner, blocked, kept)


def _offer(facts, it: _Subject, key: str) -> Offer:
    if key.startswith(("lane:", "vpn:")):
        return Offer(False, tr("This line is only for networks."))
    if it.blocked:
        return Offer(False, tr("It is in your blocked list. Remove it there first."))
    main = facts.profile.uid if facts.profile is not None else ""
    if key == "main":
        if it.owner is None or it.owner == ("server", main):
            return Offer(False, tr("It is already here."))
        return Offer(True, tr("{name} goes through the main server.", name=it.name),
                     _moved(facts, it, None),
                     tr("{name} follows the main server again.", name=it.name))
    if it.strict:
        return Offer(False, tr("Strict mode keeps these on your main server."))
    if key == ANOTHER_KEY:
        return Offer(True, tr("Choose another of your servers."))
    if key in ("direct", BLOCK_KEY):
        if it.owner is not None and it.owner[0] == key:
            return Offer(False, tr("It is already here."))
        if key == BLOCK_KEY:
            before = (tr("{name} gets no internet at all.", name=it.name) if it.app
                      else tr("{name} will not open at all.", name=it.name))
            after = tr("{name} is blocked.", name=it.name)
        elif it.app:
            before = tr("{name} connects without the VPN.", name=it.name)
            after = tr("{name} will connect without the VPN.", name=it.name)
        else:
            before = tr("{name} opens without the VPN.", name=it.name)
            after = tr("{name} will open without the VPN.", name=it.name)
        return Offer(True, before, _moved(facts, it, key), after)
    if key == "auto":
        if it.owner is not None and it.owner[0] == "auto":
            return Offer(False, tr("It is already here."))
        if facts.auto_count < 2:
            return Offer(False, tr("Test your servers first: this needs two that answer."),
                         test=True)
        return Offer(True, tr("{name} always goes through the best server.", name=it.name),
                     _moved(facts, it, "auto"),
                     tr("{name} is on the automatic line.", name=it.name))
    uid = _server_of(facts, key)
    if uid is None:
        return Offer(False)
    profile = facts.get_profile(uid) if uid and facts.get_profile else None
    if profile is None:
        return Offer(False, tr("This server no longer exists."))
    if it.owner == ("server", uid) or (it.owner is None and uid == main):
        return Offer(False, tr("It is already here."))
    name = profile.name or profile.address
    return Offer(True, tr("{name} goes through {server}.", name=it.name, server=name),
                 _moved(facts, it, "server", uid),
                 tr("{name} is saved for {server}.", name=it.name, server=name))


def _moved(facts, it: _Subject, target: str | None, uid: str = "") -> list:
    """The saved list with the ticket on *target*, None for the main server."""
    what = ({"app": it.app} if it.app else
            {"preset": it.preset} if it.preset is not None else {"site": it.site})
    items = list(facts.site_items)
    if target is None:
        return siteroutes.release(items, **what)
    return siteroutes.assign(items, target=target, profile_uid=uid, **what)


def _server_of(facts, key: str) -> str | None:
    """The server behind a "sites:<uid>" or "proxy:<port>" line; None for a
    line that has none."""
    kind, _, rest = key.partition(":")
    if kind == "sites":
        return rest
    if kind == "proxy":
        return next((str(item.get("profile_uid") or "") for item in facts.proxy_items
                     if isinstance(item, dict) and str(item.get("port")) == rest), "")
    return None


def _block_names(routing: dict) -> set[str]:
    """Every site the user's own rules block."""
    return {_bare(str(entry)) for rule in routing_mod.build_rules(routing)
            if rule.get("outboundTag") == "block" for entry in rule.get("domain") or []}


def _covered(host: str, names: set[str]) -> bool:
    """Whether *names* holds the host or one of its parents."""
    parts = host.split(".")
    return any(".".join(parts[i:]) in names for i in range(len(parts)))


def _bare(entry: str) -> str:
    kind, colon, rest = entry.partition(":")
    return rest if colon and kind in ("domain", "full", "regexp", "keyword") else entry
