"""Sidebar for the macOS-style sidebar window (Direction A)."""
from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..core.alerts import human_bytes
from ..i18n import ltr, tr
from .help import set_help
from .icons import icon
from .mac import SidebarItem, SidebarSection, Switch
from .theme import MUTED, SIDEBAR, SIDEBAR_EDGE


class PlaceholderSubscriptionList(QWidget):
    """Minimal subscription list shown under the Subscriptions section."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 4, 8, 8)
        self._layout.setSpacing(5)

    def set_subscriptions(self, subs: list) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for sub in subs:
            name = sub.name or "Unnamed"
            remaining = sub.usage.remaining if sub.usage.total else 0
            row = QWidget(self)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(10)
            lbl = QLabel(name)
            lbl.setObjectName("GroupRowLabel" if sub.enabled else "Muted")
            rl.addWidget(lbl, 1)
            if sub.enabled and remaining > 0:
                left_lbl = QLabel(ltr("{amount} left", amount=human_bytes(remaining)))
                left_lbl.setObjectName("GroupRowFootnote")
                left_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                rl.addWidget(left_lbl)
            elif not sub.enabled:
                off_lbl = QLabel(tr("off"))
                off_lbl.setObjectName("GroupRowFootnote")
                off_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                rl.addWidget(off_lbl)
            self._layout.addWidget(row)
        self._layout.addStretch(1)


class Sidebar(QFrame):
    """Full-height sidebar with navigation items, subscription list, and bottom actions."""

    # The page number the clicked item opens, NOT the item's own index: the
    # first item (Routes) opens the window's last page. See _add_nav().
    pageSelected = Signal(int)
    settingsRequested = Signal()
    hotspotToggled = Signal(bool)

    def __init__(self, traffic_lights: QWidget | None = None,
                 parent: QWidget | None = None,
                 pages: Sequence[int] | None = None) -> None:
        super().__init__(parent)
        # *pages*: the page number each nav item opens, in the order the items
        # are built. The window owns those numbers (main_window.PAGE_*), and
        # they are NOT the item indices -- Routes is the first item and the
        # last page. Left out, an item opens the page of its own index, which
        # is what every item did before Routes was added.
        self._pages: list[int] = list(pages) if pages else []
        self.setObjectName("Sidebar")
        self.setFixedWidth(212)
        # A selector keeps the edge line on the sidebar itself; an unscoped
        # rule gave every child label and row its own vertical line. In RTL
        # the sidebar sits on the right, so its edge faces left.
        edge = "border-left" if self.layoutDirection() == Qt.RightToLeft else "border-right"
        # The theme paints every plain QWidget in the window colour; inside the
        # sidebar that drew grey boxes behind the rows, so they stay clear.
        self.setStyleSheet(
            f"QFrame#Sidebar{{background:{SIDEBAR}; {edge}:1px solid {SIDEBAR_EDGE};}}"
            "QFrame#Sidebar QWidget{background:transparent;}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 16, 10, 12)
        outer.setSpacing(0)

        # ── traffic lights (frameless Win/Linux only) ──────────────────
        if traffic_lights is not None:
            # Kept at its natural width: stretched across the sidebar, the
            # three lights drifted ~40px apart instead of macOS's 8px.
            outer.addWidget(traffic_lights, 0, Qt.AlignLeading)
            outer.addSpacing(18)

        # ── nav items ──────────────────────────────────────────────────
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_items: list[SidebarItem] = []
        # The page number each item opens, in the same order as _nav_items.
        self._nav_pages: list[int] = []

        self.item_routes = self._add_nav(tr("Routes"), "routes")
        self.item_servers = self._add_nav(tr("Servers"), "servers")
        self.item_subs = self._add_nav(tr("Subscriptions"), "subscriptions")
        self.item_routing = self._add_nav(tr("Routing"), "routing")
        self.item_dns = self._add_nav(tr("DNS"), "dns")
        self.item_activity = self._add_nav(tr("Activity"), "activity")
        self.item_chains = self._add_nav(tr("Chains"), "chains")
        self.item_servers.setChecked(True)
        set_help(self.item_routes,
                 tr("Every line that leaves this computer: your tunnels, the "
                    "main server, what goes direct and what is blocked."),
                 tr("Want to know where your traffic goes? Look here first."))
        set_help(self.item_servers,
                 tr("Your list of servers: pick one, test how fast they are, and "
                    "connect."),
                 tr("Twenty servers and no idea which one? Start here."))
        set_help(self.item_subs,
                 tr("Links that keep your server list up to date by themselves."),
                 tr("Your provider adds new servers every month? A subscription "
                    "fetches them for you."))
        set_help(self.item_routing,
                 tr("Decide which sites go through the tunnel and which go "
                    "straight out."),
                 tr("Keep your local bank direct and everything else tunnelled."))
        set_help(self.item_dns,
                 tr("Choose who looks up website addresses for you."),
                 tr("Sites won't open but the connection is fine? A different DNS "
                    "can help."))
        set_help(self.item_chains,
                 tr("Put servers in a row so your traffic hops through each one."),
                 tr("A relay inside the country, then a server abroad."))
        set_help(self.item_activity,
                 tr("The live log, handy tools and diagnostics."),
                 tr("Something odd? Look here before asking anyone for help."))

        # ── subscriptions section ──────────────────────────────────────
        outer.addSpacing(4)
        self.section_subs = SidebarSection(tr("Subscriptions"))
        outer.addWidget(self.section_subs)

        self.sub_list_host: QWidget = PlaceholderSubscriptionList(self)
        outer.addWidget(self.sub_list_host, 1)

        # ── bottom: hotspot row + settings ─────────────────────────────
        outer.addSpacing(2)

        self._hotspot_row = QWidget(self)
        hr = QHBoxLayout(self._hotspot_row)
        hr.setContentsMargins(8, 6, 8, 6)
        hr.setSpacing(10)
        hotspot_icon = QLabel()
        hotspot_icon.setPixmap(icon("hotspot", MUTED).pixmap(16, 16))
        hr.addWidget(hotspot_icon)
        hotspot_label = QLabel(tr("Hotspot"))
        hotspot_label.setObjectName("GroupRowLabel")
        hr.addWidget(hotspot_label, 1)
        self.btn_gateway = Switch()
        self.btn_gateway.setAccessibleName(tr("Share via hotspot"))
        hotspot_what = tr(
            "Shares the tunnel with other devices through a Wi-Fi hotspot, so "
            "they need no setup. It starts when you connect; the name and "
            "password are in Settings.")
        hotspot_example = tr(
            "A friend's phone needs the tunnel? Let it join your laptop's hotspot.")
        set_help(self.btn_gateway, hotspot_what, hotspot_example)
        set_help(self._hotspot_row, hotspot_what, hotspot_example)
        self.btn_gateway.toggled.connect(self.hotspotToggled)
        hr.addWidget(self.btn_gateway)
        outer.addWidget(self._hotspot_row)

        self.hotspot_detail = QLabel("")
        self.hotspot_detail.setObjectName("GroupRowFootnote")
        self.hotspot_detail.setWordWrap(True)
        self.hotspot_detail.setVisible(False)
        outer.addWidget(self.hotspot_detail)

        outer.addSpacing(6)

        self._settings_row = QWidget(self)
        sr = QHBoxLayout(self._settings_row)
        sr.setContentsMargins(8, 6, 8, 6)
        sr.setSpacing(10)
        settings_icon = QLabel()
        settings_icon.setPixmap(icon("settings", MUTED).pixmap(16, 16))
        sr.addWidget(settings_icon)
        settings_label = QLabel(tr("Settings"))
        settings_label.setObjectName("GroupRowLabel")
        sr.addWidget(settings_label, 1)
        self._settings_row.mousePressEvent = lambda _: self.settingsRequested.emit()
        self._settings_row.setCursor(QCursor(Qt.PointingHandCursor))
        set_help(self._settings_row,
                 tr("Opens the settings: startup, local proxy, anti-filter tricks, "
                    "language and more."),
                 tr("Want sushTun to start with your computer? It's in there."))
        outer.addWidget(self._settings_row)

    # ── helpers ───────────────────────────────────────────────────────────

    def _add_nav(self, text: str, icon_name: str) -> SidebarItem:
        """One nav row, and the page it opens: the window's *pages* entry for
        this item when it gave a list, else the row's own index."""
        item = SidebarItem(text, icon_name, self)
        idx = len(self._nav_items)
        self._nav_group.addButton(item, idx)
        opens = self._pages[idx] if idx < len(self._pages) else idx
        self._nav_pages.append(opens)
        item.clicked.connect(lambda _c, i=opens: self.pageSelected.emit(i))
        self._nav_items.append(item)
        self.layout().addWidget(item)
        return item

    # ── public API ────────────────────────────────────────────────────────

    def set_subscription_count(self, count: int) -> None:
        self.item_subs.set_count(str(count) if count else None)

    def set_subscription_list(self, widget: QWidget) -> None:
        """Replace the placeholder (or any previous) list under Subscriptions."""
        old = self.sub_list_host
        lay = self.layout()
        idx = lay.indexOf(old)
        if idx >= 0:
            lay.removeWidget(old)
            old.hide()
            old.deleteLater()
            # Stretch 1, like the placeholder: the list takes the free space so
            # Hotspot and Settings stay pinned to the bottom.
            lay.insertWidget(idx, widget, 1)
        self.sub_list_host = widget

    def set_hotspot_state(self, on: bool, ssid: str = "",
                          password: str = "") -> None:
        self.btn_gateway.blockSignals(True)
        self.btn_gateway.setChecked(on)
        self.btn_gateway.blockSignals(False)
        if on and ssid:
            self.hotspot_detail.setText(
                tr("SSID: {ssid} · Password: {pwd}",
                   ssid=ssid, pwd=password))
            self.hotspot_detail.setVisible(True)
        else:
            self.hotspot_detail.setVisible(False)

    def set_hotspot_supported(self, supported: bool,
                              reason: str = "") -> None:
        self.btn_gateway.setEnabled(supported)
        if not supported and reason:
            self.btn_gateway.setToolTip(reason)

    def page_of_item(self, index: int) -> int:
        """The page number the item at *index* opens, or -1 past the end."""
        if 0 <= index < len(self._nav_pages):
            return self._nav_pages[index]
        return -1

    def set_current_page(self, page: int) -> None:
        """Tick the item that opens *page*. Takes a page number, not an item
        index: the two differ for the first item."""
        for index, opens in enumerate(self._nav_pages):
            if opens == page:
                self._nav_items[index].setChecked(True)
                return
