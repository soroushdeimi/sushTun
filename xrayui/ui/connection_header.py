"""The macOS-style connection header card, rebuilt as a standalone widget
(not yet placed in MainWindow). It keeps the old status card's public API --
set(key, value) and set_connected(bool) -- but owns its own buttons and
emits intent signals instead of reaching into MainWindow's widget graph.

Layout (LTR shown; RTL mirrors the whole thing):
  Row 1: [tile 44px] [title + timer pill]    ─── [action button] [⋯]
  Row 2: [meta line · elide middle]           [Down / Up] [This session]
                                               (stats move to row 3 below
                                                when the header is < 640 px)
  Row 3 (invisible until narrow):             [Down / Up] [This session]

  Row 4: [reconnect notice + Reconnect now]
"""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core import geo_exit
from ..i18n import current, ltr, tr
from .flags import flag_pixmap
from .help import set_help
from .icons import icon
from .mac import IconButton
from .theme import MUTED, OK, TEXT

_NARROW_THRESHOLD = 640
_META_ORDER = ("country", "relay", "protocol", "delay", "iface")


class ConnectionHeader(QFrame):
    connectRequested = Signal()
    disconnectRequested = Signal()
    restoreNetworkRequested = Signal()
    serverlessOnlyRequested = Signal()
    reconnectRequested = Signal()
    serverlessToggled = Signal(bool)
    warpToggled = Signal(bool)
    fixRequested = Signal()
    slowRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Card")
        self._narrow: bool | None = None  # unknown at init
        self._meta_full: str = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(10)

        # ── Row 1: tile · title+pill · ─── [action] [⋯] ──
        row1 = QHBoxLayout()
        row1.setSpacing(16)

        self._tile = QLabel()
        self._tile.setObjectName("StatusTile")
        self._tile.setFixedSize(44, 44)
        self._tile.setAlignment(Qt.AlignCenter)
        row1.addWidget(self._tile)

        mid = QVBoxLayout()
        mid.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self._state = QLabel()
        self._state.setObjectName("H1")
        self._timer_pill = QLabel("")
        self._timer_pill.setObjectName("PillOn")
        self._timer_pill.setVisible(False)
        set_help(self._timer_pill,
                 tr("How long this connection has been up."),
                 tr("Handy for noticing that a call dropped the tunnel an hour ago."))
        title_row.addWidget(self._state)
        title_row.addWidget(self._timer_pill)
        title_row.addStretch(1)
        self.btn_fix = QPushButton(tr("Fix it for me"))
        self.btn_fix.clicked.connect(self.fixRequested)
        set_help(self.btn_fix,
                 tr("Checks what is wrong and offers one button that fixes it."),
                 tr("Pages stay empty? Press this first."))
        mid.addLayout(title_row)
        # Its own line under the state: beside it, a 560 px window overflows.
        mid.addWidget(self.btn_fix, 0, Qt.AlignLeading)
        # What the current place adds, e.g. "Cafe: the kill switch is on here".
        self.place_line = QLabel("")
        self.place_line.setObjectName("Muted")
        self.place_line.setWordWrap(True)
        self.place_line.setVisible(False)
        mid.addWidget(self.place_line)
        row1.addLayout(mid, 1)

        self._actions = actions = QHBoxLayout()
        actions.setSpacing(6)
        self.btn_connect = QPushButton(tr("Connect"))
        self.btn_connect.setObjectName("Primary")
        self.btn_connect.clicked.connect(self.connectRequested)
        set_help(self.btn_connect,
                 tr("Turns the tunnel on. Your internet then goes through the "
                    "active server (the one with the dot), following your routing "
                    "rules."),
                 tr("Press it before settling into a café's Wi-Fi, then forget about it."))
        self.btn_disconnect = QPushButton(tr("Disconnect"))
        self.btn_disconnect.setObjectName("HeaderAction")
        self.btn_disconnect.clicked.connect(self.disconnectRequested)
        set_help(self.btn_disconnect,
                 tr("Turns the tunnel off and puts your network back the way it was."),
                 tr("A site that dislikes VPNs? One click and you're on your normal "
                    "connection again."))
        self.btn_serverless = QPushButton(tr("Serverless"))
        self.btn_serverless.setObjectName("HeaderAction")
        self.btn_serverless.setCheckable(True)
        self.btn_serverless.toggled.connect(self.serverlessToggled)
        set_help(self.btn_serverless,
                 tr("Sends the first server's connection out through Serverless: the TLS "
                    "handshake leaves your device in small pieces, so filtering that reads "
                    "the server name misses it. Works with TLS and REALITY servers, alone "
                    "or as the first link of a chain."),
                 tr("Your CDN server keeps getting reset by the filter? Turn this on and "
                    "connect again."))
        self.btn_warp = QPushButton(tr("WARP"))
        self.btn_warp.setObjectName("HeaderAction")
        self.btn_warp.setCheckable(True)
        self.btn_warp.toggled.connect(self.warpToggled)
        set_help(self.btn_warp,
                 tr("Adds Cloudflare after your server: you, then your server, then "
                    "Cloudflare, then the site. Sites see a Cloudflare address instead of "
                    "your server's."),
                 tr("A site blocks your server or keeps asking if you are a robot? Turn this on."))
        # Start compact: a first resize to a narrow width is measured against
        # this, and the label only comes back once there is room (resizeEvent).
        self._compact_serverless(True)
        actions.addWidget(self.btn_connect)
        actions.addWidget(self.btn_disconnect)
        actions.addWidget(self.btn_serverless)
        self.btn_more = self._build_more_button()
        # Square and as tall as Connect, so the pair lines up in every font.
        side = max(self.btn_connect.sizeHint().height(), self.btn_more.sizeHint().height())
        self.btn_more.setFixedSize(side, side)
        actions.addWidget(self.btn_more)
        row1.addLayout(actions)
        outer.addLayout(row1)

        # ── Row 2: meta line · ─── stats ──
        self._row2 = QHBoxLayout()
        self._row2.setSpacing(16)

        # The exit country's flag leads the meta line; hidden until known.
        self._flag = QLabel()
        self._flag.setFixedSize(20, 15)
        self._flag.setVisible(False)
        # A container so the help sits on the whole line while the label's own
        # tooltip stays free for the full text when the line is cut short.
        # Named so the theme keeps it transparent like the stats box: an
        # unnamed QWidget repaints the window BG inside the card.
        self._lead_box = QWidget(self)
        self._lead_box.setObjectName("HeaderLead")
        lead = QHBoxLayout(self._lead_box)
        lead.setContentsMargins(0, 0, 0, 0)
        lead.setSpacing(8)
        lead.addWidget(self._flag, 0, Qt.AlignVCenter)
        set_help(self._lead_box,
                 tr("The server you are using, its protocol and delay, the network "
                    "adapter, and the country your traffic comes out in."),
                 tr("Flag not where you wanted to be? Pick another server."))

        # Empty until something is known; a lone "—" read as a stray mark.
        self._meta = QLabel("")
        self._meta.setObjectName("Muted")
        # Ignored lets the meta shrink below its full text so it never forces
        # the header wide; _elide_meta keeps it readable and truthful instead.
        self._meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lead.addWidget(self._meta, 1)
        self._row2.addWidget(self._lead_box, 1)

        self._stats_box = QWidget(self)
        self._stats_box.setObjectName("HeaderStats")
        stats_layout = QHBoxLayout(self._stats_box)
        stats_layout.setContentsMargins(0, 0, 0, 0)
        stats_layout.setSpacing(22)
        self._down_up_col = self._build_stat_fig(
            stats_layout, tr("Down / Up"),
            tr("How fast data is flowing through the tunnel right now."),
            tr("Watch it while a download runs to see what the server can really do."))
        self._session_col = self._build_stat_fig(
            stats_layout, tr("This session"),
            tr("How much data has gone through the tunnel since you connected."),
            tr("Keeping an eye on a monthly data cap? Check it here."))
        self._row2.addWidget(self._stats_box)
        outer.addLayout(self._row2)

        # Row 3 (narrow): a permanently-present empty slot between the meta
        # row and the notice row. Wide it holds nothing (0 height); narrow
        # the stats box is moved here, under the meta line.
        self._row3 = QHBoxLayout()
        self._row3.addWidget(self.btn_warp, 0, Qt.AlignLeading | Qt.AlignBottom)
        outer.addLayout(self._row3)

        # ── Row 4: reconnect notice ──
        self._notice_label = QLabel("")
        self._notice_label.setObjectName("Muted")
        self._notice_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._notice_full = self._notice_given = ""
        self.btn_reconnect = QPushButton(tr("Reconnect now"))
        self.btn_reconnect.setObjectName("Primary")
        self.btn_reconnect.clicked.connect(self.reconnectRequested)
        set_help(self.btn_reconnect,
                 tr("Restarts the connection so the change you just made takes effect."),
                 tr("Changed the routing mode while connected? Press this and it "
                    "applies in a few seconds."))
        notice = QHBoxLayout()
        notice.addWidget(self._notice_label, 1)
        notice.addWidget(self.btn_reconnect)
        outer.addLayout(notice)
        self.hide_reconnect()

        self._chain_path = None
        self._chain_key = None
        self._meta_parts: dict[str, str] = {}
        self._connected: bool | None = None
        self._flag_pix = None
        self.set_connected(False)

    # ── helpers ──────────────────────────────────────────────────────────

    def _build_stat_fig(
        self, layout: QHBoxLayout, label_text: str, what: str, example: str,
    ) -> tuple[QLabel, QLabel]:
        col = QVBoxLayout()
        col.setSpacing(2)
        col.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(label_text)
        lbl.setObjectName("Muted")
        lbl.setAlignment(Qt.AlignRight)
        val = QLabel("—")
        val.setAlignment(Qt.AlignRight)
        col.addWidget(lbl)
        col.addWidget(val)
        layout.addLayout(col)
        set_help(lbl, what, example)
        set_help(val, what, example)
        return lbl, val

    def set_serverless(self, on: bool) -> None:
        # Restoring the saved state is not a user toggle: no signal.
        blocker = QSignalBlocker(self.btn_serverless)
        self.btn_serverless.setChecked(on)
        del blocker

    def set_warp(self, on: bool, working: bool = False) -> None:
        """The button as saved, without a signal; dim while the account is made."""
        blocker = QSignalBlocker(self.btn_warp)
        self.btn_warp.setChecked(on)
        del blocker
        self.btn_warp.setEnabled(not working)

    def _build_more_button(self) -> QToolButton:
        more = IconButton("ellipsis", tr("More connection actions"))
        set_help(more,
                 tr("Extra tools for when the connection misbehaves."),
                 tr("The internet feels stuck after a crash? Open this and restore the network."))
        more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(more)
        restore = menu.addAction(tr("Restore network"), self.restoreNetworkRequested.emit)
        set_help(restore,
                 tr("Undoes the tunnel's changes to your routes, DNS and hotspot "
                    "sharing so the internet works normally again."),
                 tr("Closed the app badly and now no site loads? Try this first."))
        self.act_serverless_only = menu.addAction(tr("Connect with Serverless only"),
                                                  self.serverlessOnlyRequested.emit)
        set_help(
            self.act_serverless_only,
            tr("Connects with no server: sites are reached straight from your network, "
               "with the filter's name and DNS checks dodged. Your IP stays Iranian."))
        menu.addSeparator()
        self.act_fix = menu.addAction(tr("Fix it for me"), self.fixRequested.emit)
        self.act_slow = menu.addAction(tr("Why am I slow?"), self.slowRequested.emit)
        menu.setToolTipsVisible(True)
        more.setMenu(menu)
        return more

    # ── resizeEvent: narrow/wide swap + meta elide ───────────────────────

    def showEvent(self, event) -> None:  # noqa: N802 – Qt convention
        super().showEvent(event)
        self._elide_meta()
        self._elide_notice()

    def resizeEvent(self, event) -> None:  # noqa: N802 – Qt convention
        super().resizeEvent(event)
        narrow = self.width() < _NARROW_THRESHOLD
        if narrow != self._narrow:
            self._narrow = narrow
            self._place_stats(narrow)
            self._compact_serverless(narrow)
            # The labels are cut to the widths they have after the move.
            self.layout().activate()
        self._elide_meta()
        self._elide_notice()

    def _compact_serverless(self, narrow: bool) -> None:
        # The label does not fit next to Disconnect in a narrow window with
        # wider (Linux) fonts; the icon keeps the button, the help keeps the name.
        self.btn_serverless.setAccessibleName(tr("Serverless"))
        self.btn_serverless.setText("" if narrow else tr("Serverless"))
        self.btn_serverless.setIcon(icon("anti-filter", TEXT, 16) if narrow else QIcon())

    def _place_stats(self, narrow: bool) -> None:
        if narrow:
            # No room for it beside Disconnect: it shares the stats' own row.
            self._actions.removeWidget(self.btn_warp)
            self._row3.addWidget(self.btn_warp, 0, Qt.AlignLeading | Qt.AlignBottom)
            self._row2.removeWidget(self._stats_box)
            self._row3.addWidget(self._stats_box, 0, Qt.AlignRight)
        else:
            self._row3.removeWidget(self.btn_warp)
            self._actions.insertWidget(self._actions.indexOf(self.btn_more), self.btn_warp)
            self._row3.removeWidget(self._stats_box)
            self._row2.addWidget(self._stats_box)
        self._stats_box.show()

    def _elide_meta(self) -> None:
        _elide_to_fit(self._meta, self._meta_full, Qt.ElideMiddle)

    def _elide_notice(self) -> None:
        _elide_to_fit(self._notice_label, self._notice_full, Qt.ElideRight)

    # ── public API (StatusCard-compatible) ───────────────────────────────

    def set(self, key: str, value: str) -> None:
        text = (value or "").strip()
        # Callers pass "—" for "unknown"; joined with " · " that read as
        # "— · —", so an unknown part is simply left out of the meta line.
        if text == "—":
            text = ""
        if key == "throughput":
            self._set_stat(self._down_up_col[1], text)
        elif key == "used":
            self._set_stat(self._session_col[1], text)
        elif key == "endpoint":
            self._set_meta("relay", text)
        elif key == "protocol":
            self._set_meta("protocol", text)
        elif key == "delay":
            self._set_meta("delay", text)
        elif key == "iface":
            # Only the interface name: the TUN index ("12") used to overwrite
            # it in the same slot and meant nothing to the user.
            self._set_meta("iface", text)

    @staticmethod
    def _set_stat(label: QLabel, text: str) -> None:
        # The status tick rewrites these every 2 s with the same figures;
        # an unchanged setText still schedules a repaint, so skip it.
        new = ltr(text) if text else "—"
        if label.text() != new:
            label.setText(new)

    def _set_meta(self, slot: str, text: str) -> None:
        want = (text if slot == "country" else ltr(text)) if text else None
        if self._meta_parts.get(slot) == want:
            return
        if want:
            # The country is a word in the UI language: isolating it as LTR
            # would pin the whole line to the left edge in Persian, away from
            # the flag that leads it.
            self._meta_parts[slot] = want
        else:
            self._meta_parts.pop(slot, None)
        ordered = sorted(self._meta_parts, key=lambda k: _META_ORDER.index(k)
                         if k in _META_ORDER else len(_META_ORDER))
        self._meta_full = " · ".join(self._meta_parts[k] for k in ordered)
        self._elide_meta()

    def set_exit(self, code: str | None) -> None:
        """The country traffic leaves from: its flag and name lead the meta."""
        code = geo_exit.normalize(code)
        pix = flag_pixmap(code)
        # flag_pixmap caches per key, so identity tells a real change from
        # the status tick re-setting the same flag every 2 s.
        if pix is not self._flag_pix:
            self._flag_pix = pix
            self._flag.setVisible(pix is not None)
            if pix is not None:
                self._flag.setPixmap(pix)
        self._set_meta("country", geo_exit.country_name(code, current()) if pix else "")

    def set_chain(self, plan, results=None):
        if plan:
            self._set_meta('relay', '')
        key = (plan, repr(results))
        if key == self._chain_key:
            return
        self._chain_key = key
        if self._chain_path is not None:
            self.layout().removeWidget(self._chain_path)
            self._chain_path.deleteLater()
            self._chain_path = None
        if plan:
            from .pages.chains_page import ChainPath
            self._chain_path = ChainPath(plan.profiles, results, compact=True)
            self.layout().insertWidget(1, self._chain_path)
            self._set_meta('relay', '')

    def set_trouble(self, on: bool) -> None:
        if self.btn_fix.isHidden() == on:
            self.btn_fix.setVisible(on)

    def set_place_line(self, text: str) -> None:
        self.place_line.setText(text)
        self.place_line.setVisible(bool(text))

    def set_timer(self, text: str) -> None:
        if self._timer_pill.text() != text:
            self._timer_pill.setText(text)
        if self._timer_pill.isVisible() != bool(text):
            self._timer_pill.setVisible(bool(text))

    def set_connected(self, connected: bool) -> None:
        if connected == self._connected:
            return
        self._connected = connected
        self._state.setText(tr("Connected") if connected else tr("Disconnected"))
        color = OK if connected else MUTED
        bg = "rgba(48,209,88,.14)" if connected else "rgba(152,152,157,.12)"
        self._tile.setStyleSheet(
            f"background:{bg}; border-radius:12px; color:{color};"
        )
        self._tile.setPixmap(icon("shield-check", color, 22).pixmap(22, 22))
        # Exactly one of Connect/Disconnect is visible, so the card never
        # offers an action that cannot apply to the current state.
        self.btn_connect.setVisible(not connected)
        self.btn_disconnect.setVisible(connected)
        self.act_serverless_only.setEnabled(not connected)
        if not connected:
            self.set_timer("")

    def show_reconnect(self, text: str) -> None:
        self._notice_given = text
        persian = any("\u0600" <= ch <= "\u06ff" for ch in text)
        self._notice_full = text if persian else ltr(text)
        _elide_to_fit(self._notice_label, self._notice_full, Qt.ElideRight)
        self._notice_label.setVisible(True)
        self.btn_reconnect.setVisible(True)

    def notice(self) -> str:
        """The notice on screen as it was given, "" without one."""
        return self._notice_given

    def hide_reconnect(self) -> None:
        self._notice_full = self._notice_given = ""
        self._notice_label.clear()
        self._notice_label.setToolTip("")
        self._notice_label.setVisible(False)
        self.btn_reconnect.setVisible(False)


def _elide_to_fit(label: QLabel, full: str, mode: Qt.TextElideMode) -> None:
    fm = label.fontMetrics()
    w = label.width()
    if w <= 0:
        if label.text() != full:
            label.setText(full)
        if label.toolTip():
            label.setToolTip("")
        return
    elided = fm.elidedText(full, mode, w)
    tip = full if elided != full else ""
    # Called on every resize and every status tick: unchanged text must not
    # schedule another repaint.
    if label.text() != elided:
        label.setText(elided)
    if label.toolTip() != tip:
        label.setToolTip(tip)


def status_tile_error(header: ConnectionHeader) -> None:
    """Paints the tile as an error state (e.g. a failed reconnect)."""
    from .theme import ERR

    header._tile.setStyleSheet(
        f"background:rgba(255,69,58,.14); border-radius:12px; color:{ERR};"
    )
    header._tile.setPixmap(icon("shield-check", ERR, 22).pixmap(22, 22))
