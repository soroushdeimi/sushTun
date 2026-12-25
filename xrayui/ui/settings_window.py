"""System Settings style settings window for sushTun.

Replaces the long scrolling SettingsDialog with a sidebar of topics and
a stacked widget of topic pages. All fields from SettingsDialog are
preserved. Staged edits: nothing is saved until Done is clicked.
"""
from __future__ import annotations

import copy
import ipaddress
import secrets
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core import autostart, coreopts, render, xraycheck
from ..core import backup as backup_mod
from ..core import exits as exits_mod
from ..core import forwards as forwards_mod
from ..core import geo as geo_mod
from ..core import hotspot as hotspot_mod
from ..core import hotspot_guard as hotspot_guard_mod
from ..core import places as places_mod
from ..core import settings as app_settings
from ..core import updates as updates_mod
from ..core.profiles import Profile
from ..i18n import ltr, tr
from .help import set_help
from .icons import icon
from .mac import InsetGroup, Switch
from .places_dialog import NewPlaceDialog, PlacesPage
from .security_page import SecurityPage
from .titlebar import TrafficLight, _LightGroup
from .workers import Worker

# Placeholder profile for validating candidate settings before saving
# (copied from dialogs.py to keep core/ Qt-free)
_SETTINGS_CHECK_PROFILE = Profile(
    name="settings check", protocol="vless", address="203.0.113.1", port=443,
    id="11111111-1111-1111-1111-111111111111", encryption="none",
    network="tcp", security="tls", sni="settings-check.invalid",
)

# Topic definitions: (key, label, icon_name, tile_color)
TOPICS = [
    ("general", "General", "settings", "#8e8e93"),
    ("anti-filter", "Anti-filter", "anti-filter", "#bf5af2"),
    ("local-proxy", "Local proxy", "servers", "#30d158"),
    ("geo-data", "Geo data", "routing", "#0a84ff"),
    ("hotspot", "Hotspot", "hotspot", "#34c759"),
    ("startup", "Startup", "arrow-up", "#ff9f0a"),
    ("places", "Places", "routes", "#32ade6"),
    ("security", "Security", "shield-check", "#ff375f"),
    ("exits", "Multi-exit port", "subscriptions", "#5e5ce6"),
    ("forwards", "Port forwarding", "activity", "#ff9f0a"),
    ("backup", "Backup", "archive", "#64d2ff"),
    ("language", "Language", "language", "#ff375f"),
]


def _topic_help(key: str) -> tuple[str, str]:
    """What a settings topic holds and one reason to visit it. Built on call,
    not at import, so the language chosen at startup applies."""
    if key == "general":
        return (tr("Everyday basics: how delays are measured, the log level and "
                   "update checks."),
                tr("Check here whether a newer version is out."))
    if key == "anti-filter":
        return (tr("Tricks that make your traffic harder for filters to spot or "
                   "slow down."),
                tr("Connected but nothing loads? Start here."))
    if key == "local-proxy":
        return (tr("The proxy port other programs can use, and whether other devices "
                   "may share it."),
                tr("Let your phone borrow the tunnel."))
    if key == "geo-data":
        return (tr("The country and website lists that routing relies on, and how "
                   "they stay fresh."),
                tr("A site is routed wrongly? Update these lists."))
    if key == "hotspot":
        return (tr("The name and password of the Wi-Fi hotspot that shares the tunnel."),
                tr("Pick a name your guests will recognise."))
    if key == "startup":
        if sys.platform == "darwin":
            return (tr("What happens when you turn on your computer."),
                    tr("Have sushTun waiting in the menu bar before you open a browser."))
        return (tr("What happens when you turn on your computer."),
                tr("Have sushTun waiting in the tray before you open a browser."))
    if key == "places":
        return (tr("What should happen on each network you use."),
                tr("A cafe connects by itself, home stays as it is."))
    if key == "security":
        return (tr("Keep your real IP away from AI sites: the kill switch, strict "
                   "mode, the leak check and the OS firewall."),
                tr("Worried your real IP is leaking? Start here."))
    if key == "exits":
        return (tr("One local port where each username leaves through a different "
                   "server."),
                tr("Two browsers, two countries, at the same time."))
    if key == "forwards":
        return (tr("Local ports that always lead to one fixed address."),
                tr("Reach your home server's SSH from anywhere."))
    if key == "backup":
        return (tr("Save your servers and settings to a file, or load them back."),
                tr("Moving to a new computer? Start here."))
    return (tr("The language of the app."),
            tr("Prefer to read it in فارسی? Change it here."))


class _IconTile(QWidget):
    """A 22px rounded-square coloured tile with a centered icon."""

    def __init__(self, icon_name: str, color: str, parent=None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._color = color
        self.setFixedSize(22, 22)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # Colored background
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._color))
        p.drawRoundedRect(0, 0, 22, 22, 6, 6)
        # White icon centered
        pix = icon(self._icon_name, "#ffffff", 13).pixmap(13, 13)
        x = (22 - 13) // 2
        y = (22 - 13) // 2
        p.drawPixmap(x, y, pix)


class SettingsSidebarItem(QPushButton):
    """A sidebar navigation button with coloured icon tile + text."""

    def __init__(self, text: str, icon_name: str, tile_color: str, parent=None) -> None:
        super().__init__(parent)
        self.setText(text)
        self._icon_name = icon_name
        self._tile_color = tile_color
        # A real child widget, positioned in resizeEvent -- re-rendering its
        # paint via QWidget.render() is not supported in PySide6.
        self._icon_tile = _IconTile(icon_name, tile_color, self)
        self._icon_tile.show()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(text)
        self.setToolTip(text)
        self.setFixedHeight(28)
        # Layout: tile (22px) + gap (8px) + text
        self._tile_x = 8
        self._text_x = 8 + 22 + 8

    def sizeHint(self):
        from PySide6.QtCore import QSize
        fm = QFontMetrics(self.font())
        text_w = fm.horizontalAdvance(self.text())
        return QSize(self._text_x + text_w + 12, 28)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w, h = self.width(), self.height()
        rtl = self.layoutDirection() == Qt.RightToLeft
        tile_x = w - 8 - 22 if rtl else 8
        self._icon_tile.move(tile_x, max((h - 22) // 2, 0))

    def visible_text(self) -> str:
        """The text as paintEvent will draw it (possibly elided)."""
        fm = QFontMetrics(self.font())
        if self.layoutDirection() == Qt.RightToLeft:
            avail = max(self._icon_tile.x() - 8 - 12, 0)
        else:
            avail = max(self.width() - self._text_x - 12, 0)
        return fm.elidedText(self.text(), Qt.ElideRight, avail)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # Background on hover/checked
        if self.isChecked() and self.isEnabled():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(0, 0, w, h, 6, 6)
        elif self.underMouse() and self.isEnabled():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 15))
            p.drawRoundedRect(0, 0, w, h, 6, 6)

        # Text
        fm = QFontMetrics(self.font())
        rtl = self.layoutDirection() == Qt.RightToLeft
        text_color = QColor("#ffffff") if self.isChecked() else QColor("#dcdce0")
        if rtl:
            # The tile sits on the right; the text runs from 12px after the
            # left edge up to 8px before the tile, right-aligned.
            right = self._icon_tile.x() - 8
            avail = max(right - 12, 0)
            elided = fm.elidedText(self.text(), Qt.ElideRight, avail)
            p.setPen(text_color)
            p.drawText(right - avail, 0, avail, h,
                       Qt.AlignRight | Qt.AlignVCenter, elided)
        else:
            text_x = self._text_x
            avail = w - text_x - 12
            elided = fm.elidedText(self.text(), Qt.ElideRight, max(avail, 0))
            p.setPen(text_color)
            p.drawText(text_x, 0, avail, h, Qt.AlignLeft | Qt.AlignVCenter, elided)
        p.end()


class _GeneralPage(QWidget):
    """General settings: ping target, throughput sample, log level, MTU, check updates."""

    # The main window owns installing an update, so a found release is handed
    # up rather than acted on here.
    updateAvailable = Signal(object)
    tourRequested = Signal()

    # The kill switch moved to the Security page; this accessor keeps the old
    # location working for anything that still reaches it here.
    @property
    def killswitch(self):
        return self._security_page.killswitch

    def __init__(self, settings: dict, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._check_worker = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("General"))
        title.setObjectName("H1")
        layout.addWidget(title)

        group = InsetGroup(self)

        self.ping_target = QLineEdit(str(self._settings.get("ping_target", "1.1.1.1")))
        self.ping_target.setLayoutDirection(Qt.LeftToRight)
        group.add_row(tr("Ping target"), self.ping_target)
        set_help(self.ping_target,
                 tr("The address the Ping tool contacts to check that the internet "
                    "itself is reachable."),
                 tr("Prefer something close to home? Put your ISP's address here."))

        self.delay_mode = QComboBox()
        self.delay_mode.addItem(tr("Round trip (like v2rayN)"), "warm")
        self.delay_mode.addItem(tr("First connection"), "cold")
        mode = (self._settings.get("speedtest") or {}).get("mode", "warm")
        self.delay_mode.setCurrentIndex(max(0, self.delay_mode.findData(mode)))
        group.add_row(tr("Delay test"), self.delay_mode)
        set_help(self.delay_mode,
                 tr("Round trip times a second request on the connection the first one "
                    "opened, which is what v2rayN shows. First connection includes the "
                    "time to set the connection up, so the numbers are higher."),
                 tr("Comparing your numbers with v2rayN? Keep Round trip."))

        self.sample_seconds = QSpinBox()
        self.sample_seconds.setRange(1, 60)
        self.sample_seconds.setValue(int(self._settings.get("sample_seconds", 5)))
        group.add_row(tr("Throughput sample (s)"), self.sample_seconds)
        set_help(self.sample_seconds,
                 tr("How many seconds the Throughput and Baseline tools watch the "
                    "tunnel before reporting."),
                 tr("A bursty connection? A longer sample gives a steadier number."))

        self.tun_mtu = QSpinBox()
        self.tun_mtu.setRange(576, 9000)
        self.tun_mtu.setValue(int(self._settings.get("tun_mtu", 1420)))
        group.add_row(tr("Tunnel MTU"), self.tun_mtu)
        set_help(self.tun_mtu,
                 tr("MTU is the largest packet the tunnel sends. A lower value leaves "
                    "room for the extra wrapping a tunnel adds; 1420 works almost "
                    "everywhere."),
                 tr("Small pages load but big ones stall? Try 1380."))

        self.log_level = QComboBox()
        self.log_level.addItems(app_settings.LOG_LEVELS)
        current = str(self._settings.get("log_level", "warning"))
        if current in app_settings.LOG_LEVELS:
            self.log_level.setCurrentText(current)
        group.add_row(tr("Xray log level"), self.log_level)
        set_help(self.log_level,
                 tr("How much detail Xray writes to the log. Warning stays quiet; "
                    "debug is very chatty."),
                 tr("Chasing a problem? Raise it for a while, then put it back."))

        self.check_updates = Switch()
        self.check_updates.setChecked(bool((self._settings.get("updates") or {}).get("check", True)))
        group.add_row(tr("Check for updates"), self.check_updates)
        set_help(self.check_updates,
                 tr("Looks for a new sushTun version now and then, and lets you know "
                    "when there is one."),
                 tr("Never miss the fix for last week's annoying bug."))

        # The version and a way to check right now, next to the switch that
        # decides whether sushTun checks on its own: someone who has just
        # heard about a release should not have to wait a day for it.
        self.btn_check_now = QPushButton(tr("Check now"))
        self.btn_check_now.clicked.connect(self._check_now)
        self.update_status = QLabel("")
        self.update_status.setObjectName("Muted")
        self.update_status.setWordWrap(True)
        version_row = QWidget()
        vr = QHBoxLayout(version_row)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(8)
        vr.addWidget(self.update_status, 1)
        vr.addWidget(self.btn_check_now)
        group.add_row(tr("Version {version}", version=ltr(__version__)), version_row)
        set_help(self.btn_check_now,
                 tr("Looks for a new version right now."),
                 tr("Just heard about a release? Don't wait, check."))
        set_help(version_row,
                 tr("The version you are running, and a button to check for a newer one."),
                 tr("Handy to mention when you report a problem."))

        self.btn_tour = QPushButton(tr("Show the tour again"))
        self.btn_tour.clicked.connect(self._request_tour)
        group.add_row(tr("Welcome tour"), self.btn_tour)
        set_help(self.btn_tour,
                 tr("Replays the short walk through the app that you saw on first "
                    "launch. It starts when you close Settings."),
                 tr("Showing sushTun to a friend? Replay it for them."))

        layout.addWidget(group)
        layout.addStretch(1)

    def _request_tour(self) -> None:
        self.btn_tour.setEnabled(False)
        self.btn_tour.setText(tr("Starts when you close Settings"))
        self.tourRequested.emit()

    def _check_now(self) -> None:
        self.btn_check_now.setEnabled(False)
        self.update_status.setText(tr("Checking…"))
        worker = Worker(updates_mod.latest_release)
        worker.signals.finished.connect(self._on_checked)
        worker.signals.error.connect(self._check_failed)
        self._check_worker = worker  # QRunnable is not kept alive by the pool
        QThreadPool.globalInstance().start(worker)

    # Methods, not lambdas: Qt drops these with the window, so a late answer
    # never touches a deleted button.
    def _check_failed(self, _message) -> None:
        self._on_checked(None)

    def _on_checked(self, release) -> None:
        self._check_worker = None
        self.btn_check_now.setEnabled(True)
        if release is None:
            self.update_status.setText(tr("Could not reach GitHub."))
            return
        if not updates_mod.is_newer(release.tag, __version__):
            self.update_status.setText(tr("You're up to date."))
            return
        self.update_status.setText(
            tr("sushTun {tag} is available", tag=ltr(release.tag)))
        self.updateAvailable.emit(release)

    def collect(self) -> dict:
        return {
            "ping_target": self.ping_target.text().strip() or "1.1.1.1",
            "sample_seconds": self.sample_seconds.value(),
            "tun_mtu": self.tun_mtu.value(),
            "log_level": self.log_level.currentText(),
            "updates": {"check": self.check_updates.isChecked()},
            "speedtest": {**(self._settings.get("speedtest") or {}),
                          "mode": self.delay_mode.currentData()},
        }

    def apply_to(self, target: dict) -> None:
        target.update(self.collect())


class _AntiFilterPage(QWidget):
    """Anti-filter: TLS fragment + multiplexing settings."""

    def __init__(self, core_cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self._core_cfg = core_cfg
        frag_cfg = core_cfg.get("fragment") or {}
        mux_cfg = core_cfg.get("mux") or {}
        self._frag_cfg = frag_cfg
        self._mux_cfg = mux_cfg
        self._sockopt_cfg = core_cfg.get("sockopt") or {}
        self._noise_cfg = core_cfg.get("udp_noise") or {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("Anti-filter"))
        title.setObjectName("H1")
        layout.addWidget(title)

        # TLS Fragment section
        frag_group = InsetGroup(self)
        self.frag_enabled = Switch()
        self.frag_enabled.setChecked(bool(self._frag_cfg.get("enabled")))
        frag_group.add_row(
            tr("Split the TLS handshake"),
            self.frag_enabled,
            tr("Try this if servers connect but sites won't load.")
        )
        set_help(self.frag_enabled,
                 tr("Cuts the start of every secure (TLS) connection into small "
                    "pieces so filters can't recognise it. Works with TLS and Reality "
                    "servers over TCP."),
                 tr("Servers connect but pages won't load? Try this first."))

        self.frag_packets = QLineEdit(str(self._frag_cfg.get("packets") or "tlshello"))
        self.frag_packets.setLayoutDirection(Qt.LeftToRight)
        frag_group.add_row(tr("Packets"), self.frag_packets)
        set_help(self.frag_packets,
                 tr("Which packets to cut up: tlshello is the secure handshake's "
                    "opening message, or a range like 1-3 for the first few packets."),
                 tr("The default tlshello is right for nearly everyone."))

        self.frag_length = QLineEdit(str(self._frag_cfg.get("length") or "100-200"))
        self.frag_length.setLayoutDirection(Qt.LeftToRight)
        frag_group.add_row(tr("Length"), self.frag_length)
        set_help(self.frag_length,
                 tr("How big each piece is, in bytes. A range such as 100-200 picks a "
                    "random size each time."),
                 tr("Still blocked? Try smaller pieces, like 10-30."))

        self.frag_interval = QLineEdit(str(self._frag_cfg.get("interval") or "10-20"))
        self.frag_interval.setLayoutDirection(Qt.LeftToRight)
        frag_group.add_row(tr("Interval"), self.frag_interval)
        set_help(self.frag_interval,
                 tr("The pause between pieces, in milliseconds. A range such as 10-20 "
                    "picks a random pause each time."),
                 tr("Too slow to connect? Shorten the pause."))

        self.frag_max_split = QSpinBox()
        self.frag_max_split.setRange(0, 10000)
        self.frag_max_split.setValue(int(self._frag_cfg.get("max_split") or 0))
        frag_group.add_row(tr("Max split"), self.frag_max_split)
        set_help(self.frag_max_split,
                 tr("The most pieces one message may be cut into. 0 means no limit."),
                 tr("Leave it at 0 unless a guide gives you a number."))

        layout.addWidget(frag_group)

        # Divider + footnote
        footnote = QLabel(tr(
            "Applies to TLS and Reality servers over TCP. The speed test uses it too, "
            "so servers that only work with it don't show as failed."
        ))
        footnote.setObjectName("Muted")
        footnote.setWordWrap(True)
        layout.addWidget(footnote)

        # Multiplexing section
        mux_group = InsetGroup(self)
        self.mux_enabled = Switch()
        self.mux_enabled.setChecked(bool(self._mux_cfg.get("enabled")))
        mux_group.add_row(tr("Multiplexing"), self.mux_enabled)
        set_help(self.mux_enabled,
                 tr("Carries many connections inside one connection to the server, "
                    "which saves set-up time. It is skipped for servers that use a "
                    "flow such as Vision, and for xhttp servers, which already do "
                    "this themselves."),
                 tr("Pages with dozens of small files can open noticeably faster."))

        self.mux_concurrency = QSpinBox()
        self.mux_concurrency.setRange(1, 1024)
        self.mux_concurrency.setValue(int(self._mux_cfg.get("concurrency") or 8))
        mux_group.add_row(tr("Concurrency"), self.mux_concurrency)
        set_help(self.mux_concurrency,
                 tr("How many connections may share one tunnel connection."),
                 tr("Lower it if one slow download holds everything else up."))

        self.mux_xudp_concurrency = QSpinBox()
        self.mux_xudp_concurrency.setRange(1, 1024)
        self.mux_xudp_concurrency.setValue(int(self._mux_cfg.get("xudp_concurrency") or 16))
        mux_group.add_row(tr("XUDP concurrency"), self.mux_xudp_concurrency)
        set_help(self.mux_xudp_concurrency,
                 tr("The same idea for UDP traffic, such as calls and games: how "
                    "many UDP sessions share one connection."),
                 tr("Voice calls stutter? Try a smaller number."))

        self.mux_xudp_udp443 = QComboBox()
        self.mux_xudp_udp443.addItems(list(coreopts.XUDP_UDP443_CHOICES))
        current_udp443 = str(self._mux_cfg.get("xudp_proxy_udp443") or "reject")
        if current_udp443 in coreopts.XUDP_UDP443_CHOICES:
            self.mux_xudp_udp443.setCurrentText(current_udp443)
        mux_group.add_row(tr("XUDP UDP443"), self.mux_xudp_udp443)
        set_help(self.mux_xudp_udp443,
                 tr("What to do with UDP traffic on port 443 (QUIC, used by HTTP/3): "
                    "reject it so apps fall back to normal TCP, allow it, or skip "
                    "the multiplexing for it."),
                 tr("Browsers retry over TCP when it is rejected, which is usually the "
                    "smoothest."))

        layout.addWidget(mux_group)

        # TCP tuning for the connection to the server
        tcp_group = InsetGroup(self)
        self.tcp_fast_open = Switch()
        self.tcp_fast_open.setChecked(self._sockopt_cfg.get("tcp_fast_open") is True)
        tcp_group.add_row(tr("TCP Fast Open"), self.tcp_fast_open,
                          tr("Saves a round trip when opening connections."))
        set_help(self.tcp_fast_open,
                 tr("Lets the first data travel with the connection request, saving "
                    "one back-and-forth when connecting to the server."),
                 tr("Shaves a little off the wait for every new page."))
        self.tcp_mptcp = Switch()
        self.tcp_mptcp.setChecked(self._sockopt_cfg.get("tcp_mptcp") is True)
        tcp_group.add_row(tr("Multipath TCP"), self.tcp_mptcp,
                          tr("Falls back to normal TCP if the system can't use it."))
        set_help(self.tcp_mptcp,
                 tr("Lets one connection use several network paths at once, such as "
                    "Wi-Fi and cable, when your system and the server both support it."),
                 tr("Wi-Fi and a cable both up? If one drops, the connection carries on."))
        # Only algorithms this kernel has: an unavailable one fails every dial.
        self.tcp_congestion = QComboBox()
        self.tcp_congestion.addItem(tr("System default"), "")
        for name in coreopts.available_tcp_congestion():
            self.tcp_congestion.addItem(name, name)
        index = self.tcp_congestion.findData(str(self._sockopt_cfg.get("tcp_congestion") or ""))
        self.tcp_congestion.setCurrentIndex(max(index, 0))
        # Windows and macOS ignore the setting, so don't offer it there.
        if self.tcp_congestion.count() > 1:
            tcp_group.add_row(tr("Congestion control"), self.tcp_congestion)
            set_help(self.tcp_congestion,
                     tr("The method your system uses to decide how fast to send data "
                        "on the link to the server. System default is the safe choice."),
                     tr("On a long, lossy link, bbr can help keep speeds up."))
        layout.addWidget(tcp_group)

        # UDP noise before a Hysteria2 handshake
        noise_group = InsetGroup(self)
        self.noise_enabled = Switch()
        self.noise_enabled.setChecked(self._noise_cfg.get("enabled") is True)
        noise_group.add_row(tr("UDP noise"), self.noise_enabled,
                            tr("Sends a few random packets before connecting. "
                               "Hysteria2 servers only."))
        self.noise_length = QLineEdit(str(self._noise_cfg.get("length") or "10-20"))
        self.noise_length.setLayoutDirection(Qt.LeftToRight)
        set_help(self.noise_enabled,
                 tr("Sends a few random packets before a Hysteria2 connection starts, "
                    "to blur its first moments. Other server types ignore it."),
                 tr("A Hysteria2 server that gets blocked at the first packet? Try it."))
        noise_group.add_row(tr("Packet size"), self.noise_length)
        set_help(self.noise_length,
                 tr("How big each random packet is, in bytes. A range such as 10-20 "
                    "picks a random size each time."),
                 tr("Leave it alone unless a guide suggests a value."))
        self.noise_delay = QLineEdit(str(self._noise_cfg.get("delay") or "10-16"))
        self.noise_delay.setLayoutDirection(Qt.LeftToRight)
        noise_group.add_row(tr("Delay (ms)"), self.noise_delay)
        set_help(self.noise_delay,
                 tr("The pause after each random packet, in milliseconds. A range "
                    "such as 10-16 picks a random pause each time."),
                 tr("Longer pauses make the connection slower to start."))
        layout.addWidget(noise_group)
        layout.addStretch(1)

    def collect(self) -> dict:
        return {
            "fragment": {
                "enabled": self.frag_enabled.isChecked(),
                "packets": self.frag_packets.text().strip() or "tlshello",
                "length": self.frag_length.text().strip() or "100-200",
                "interval": self.frag_interval.text().strip() or "10-20",
                "max_split": self.frag_max_split.value(),
            },
            "mux": {
                "enabled": self.mux_enabled.isChecked(),
                "concurrency": self.mux_concurrency.value(),
                "xudp_concurrency": self.mux_xudp_concurrency.value(),
                "xudp_proxy_udp443": self.mux_xudp_udp443.currentText(),
            },
            "sockopt": {
                "tcp_fast_open": self.tcp_fast_open.isChecked(),
                "tcp_mptcp": self.tcp_mptcp.isChecked(),
                "tcp_congestion": self.tcp_congestion.currentData() or "",
            },
            "udp_noise": {
                "enabled": self.noise_enabled.isChecked(),
                "length": self.noise_length.text().strip() or "10-20",
                "delay": self.noise_delay.text().strip() or "10-16",
            },
        }

    def problem(self) -> str | None:
        """Why Done is refused: a typed value the connection would quietly
        replace with the default."""
        bad = coreopts.invalid_anti_filter(self.collect())
        if bad is None:
            return None
        name = {"packets": tr("Packets"), "length": tr("Length"),
                "interval": tr("Interval"), "noise length": tr("Packet size"),
                "noise delay": tr("Delay (ms)")}[bad]
        return tr("Anti-filter: \"{field}\" takes a number or a range like 10-20.",
                  field=name) if bad != "packets" else tr(
            "Anti-filter: \"Packets\" is tlshello or a range like 1-3.")

    def apply_to(self, target: dict) -> None:
        target["fragment"] = self.collect()["fragment"]
        target["mux"] = self.collect()["mux"]
        target["sockopt"] = self.collect()["sockopt"]
        target["udp_noise"] = self.collect()["udp_noise"]


class _ExitsPage(QWidget):
    """Multi-exit port: one local SOCKS port, the username picks the server.

    Off by default; see core/exits.py for what gets rendered and why any bad
    value only switches the feature off for that connection."""

    def __init__(self, exits_cfg: dict, core_cfg: dict, dns_cfg: dict,
                 profiles: list[Profile], parent=None) -> None:
        super().__init__(parent)
        self._exits_cfg = exits_cfg
        self._core_cfg = core_cfg
        self._remote_dns = bool(dns_cfg.get("remote_via_tunnel"))
        self._profiles = {p.uid: p for p in profiles}
        self._rows: list[tuple[QWidget, QLineEdit, QComboBox]] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        title = QLabel(tr("Multi-exit port"))
        title.setObjectName("H1")
        layout.addWidget(title)

        cfg = self._exits_cfg
        group = InsetGroup(self)
        self.enabled = Switch()
        self.enabled.setChecked(cfg.get("enabled") is True)
        group.add_row(tr("Multi-exit port"), self.enabled,
                      tr("One local SOCKS port where the username picks the server."))
        set_help(self.enabled,
                 tr("Opens one local port where the username you log in with decides "
                    "which of your servers the connection leaves from."),
                 tr("Browser A as \"germany\", browser B as \"japan\": two countries "
                    "at the same time."))
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        port = cfg.get("port")
        self.port.setValue(port if isinstance(port, int) and 1024 <= port <= 65535 else 10809)
        group.add_row(tr("Port"), self.port)
        set_help(self.port,
                 tr("The local port apps connect to for the multi-exit proxy."),
                 tr("Pick a free one above 1024 if the default is already taken."))
        # A password is required (the username only means something with auth),
        # so there is always one to show.
        self.password = QLineEdit(str(cfg.get("password") or "") or secrets.token_urlsafe(9))
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setLayoutDirection(Qt.LeftToRight)
        self.btn_show = QPushButton(tr("Show"))
        self.btn_show.setCheckable(True)
        self.btn_show.toggled.connect(lambda on: self.password.setEchoMode(
            QLineEdit.Normal if on else QLineEdit.Password))
        pw_row = QWidget()
        pw_layout = QHBoxLayout(pw_row)
        pw_layout.setContentsMargins(0, 0, 0, 0)
        pw_layout.addWidget(self.password, 1)
        pw_layout.addWidget(self.btn_show)
        group.add_row(tr("Password"), pw_row)
        exit_pw_help = (
            tr("The password apps send along with their username. Required, "
               "because the username only means something with a login."),
            tr("Keep the generated one; you'll paste it into your apps anyway."))
        set_help(pw_row, *exit_pw_help)
        set_help(self.password, *exit_pw_help)
        set_help(self.btn_show,
                 tr("Shows or hides the password."),
                 tr("Peek at it, then hide it again."))
        layout.addWidget(group)

        # Made before the rows: adding a row updates it.
        self.dns_warning = QLabel(tr(
            "Some exits use a host name. With remote DNS through the tunnel, they can "
            "only be reached while the main server is up."))
        self.dns_warning.setObjectName("Muted")
        self.dns_warning.setWordWrap(True)
        self._rows_box = QVBoxLayout()
        layout.addLayout(self._rows_box)
        for item in cfg.get("items") or []:
            if isinstance(item, dict):
                self._add_row(str(item.get("user") or ""), item.get("profile_uid"))
        self.btn_add = QPushButton(tr("Add exit"))
        self.btn_add.clicked.connect(lambda: self._add_row("", None))
        set_help(self.btn_add,
                 tr("Adds a username and the server it should use."),
                 tr("Add \"germany\" and pick your Frankfurt server."))
        layout.addWidget(self.btn_add, 0, Qt.AlignLeading)

        hint = QLabel(tr("Use socks5://USERNAME:PASSWORD@127.0.0.1:PORT. TCP only."))
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(self.dns_warning)
        self._update_warning()
        layout.addStretch(1)

    def _add_row(self, user: str, uid: str | None) -> None:
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        name = QLineEdit(user)
        name.setPlaceholderText(tr("username"))
        name.setLayoutDirection(Qt.LeftToRight)
        server = QComboBox()
        for p in self._profiles.values():
            server.addItem(p.name or p.address, p.uid)
        if uid and uid not in self._profiles:
            server.addItem(tr("(missing server)"), uid)
        if uid:
            server.setCurrentIndex(max(server.findData(uid), 0))
        server.currentIndexChanged.connect(self._update_warning)
        set_help(name,
                 tr("The username apps log in with to use this exit."),
                 tr("Something short you will remember, like \"germany\"."))
        set_help(server,
                 tr("The server this username's connections leave from."),
                 tr("Frankfurt for \"germany\", Tokyo for \"japan\"."))
        remove = QPushButton()
        remove.setIcon(icon("close"))
        remove.setAccessibleName(tr("Remove exit"))
        set_help(remove,
                 tr("Deletes this username and its server choice."),
                 tr("Retire an exit you no longer use."))
        entry = (row, name, server)
        remove.clicked.connect(lambda: self._remove_row(entry))
        box.addWidget(name, 1)
        box.addWidget(server, 2)
        box.addWidget(remove)
        self._rows.append(entry)
        self._rows_box.addWidget(row)
        self._update_warning()

    def _remove_row(self, entry) -> None:
        self._rows.remove(entry)
        entry[0].setParent(None)
        self._update_warning()

    def _update_warning(self) -> None:
        def is_host(uid) -> bool:
            p = self._profiles.get(uid)
            if p is None:
                return False
            try:
                ipaddress.ip_address(p.address)
            except ValueError:
                return True
            return False
        self.dns_warning.setVisible(
            self._remote_dns and any(is_host(server.currentData()) for _r, _n, server in self._rows))

    def collect(self) -> dict:
        return {
            "enabled": self.enabled.isChecked(),
            "port": self.port.value(),
            "password": self.password.text(),
            "items": [{"user": name.text().strip(), "profile_uid": server.currentData()}
                      for _row, name, server in self._rows],
        }

    def problem(self) -> str | None:
        """Why these values can't be saved, or None. Only checked while on."""
        cfg = self.collect()
        if not cfg["enabled"]:
            return None
        why = exits_mod.port_problem(cfg["port"], self._core_cfg)
        if why is None and not cfg["password"]:
            why = "a password is required"
        if why is None:
            why = exits_mod.items_problem(cfg["items"], set(self._profiles))
        return tr("Multi-exit port: {why}", why=why) if why else None


# Example lines of the three protection lists, and what each of them blocks.
# Both are the user's own words for their own network, so they are written out
# here rather than guessed at in the core. The examples are addresses and ports:
# technical values, like every other placeholder in the app, so they are not
# translated -- only the explanation around them is.
_LIST_PLACEHOLDER = {
    "ranges": "192.168.1.0/24\n10.8.0.0/16",
    "ports": "25\n6881-6889/udp",
    "domains": "example.com\nstore.example.com",
}
_LIST_HELP = {
    "ranges": (
        tr("Address ranges no device on the hotspot may reach. A home router's own "
           "network, a printer's, a NAS: one range per line."),
        tr("192.168.1.0/24 keeps the guests out of your home network.")),
    "ports": (
        tr("Ports no device on the hotspot may reach, whatever the address. One per "
           "line: a single port (25) or a range (6881-6889), and /tcp or /udp when "
           "only one of them is meant."),
        tr("6881-6889/udp stops the torrent traffic.")),
    "domains": (
        tr("Site names no device on the hotspot may reach, one per line: the site "
           "and its subdomains. A device that looks names up over DNS through "
           "HTTPS (DoH) still gets around it."),
        tr("example.com blocks that site for every guest.")),
}


def _device_label(device: dict, named: dict[str, str]) -> str:
    """How one joined device is named on the page.

    A name the user gave a device outranks the name dnsmasq heard: the user
    named it, and a lease that lost its hostname would otherwise show a bare
    address for a phone they blocked as "Guest phone".
    """
    mac = str(device.get("mac") or "")
    name = named.get(mac) or str(device.get("name") or "")
    ip = str(device.get("ip") or "")
    if name and ip:
        return tr("{name} · {ip}", name=name, ip=ip)
    return name or ip or mac


class _HotspotPage(QWidget):
    """Hotspot: name, password, Wi-Fi options and what its devices may reach.

    Linux drives NetworkManager, so every option here is ours to set. Windows
    runs one Mobile Hotspot for the whole machine and the app rewrites its
    configuration through the same WinRT surface the Settings app uses --
    which covers the name, password, security and band, but has no notion of
    a hidden network or of keeping clients apart, so those two rows are Linux
    only.

    The protection section (core/hotspot_guard.py) is Linux only too: on
    Windows the Mobile Hotspot NATs its clients and it is unproven that
    Windows Firewall sees that traffic, so there the section is hidden and the
    one sentence below says why, rather than offering a switch that does
    nothing."""

    def __init__(self, gateway_cfg: dict, parent=None, connection=None) -> None:
        super().__init__(parent)
        self._gateway_cfg = gateway_cfg
        self._win = sys.platform == "win32"
        self._linux = sys.platform.startswith("linux")
        self._editable = self._win or self._linux
        # The connection whose hotspot this page is editing: a saved change is
        # applied to a running one, and "Yes" restarts it. None with no window.
        self._connection = connection
        # Windows: what its own Mobile hotspot uses (read in the background),
        # and whether the user changed anything on this page since.
        self._windows: dict | None = None
        self._edited: set[str] = set()
        self._read_worker = None
        self._workers: set = set()
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("Hotspot"))
        title.setObjectName("H1")
        layout.addWidget(title)

        cfg = self._gateway_cfg
        if self._win and cfg.get("apply_on_windows") is not True:
            # Until Windows answers, empty values mean keep its current settings.
            cfg = {}
        group = InsetGroup(self)
        self.ssid = QLineEdit(str(cfg.get("ssid") or ("" if self._win else "sushTun")))
        if self._win:
            # Empty means "leave the hotspot named the way Windows has it",
            # which beats showing a name the user never chose.
            self.ssid.setPlaceholderText(tr("Keep the name Windows already uses"))
        group.add_row(tr("Network name"), self.ssid)
        set_help(self.ssid,
                 tr("The Wi-Fi name other devices see when they look for the hotspot."),
                 tr("Something friendly like \"Living room\"."))

        self.password = QLineEdit(str(cfg.get("password") or ""))
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setLayoutDirection(Qt.LeftToRight)
        if self._win:
            self.password.setPlaceholderText(tr("Keep the password Windows already uses"))
        self.btn_show = QPushButton(tr("Show"))
        self.btn_show.setCheckable(True)
        self.btn_show.toggled.connect(lambda on: self.password.setEchoMode(
            QLineEdit.Normal if on else QLineEdit.Password))
        self.btn_new = QPushButton(tr("New"))
        set_help(self.btn_new,
                 tr("Makes a new random password. Devices already connected will "
                    "need the new one next time."),
                 tr("Someone you don't know joined? Change it."))
        self.btn_new.clicked.connect(
            lambda: self.password.setText(secrets.token_urlsafe(9)))
        pw_row = QWidget()
        pw_layout = QHBoxLayout(pw_row)
        pw_layout.setContentsMargins(0, 0, 0, 0)
        pw_layout.setSpacing(8)
        pw_layout.addWidget(self.password, 1)
        pw_layout.addWidget(self.btn_show)
        pw_layout.addWidget(self.btn_new)
        group.add_row(tr("Password"), pw_row)
        hotspot_pw_help = (
            tr("The password other devices type to join the hotspot. It needs "
               "at least 8 characters."),
            tr("Press New for a random one and read it off to your guests."))
        set_help(pw_row, *hotspot_pw_help)
        set_help(self.password, *hotspot_pw_help)
        set_help(self.btn_show,
                 tr("Shows or hides the password."),
                 tr("Check it before reading it out loud."))

        self.security = QComboBox()
        if self._win:
            self.security.addItem(tr("Keep Windows setting"), "")
        self.security.addItem(tr("WPA2"), "wpa2")
        self.security.addItem(tr("WPA3 (if your Wi-Fi card supports it)"), "wpa3")
        self.security.setCurrentIndex(max(self.security.findData(cfg.get("security")), 0))
        group.add_row(tr("Security"), self.security)
        set_help(self.security,
                 tr("How the hotspot's Wi-Fi is protected. WPA2 works with nearly every "
                    "device; WPA3 is newer and stronger but older devices can't join."),
                 tr("Old tablet won't connect? Choose WPA2."))

        self.band = QComboBox()
        if self._win:
            self.band.addItem(tr("Keep Windows setting"), "")
        self.band.addItem(tr("Automatic"), "auto")
        self.band.addItem(tr("2.4 GHz"), "bg")
        self.band.addItem(tr("5 GHz"), "a")
        self.band.setCurrentIndex(max(self.band.findData(cfg.get("band")), 0))
        group.add_row(tr("Band"), self.band,
                      None if self._win else
                      tr("While this computer is on Wi-Fi, the hotspot uses the same band."))
        set_help(self.band,
                 tr("Which Wi-Fi band the hotspot uses. 2.4 GHz reaches farther; "
                    "5 GHz is faster over a short distance."),
                 tr("Phone in the next room? 2.4 GHz. Sitting beside it? 5 GHz."))

        # Windows' hotspot API exposes neither of these, so offering them
        # would be a switch that silently does nothing.
        self.hidden = self.isolation = None
        if not self._win:
            self.hidden = Switch()
            self.hidden.setChecked(cfg.get("hidden") is True)
            group.add_row(tr("Hide the network name"), self.hidden)
            set_help(self.hidden,
                     tr("The hotspot stops announcing its name, so devices must type it "
                        "in to join."),
                     tr("Keeps it out of the neighbours' Wi-Fi list."))

            self.isolation = Switch()
            self.isolation.setChecked(cfg.get("isolation") is True)
            group.add_row(tr("Keep devices apart"), self.isolation,
                          tr("Devices on the hotspot can't reach each other."))
            set_help(self.isolation,
                     tr("Devices on the hotspot can reach the internet but not each "
                        "other."),
                     tr("Guests share your connection without seeing each other's phones."))
        layout.addWidget(group)
        self._build_protection(layout)

        if self._win:
            note = tr("Windows applies these the next time the hotspot starts, "
                      "to its Mobile hotspot as a whole.")
        elif self._editable:
            note = tr("Changes apply the next time the hotspot starts.")
        else:
            note = tr("Sharing the tunnel over a hotspot isn't available "
                      "on this system.")
        label = QLabel(note)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        layout.addWidget(label)
        self.read_note = QLabel(tr("Couldn't read Windows' hotspot settings. Empty fields "
                                   "keep what Windows already uses."))
        self.read_note.setObjectName("Muted")
        self.read_note.setWordWrap(True)
        self.read_note.hide()
        layout.addWidget(self.read_note)
        group.setEnabled(self._editable)
        layout.addStretch(1)
        if self._win:
            self.ssid.textEdited.connect(lambda: self._edited.add("ssid"))
            self.password.textEdited.connect(lambda: self._edited.add("password"))
            self.security.activated.connect(lambda: self._edited.add("security"))
            self.band.activated.connect(lambda: self._edited.add("band"))
            self.btn_new.clicked.connect(lambda: self._edited.add("password"))
            self._read_windows()

    def _read_windows(self) -> None:
        # PowerShell takes a second or two: never on the UI thread.
        worker = Worker(hotspot_mod.tethering_config)
        worker.signals.finished.connect(self._on_windows_config)
        worker.signals.error.connect(self._on_windows_config)
        self._read_worker = worker  # QRunnable is not kept alive by the pool
        QThreadPool.globalInstance().start(worker)

    def _on_windows_config(self, data) -> None:
        """Show what Windows' own hotspot uses, unless the user already typed."""
        self._read_worker = None
        if not isinstance(data, dict):
            self.read_note.show()
            return
        self._windows = {
            "ssid": str(data.get("ssid") or ""),
            "password": str(data.get("password") or ""),
            "security": {v: k for k, v in hotspot_mod.WIN_AUTH.items()}.get(
                str(data.get("auth")), ""),
            "band": {v: k for k, v in hotspot_mod.WIN_BANDS.items()}.get(
                str(data.get("band")), ""),
        }
        # A saved edit is still waiting for the next hotspot start.
        if self._gateway_cfg.get("apply_on_windows") is True:
            return
        for key, widget in (("ssid", self.ssid), ("password", self.password),
                            ("security", self.security), ("band", self.band)):
            if key in self._edited:
                continue
            if isinstance(widget, QLineEdit):
                widget.setText(self._windows[key])
            else:
                widget.setCurrentIndex(max(widget.findData(self._windows[key]), 0))

    # -- Protection ---------------------------------------------------------
    # What the devices on the hotspot may reach (core/hotspot_guard.py). Built
    # on Linux only; see the class docstring for why Windows hides it.

    _LISTS = (("ranges", "Blocked ranges (one per line)"),
              ("ports", "Blocked ports (one per line)"),
              ("domains", "Blocked sites (one per line)"))

    def _build_protection(self, layout: QVBoxLayout) -> None:
        cfg = self._gateway_cfg.get("guard") or {}
        self._lists: dict[str, QPlainTextEdit] = {}
        self._marks: dict[str, QLabel] = {}
        self._devices: list[dict] = []
        self._edited_devices: list[dict] | None = None
        self._device_worker = None

        # A change the hotspot refused is shown here, because the
        # log is where nobody looks and the old rules are still on. Built on
        # every platform: a page with no protection section still has a Done
        # button, and that button must not be the one that crashes.
        self._failure = QLabel("")
        self._failure.setObjectName("Muted")
        self._failure.setWordWrap(True)
        self._failure.hide()
        layout.addWidget(self._failure)

        if not self._linux:
            # No switch outside Linux; the saved setting is still carried
            # through by collect().
            if not self._win:
                return
            # Windows NATs its clients itself and it is unproven that Windows
            # Firewall sees that traffic: one honest sentence.
            note = QLabel(tr("Windows shares the hotspot itself, and it is not known "
                             "whether its firewall can see that traffic, so the "
                             "protection is Linux only."))
            note.setObjectName("Muted")
            note.setWordWrap(True)
            layout.addWidget(note)
            return

        self.protection = Switch()
        self.protection.setChecked(cfg.get("enabled") is True)
        self.block_lan = Switch()
        self.block_lan.setChecked(cfg.get("block_lan") is not False)

        group = InsetGroup(self)
        group.add_row(tr("Protection"), None,
                      tr("What the devices on the hotspot may reach: ranges, ports, "
                         "sites and single devices, for those devices only."))
        group.add_row(tr("Protect what they reach"), self.protection)
        set_help(self.protection,
                 tr("Blocks the ranges, ports, sites and devices you list below for "
                    "everything joined to the hotspot. This computer and its own "
                    "connections are never affected."),
                 tr("Keep guests on the tunnel without letting them into your LAN."))
        self.protection.toggled.connect(self._sync_protection)

        # On with nothing in any list is allowed, and says so instead of
        # pretending something is blocked.
        self.empty_note = QLabel(tr("Nothing is blocked yet. Add a range, a port, a "
                                    "site or a device below."))
        self.empty_note.setObjectName("Muted")
        self.empty_note.setWordWrap(True)
        self.empty_note.hide()
        group._rows.addWidget(self.empty_note)

        group.add_row(tr("Keep guests out of my home network"), self.block_lan,
                      tr("The private addresses, this computer's own network and "
                         "everything else on it."))
        set_help(self.block_lan,
                 tr("Drops everything a guest sends to a private address: the home "
                    "network, this computer's own services and the printers on it. "
                    "The internet still goes through the tunnel."),
                 tr("Turn this on for a guest who should not see your NAS."))
        self.block_lan.toggled.connect(self._sync_protection)

        for key, label in self._LISTS:
            edit = QPlainTextEdit("\n".join(hotspot_guard_mod.lines(cfg, key)))
            edit.setFixedHeight(72)
            edit.setLayoutDirection(Qt.LeftToRight)
            edit.setPlaceholderText(_LIST_PLACEHOLDER[key])
            hint = QLabel("")
            hint.setObjectName("GroupRowFootnote")
            hint.setWordWrap(True)
            hint.hide()
            edit.textChanged.connect(
                lambda _text=False, k=key: (self._mark(k), self._sync_protection()))
            group.add_row(tr(label), edit)  # the label comes from _LISTS
            set_help(edit, *_LIST_HELP[key])
            # Its own full-width row under the list: add_row pins a trailing
            # widget to its natural width, and a long list made the page wider.
            row = QWidget(self)
            row.setObjectName("InsetGroupRow")
            box = QVBoxLayout(row)
            box.setContentsMargins(12, 0, 12, 8)
            box.addWidget(hint)
            group._rows.addWidget(row)
            self._lists[key] = edit
            self._marks[key] = hint
        layout.addWidget(group)

        # Dnsmasq reads the site file when the hotspot starts, so this
        # is the one change that needs one. The page says so, and asks.
        self.restart_note = QLabel(tr("The hotspot will restart to apply the new "
                                      "sites."))
        self.restart_note.setObjectName("Muted")
        self.restart_note.setWordWrap(True)
        self.restart_note.hide()
        layout.addWidget(self.restart_note)

        # "Joined devices" is its own group: it lists what is on the hotspot
        # right now, which the lists above never describe.
        devices_group = InsetGroup(self)
        self.btn_refresh = QPushButton(tr("Refresh"))
        refresh_row = QWidget()
        row_layout = QHBoxLayout(refresh_row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)
        row_layout.addWidget(self.btn_refresh, 0)
        devices_group.add_row(tr("Joined devices"), refresh_row,
                              tr("Read from the hotspot's own lease file."))
        set_help(self.btn_refresh,
                 tr("Reads the devices joined to the hotspot right now, so one of "
                    "them can be blocked on its own."),
                 tr("A friend's phone is here? Block it before it roams off."))
        self.btn_refresh.clicked.connect(self._read_devices)
        # The list itself: a row per device, with its own Block button. Built
        # as a widget of its own so a Refresh can replace the rows wholesale.
        self._device_list = QWidget(devices_group)
        self._device_list.setObjectName("InsetGroupRow")
        self._device_box = QVBoxLayout(self._device_list)
        self._device_box.setContentsMargins(12, 0, 12, 8)
        devices_group._rows.addWidget(self._device_list)
        layout.addWidget(devices_group)

        self._sync_protection()

    def _mark(self, key: str) -> None:
        """Name the first bad line of one list, under it."""
        hint = self._marks[key]
        bad = hotspot_guard_mod.line_problem(key, self._text(key),
                                             self._gateway_subnet())
        hint.setText(tr("{line} is {why}", line=bad[0], why=bad[1]) if bad else "")
        hint.setVisible(bool(bad))

    def _gateway_subnet(self) -> str:
        """The hotspot's own subnet, for the range check. "" before a start."""
        return str(self._gateway_cfg.get("ap_subnet") or "")

    def _text(self, key: str) -> str:
        return self._lists[key].toPlainText()

    def _sync_protection(self, _on: bool | None = None) -> None:
        """Everything under Protection follows the main switch, and the two
        notes follow what is in it."""
        on = self.protection.isChecked()
        self.block_lan.setEnabled(on)
        for edit in self._lists.values():
            edit.setEnabled(on)
        if not on:
            for hint in self._marks.values():
                hint.hide()
            self.empty_note.hide()
            self.restart_note.hide()
            return
        # On with nothing in any list is allowed, and says so.
        self.empty_note.setVisible(hotspot_guard_mod.blocks_nothing(self._collect_guard()))
        # Dnsmasq reads the site file when the hotspot starts, so a
        # change to the site list is the one change that needs a restart.
        self.restart_note.setVisible(self._sites_changed())

    def _sites_changed(self) -> bool:
        """Is the site list different from the one dnsmasq is reading?

        dnsmasq reads the file when the hotspot starts, so the saved list is
        what is applied and a list typed here is not -- until it is saved. A
        page with no lists at all (another platform) has nothing to change.
        """
        if "domains" not in self._lists:
            return False
        saved = hotspot_guard_mod.site_names(self._gateway_cfg.get("guard") or {})
        typed = hotspot_guard_mod.site_names({"enabled": True,
                                              "domains": self._text("domains")})
        return typed != saved

    def _read_devices(self) -> None:
        # Reading the lease file and the neighbour table is quick but not free:
        # never on the UI thread, for the same reason the Windows read is one.
        worker = Worker(hotspot_guard_mod.devices, hotspot_mod.AP_IFACE)
        worker.signals.finished.connect(self._on_devices)
        worker.signals.error.connect(self._on_devices)
        self._device_worker = worker  # a QRunnable is not kept alive by the pool
        QThreadPool.globalInstance().start(worker)

    def _on_devices(self, result=None, error=None) -> None:
        self._device_worker = None
        self._devices = result if isinstance(result, list) else []
        self._show_devices()

    def _show_devices(self) -> None:
        # Dropped from the layout first, then deleted: a row left in the layout
        # keeps its button a child of the page, and a Refresh would then show
        # the same device twice.
        while self._device_box.count():
            item = self._device_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                self._device_box.removeWidget(widget)
                widget.setParent(None)
                widget.deleteLater()
        blocked = set(hotspot_guard_mod.macs(self._guard()))
        named = hotspot_guard_mod.named(self._guard())
        for device in self._devices:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            label = QLabel(_device_label(device, named))
            label.setObjectName("Muted")
            label.setWordWrap(True)
            button = QPushButton(tr("Unblock") if device["mac"] in blocked
                                 else tr("Block"))
            button.clicked.connect(
                lambda _c=False, mac=device["mac"]: self._toggle_device(mac))
            set_help(button,
                     tr("Blocks or unblocks this device on the hotspot, whatever the "
                        "lists say. A phone uses a random address for each network "
                        "and can change it, so this is a convenience, not security: "
                        "changing the hotspot password is the sure way."),
                     tr("Someone left? Block their phone."))
            row_layout.addWidget(label, 1)
            row_layout.addWidget(button)
            self._device_box.addWidget(row)

    def _toggle_device(self, mac: str) -> None:
        """Block or unblock one device, whatever the lists say."""
        devices = self._guard().get("devices") or []
        kept = [d for d in devices if str(d.get("mac") or "").lower() != mac]
        # A device that was blocked is dropped, which unblocks it; anything
        # else is added. A name the user gave one is kept either way.
        self._edited_devices = kept if len(kept) != len(devices) else [
            *kept, {"mac": mac, "name": ""}]
        self._show_devices()

    def _guard(self) -> dict:
        """The protection as the page holds it: the saved lists, plus a device
        blocked or unblocked here."""
        cfg = dict(self._gateway_cfg.get("guard") or {})
        if self._edited_devices is not None:
            cfg["devices"] = self._edited_devices
        return cfg

    def _collect_guard(self) -> dict:
        cfg = dict(self._guard())
        on = self.protection.isChecked()
        cfg["enabled"] = on
        cfg["block_lan"] = self.block_lan.isChecked()
        for key, _label in self._LISTS:
            # Off: nothing is saved for it, so the lists cannot block Done
            # either. What the user typed stays in the box.
            cfg[key] = self._text(key) if on else []
        return hotspot_guard_mod.cleaned(cfg)

    def _fields(self) -> dict:
        return {"ssid": self.ssid.text().strip(), "password": self.password.text(),
                "security": self.security.currentData(), "band": self.band.currentData()}

    def problem(self) -> str | None:
        """Why these values can't be saved, or None."""
        if not self._editable:
            return None
        name = self.ssid.text().strip()
        # On Windows an empty name is a choice: keep the hotspot's own.
        if not (self._win and not name) and not 1 <= len(name.encode("utf-8")) <= 32:
            return tr("The network name must be 1 to 32 bytes long.")
        pw = self.password.text()
        # Empty is fine: a password is made the first time the hotspot starts.
        if pw and not (8 <= len(pw) <= 63 and all(" " <= ch <= "~" for ch in pw)):
            return tr("The hotspot password must be 8 to 63 plain characters (A-Z, 0-9, symbols).")
        if self._linux:
            guard = self._collect_guard()
            why = hotspot_guard_mod.problem(guard, self._gateway_subnet())
            if why:
                return tr("Hotspot protection: {why}", why=why)
        return None

    def collect(self) -> dict:
        """The whole gateway dict: its on/off keys are kept as they are."""
        out = dict(self._gateway_cfg)
        if self._editable:
            out.update(self._fields())
        if self._win:
            # Push into Windows only what the user changed here; a change still
            # waiting from last time stays pending.
            changed = any(self._fields()[key] != (self._windows or {}).get(key, "")
                          for key in self._edited)
            out["apply_on_windows"] = self._gateway_cfg.get("apply_on_windows") is True or changed
        if self.hidden is not None and self.isolation is not None:
            out.update(hidden=self.hidden.isChecked(),
                       isolation=self.isolation.isChecked())
        if self._linux:
            out["guard"] = self._collect_guard()
        return out

    # -- applying a saved change to a running hotspot ------------------------
    # The page never loads the rules itself: the connection owns the interface
    # the rules name, so it does the call and the page shows what came of it.

    def needs_restart(self) -> bool:
        """Would saving this change the sites dnsmasq reads?"""
        return self._sites_changed()

    def has_running_hotspot(self) -> bool:
        """Is a hotspot of ours up, so a saved change has somewhere to go?"""
        return self._connection is not None and self._connection.hotspot_running()

    def restart_running_hotspot(self, gateway_cfg: dict) -> None:
        """Bring the running hotspot back up on what the dialog holds, the new
        sites included. Raises when it cannot, so the window can say why."""
        self._connection.restart_hotspot(gateway_cfg)

    def apply_protection(self, guard_cfg: dict) -> None:
        """Put the saved protection onto the running hotspot without
        restarting it. Raises when it cannot, so the window can say why."""
        self._connection.apply_protection(guard_cfg)

    def show_failure(self, why: str) -> None:
        """Say the change did not take, and that the old rules are still on."""
        self._failure.setText(tr("The hotspot protection could not be changed; "
                                 "the old rules are still on. {why}", why=why))
        self._failure.setVisible(True)

    def show_restart_failure(self, why: str) -> None:
        """Say the restart did not take. The stop worked, so nothing is up and
        "the old rules are still on" would promise what is not there."""
        self._failure.setText(tr("The hotspot could not start again. {why}", why=why))
        self._failure.setVisible(True)

    def _run_async(self, fn, done) -> None:
        worker = Worker(fn)

        def finish(result=None, error=None):
            try:
                self._workers.discard(worker)
                done(result=result, error=error)
            except RuntimeError:
                pass  # the window died between start and delivery

        worker.signals.finished.connect(lambda r: finish(result=r))
        worker.signals.error.connect(lambda e: finish(error=e))
        self._workers.add(worker)
        QThreadPool.globalInstance().start(worker)


class _ForwardsPage(QWidget):
    """Port forwarding: a local port that always reaches one fixed host:port.

    Empty by default; see core/forwards.py. Each forward is checked on its own,
    and a bad or busy one is only skipped for that connection."""

    _NETWORKS = (("tcp", "TCP"), ("udp", "UDP"), ("tcp,udp", "TCP + UDP"))

    def __init__(self, forwards_cfg, core_cfg: dict, exits_cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self._core_cfg = core_cfg
        self._exits_cfg = exits_cfg
        self._rows: list[dict] = []
        self._build_ui(forwards_cfg if isinstance(forwards_cfg, list) else [])

    def _build_ui(self, items: list) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        title = QLabel(tr("Port forwarding"))
        title.setObjectName("H1")
        layout.addWidget(title)
        intro = QLabel(tr("Each local port always reaches one fixed address, through the "
                          "tunnel or directly."))
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self._rows_box = QVBoxLayout()
        layout.addLayout(self._rows_box)
        for item in items:
            if isinstance(item, dict):
                self._add_row(item)
        self.btn_add = QPushButton(tr("Add forward"))
        self.btn_add.clicked.connect(lambda: self._add_row({}))
        set_help(self.btn_add,
                 tr("Adds a local port that always leads to one fixed address."),
                 tr("Make port 2222 lead to your home server's SSH."))
        layout.addWidget(self.btn_add, 0, Qt.AlignLeading)
        note = QLabel(tr("Newer Xray servers refuse private addresses such as the server's "
                         "own 127.0.0.1, so a forward to them will not connect. A shared "
                         "forward can be used by anyone on your network."))
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

    def _add_row(self, item: dict) -> None:
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        port = QSpinBox()
        port.setRange(1024, 65535)
        value = item.get("port")
        port.setValue(value if isinstance(value, int) and 1024 <= value <= 65535 else 2222)
        set_help(port,
                 tr("The port on this computer that apps connect to."),
                 tr("Connect to localhost:2222 and the forward does the rest."))
        target = QLineEdit(str(item.get("target") or ""))
        target.setPlaceholderText(tr("host:port"))
        target.setLayoutDirection(Qt.LeftToRight)
        set_help(target,
                 tr("The address and port the forward leads to, as host:port."),
                 tr("home.example.com:22 for SSH to your home server."))
        via = QComboBox()
        via.addItem(tr("Through the tunnel"), "proxy")
        via.addItem(tr("Direct"), "direct")
        via.setCurrentIndex(max(via.findData(item.get("via")), 0))
        set_help(via,
                 tr("Whether the connection to the target goes through the tunnel or "
                    "straight out from your computer."),
                 tr("Through the tunnel to reach a server that only your VPN can see."))
        network = QComboBox()
        for key, label in self._NETWORKS:
            network.addItem(label, key)
        network.setCurrentIndex(max(network.findData(item.get("network")), 0))
        set_help(network,
                 tr("Which kind of traffic the forward carries. TCP suits most things "
                    "such as SSH and websites; UDP suits calls and games."),
                 tr("SSH and web servers use TCP."))
        enabled = QCheckBox()
        enabled.setChecked(item.get("enabled", True) is not False)
        enabled.setAccessibleName(tr("Use this forward"))
        set_help(enabled,
                 tr("Untick to pause this forward without deleting it."),
                 tr("Switch the SSH forward off for the weekend."),
                 title=tr("Use this forward"))
        lan = QCheckBox(tr("LAN"))
        lan.setChecked(item.get("lan") is True)
        set_help(lan,
                 tr("Let other devices on your network use this forward."),
                 tr("Your phone on the same Wi-Fi can reach it through this computer's address."))
        remove = QPushButton()
        remove.setIcon(icon("close"))
        remove.setAccessibleName(tr("Remove forward"))
        set_help(remove,
                 tr("Deletes this forward."),
                 tr("Tidy up forwards you no longer need."))
        entry = {"row": row, "enabled": enabled, "port": port, "target": target,
                 "via": via, "network": network, "lan": lan}
        remove.clicked.connect(lambda: self._remove_row(entry))
        box.addWidget(enabled)
        box.addWidget(port)
        box.addWidget(target, 2)
        box.addWidget(via, 1)
        box.addWidget(network)
        box.addWidget(lan)
        box.addWidget(remove)
        self._rows.append(entry)
        self._rows_box.addWidget(row)

    def _remove_row(self, entry) -> None:
        self._rows.remove(entry)
        entry["row"].setParent(None)

    def collect(self) -> list[dict]:
        return [{"enabled": r["enabled"].isChecked(), "port": r["port"].value(),
                 "target": r["target"].text().strip(), "via": r["via"].currentData(),
                 "network": r["network"].currentData(), "lan": r["lan"].isChecked()}
                for r in self._rows]

    def problem(self, exits_cfg: dict | None = None,
                proxy_ports: list[int] | None = None) -> str | None:
        """Why these forwards can't be saved, or None. `exits_cfg` is the
        multi-exit setting about to be saved and `proxy_ports` the local
        proxies' ports, both of which hold a port a forward must not take."""
        taken = forwards_mod.taken_ports(self._core_cfg, exits_cfg or self._exits_cfg)
        taken |= forwards_mod.own_ports(proxy_ports or [])
        for item in self.collect():
            if not item["enabled"]:
                continue  # a switched-off row is never rendered
            why = forwards_mod.item_problem(item, taken)
            if why:
                return tr("Port forwarding: {why}", why=why)
            taken.add(item["port"])
        return None


class _LocalProxyPage(QWidget):
    """Local proxy: port, allow LAN, auth, sniffing, default FP."""

    def __init__(self, core_cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self._core_cfg = core_cfg
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("Local proxy"))
        title.setObjectName("H1")
        layout.addWidget(title)

        group = InsetGroup(self)

        self.socks_port = QSpinBox()
        self.socks_port.setRange(1024, 65535)
        self.socks_port.setValue(coreopts.valid_socks_port(self._core_cfg.get("socks_port")))
        group.add_row(tr("Port"), self.socks_port)
        set_help(self.socks_port,
                 tr("The local port where programs can reach the tunnel as a SOCKS5 "
                    "proxy on 127.0.0.1."),
                 tr("Point a browser or download manager at 127.0.0.1 and this port."))

        self.allow_lan = Switch()
        self.allow_lan.setChecked(bool(self._core_cfg.get("allow_lan")))
        group.add_row(tr("Allow other devices on your network"), self.allow_lan)
        set_help(self.allow_lan,
                 tr("Lets other devices on your network use this proxy too. Set a "
                    "user and password below so strangers can't."),
                 tr("Your phone on the same Wi-Fi can borrow the tunnel."))

        self.lan_user = QLineEdit(str(self._core_cfg.get("lan_user") or ""))
        self.lan_user.setLayoutDirection(Qt.LeftToRight)
        group.add_row(tr("User"), self.lan_user)
        set_help(self.lan_user,
                 tr("A username that other devices must give. It only counts when a "
                    "password is set too."),
                 tr("Anything simple, like \"family\"."))

        self.lan_pass = QLineEdit(str(self._core_cfg.get("lan_pass") or ""))
        self.lan_pass.setEchoMode(QLineEdit.Password)
        self.lan_pass.setLayoutDirection(Qt.LeftToRight)
        group.add_row(tr("Password"), self.lan_pass)
        set_help(self.lan_pass,
                 tr("The password that goes with the username. Without both, anyone "
                    "on your network can use the proxy."),
                 tr("Pick one you'd be happy to read out to a houseguest."))

        self.lan_warning = QLabel(tr(
            "LAN sharing is on with no password — anyone on your network can use this proxy."
        ))
        self.lan_warning.setObjectName("Muted")
        self.lan_warning.setWordWrap(True)
        self.lan_warning.setVisible(False)
        group.add_note(self.lan_warning)

        self.allow_lan.toggled.connect(self._sync_lan_warning)
        self.lan_user.textChanged.connect(self._sync_lan_warning)
        self.lan_pass.textChanged.connect(self._sync_lan_warning)
        self._sync_lan_warning()

        self.sniff_enabled = Switch()
        self.sniff_enabled.setChecked(bool(self._core_cfg.get("sniffing", {}).get("enabled", True)))
        group.add_row(tr("Sniffing"), self.sniff_enabled)
        set_help(self.sniff_enabled,
                 tr("Peeks at the start of a connection to learn the website's name, "
                    "so name-based routing rules still work when an app connects by "
                    "number."),
                 tr("Needed for \"send this site direct\" to work with every app."))

        self.sniff_route_only = Switch()
        self.sniff_route_only.setChecked(bool(self._core_cfg.get("sniffing", {}).get("route_only")))
        group.add_row(tr("Route only"), self.sniff_route_only)
        set_help(self.sniff_route_only,
                 tr("Uses the discovered name only to choose the route, and still "
                    "connects to the address the app asked for."),
                 tr("Handy if a game or app breaks when its destination is rewritten."))

        self.default_fp = QComboBox()
        self.default_fp.addItem(tr("(off)"), "")
        for name in coreopts.DEFAULT_FP_CHOICES:
            self.default_fp.addItem(name, name)
        current_fp = str(self._core_cfg.get("default_fp") or "")
        self.default_fp.setCurrentIndex(max(0, self.default_fp.findData(current_fp)))
        group.add_row(tr("Default TLS fingerprint"), self.default_fp)
        set_help(self.default_fp,
                 tr("Which browser's way of starting a secure connection to imitate, "
                    "for servers that don't pick one themselves. Off leaves it as is."),
                 tr("Blocked for looking unlike a browser? Try chrome."))

        layout.addWidget(group)
        layout.addStretch(1)

    def _sync_lan_warning(self) -> None:
        has_auth = bool(self.lan_user.text().strip()) and bool(self.lan_pass.text().strip())
        self.lan_warning.setVisible(self.allow_lan.isChecked() and not has_auth)

    def collect(self) -> dict:
        return {
            "socks_port": self.socks_port.value(),
            "allow_lan": self.allow_lan.isChecked(),
            "lan_user": self.lan_user.text().strip(),
            "lan_pass": self.lan_pass.text().strip(),
            "sniffing": {
                "enabled": self.sniff_enabled.isChecked(),
                "route_only": self.sniff_route_only.isChecked(),
            },
            "default_fp": self.default_fp.currentData() or "",
        }

    def problem(self, proxy_ports: list[int] | None = None) -> str | None:
        """Why this port can't be saved, or None. A local proxy on the same
        port would put two inbounds on one 127.0.0.1 port, and Xray's own DNS
        and stats ports are not free either."""
        port = self.socks_port.value()
        if port in (proxy_ports or ()):
            return tr("Local proxy: port {port} is already used by a local proxy "
                      "port.", port=port)
        return exits_mod.port_problem(port, self._core_cfg)

    def apply_to(self, target: dict) -> None:
        target.update(self.collect())


class _GeoDataPage(QWidget):
    """Geo data: source, update now, auto-update hours."""

    geo_updated = Signal(bool)

    def __init__(self, geo_cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self._geo_cfg = geo_cfg
        self._last_update = geo_cfg.get("last_update", 0)
        self._geo_busy = False
        self._geo_updated = False
        self.pool = QThreadPool.globalInstance()
        self._workers: set = set()
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("Geo data"))
        title.setObjectName("H1")
        layout.addWidget(title)

        group = InsetGroup(self)

        self.geo_source = QComboBox()
        self.geo_source.addItems(list(geo_mod.SOURCES))
        current_source = str(self._geo_cfg.get("source", ""))
        if current_source in geo_mod.SOURCES:
            self.geo_source.setCurrentText(current_source)
        group.add_row(tr("Source"), self.geo_source)
        set_help(self.geo_source,
                 tr("Where the country and website lists used by routing come from."),
                 tr("Chocolate4U (Iran) has extra lists made for Iranian sites."))

        update_cell = QWidget()
        update_row = QHBoxLayout(update_cell)
        update_row.setContentsMargins(0, 0, 0, 0)
        self.btn_geo_update = QPushButton(tr("Update now"))
        self.btn_geo_update.clicked.connect(self._update_geo_now)
        self.geo_status = QLabel(self._format_last_update())
        self.geo_status.setObjectName("Muted")
        self.geo_status.setWordWrap(True)
        update_row.addWidget(self.btn_geo_update)
        update_row.addWidget(self.geo_status, 1)
        group.add_row("", update_cell)
        set_help(self.btn_geo_update,
                 tr("Downloads fresh country and website lists now."),
                 tr("A site is routed wrongly? Update the lists, then reconnect."))
        set_help(update_cell,
                 tr("Downloads fresh country and website lists now, and shows when "
                    "they were last updated."),
                 tr("A site is routed wrongly? Update the lists, then reconnect."))

        self.geo_auto_hours = QSpinBox()
        self.geo_auto_hours.setRange(0, 168)
        self.geo_auto_hours.setValue(int(self._geo_cfg.get("auto_update_hours", 0)))
        self.geo_auto_hours.setSpecialValueText(tr("Off"))
        group.add_row(tr("Auto-update every (hours)"), self.geo_auto_hours)
        set_help(self.geo_auto_hours,
                 tr("How often the lists refresh by themselves. Off means only when "
                    "you press Update now."),
                 tr("24 refreshes them once a day."))

        layout.addWidget(group)
        layout.addStretch(1)

    def _format_last_update(self) -> str:
        if not self._last_update:
            return tr("Never updated")
        age_hours = (time.time() - self._last_update) / 3600
        if age_hours < 1:
            return tr("Updated {n}m ago", n=max(1, round(age_hours * 60)))
        return tr("Updated {n}h ago", n=round(age_hours))

    def _run_async(self, fn, done) -> None:
        worker = Worker(fn)

        def finish(result=None, error=None):
            try:
                self._workers.discard(worker)
                done(result=result, error=error)
            except RuntimeError:
                pass  # the window died between start and delivery

        worker.signals.finished.connect(lambda r: finish(result=r))
        worker.signals.error.connect(lambda e: finish(error=e))
        self._workers.add(worker)
        self.pool.start(worker)

    def _update_geo_now(self) -> None:
        if self._geo_busy:
            return
        self._geo_busy = True
        self.btn_geo_update.setEnabled(False)
        self.geo_status.setText(tr("Updating…"))
        source = self.geo_source.currentText()

        def done(result=None, error=None):
            self._geo_busy = False
            self.btn_geo_update.setEnabled(True)
            if error:
                self.geo_status.setText(str(error))
                return
            self._last_update = time.time()
            self._geo_updated = True
            data = app_settings.load()
            data.setdefault("geo", {})
            data["geo"]["last_update"] = self._last_update
            data["geo"]["source"] = source
            app_settings.save(data)
            self.geo_status.setText(self._format_last_update())
            self.geo_updated.emit(True)

        self._run_async(lambda: geo_mod.update(source), done)

    def collect(self) -> dict:
        return {
            "source": self.geo_source.currentText(),
            "auto_update_hours": self.geo_auto_hours.value(),
            "last_update": self._last_update,
        }

    def apply_to(self, target: dict) -> None:
        target.update(self.collect())

    def geo_updated_flag(self) -> bool:
        return self._geo_updated


class _StartupPage(QWidget):
    """Startup: start at login, minimized, auto-connect."""

    def __init__(self, startup_cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self._startup_cfg = startup_cfg
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("Startup"))
        title.setObjectName("H1")
        layout.addWidget(title)

        group = InsetGroup(self)

        self._autostart_ok, autostart_reason = autostart.is_supported()
        self.start_on_login = Switch()
        self.start_on_login.setChecked(bool(self._startup_cfg.get("start_on_login")))
        self.start_on_login.setEnabled(self._autostart_ok)
        if not self._autostart_ok:
            self.start_on_login.setToolTip(tr(autostart_reason))
        group.add_row(tr("Start sushTun when I log in"), self.start_on_login)
        if self._autostart_ok:
            set_help(self.start_on_login,
                     tr("Opens sushTun by itself whenever you sign in to your computer."),
                     tr("Boot up and it is already waiting in the menu bar.")
                     if sys.platform == "darwin" else
                     tr("Boot up and it is already waiting in the tray."))

        self.start_minimized = Switch()
        self.start_minimized.setChecked(bool(self._startup_cfg.get("start_minimized")))
        group.add_row(tr("Start hidden in the menu bar")
                      if sys.platform == "darwin" else
                      tr("Start minimized to the tray"), self.start_minimized)
        set_help(self.start_minimized,
                 tr("Starts hidden in the menu bar instead of opening its window.")
                 if sys.platform == "darwin" else
                 tr("Starts hidden in the tray instead of opening its window."),
                 tr("It runs quietly until you need it."))

        self.auto_connect = Switch()
        self.auto_connect.setChecked(bool(self._startup_cfg.get("auto_connect")))
        group.add_row(tr("Connect automatically on start"), self.auto_connect)
        set_help(self.auto_connect,
                 tr("Connects to your active server as soon as sushTun starts."),
                 tr("Turn on your computer and you're protected before the browser opens."))

        layout.addWidget(group)
        layout.addStretch(1)

    def collect(self) -> dict:
        return {
            "start_on_login": self.start_on_login.isChecked(),
            "start_minimized": self.start_minimized.isChecked(),
            "auto_connect": self.auto_connect.isChecked(),
        }

    def apply_to(self, target: dict) -> None:
        target.update(self.collect())


class _BackupPage(QWidget):
    """Backup & restore: backup/restore buttons with warnings."""

    restored = Signal(bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._restored = False
        self._backup_busy = False
        self.pool = QThreadPool.globalInstance()
        self._workers: set = set()
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("Backup"))
        title.setObjectName("H1")
        layout.addWidget(title)

        group = InsetGroup(self)

        backup_warning = QLabel(tr(
            "A backup file contains your server passwords in plain text — "
            "store and share it carefully."
        ))
        backup_warning.setObjectName("Muted")
        backup_warning.setWordWrap(True)
        group.add_row("", backup_warning)

        self.btn_backup = QPushButton(tr("Back up…"))
        self.btn_backup.clicked.connect(self._backup_now)
        self.btn_restore = QPushButton(tr("Restore…"))
        self.btn_restore.clicked.connect(self._restore_now)

        set_help(self.btn_backup,
                 tr("Saves your servers, subscriptions and settings to one file."),
                 tr("Moving to a new computer? Take this file with you."))
        set_help(self.btn_restore,
                 tr("Loads a backup file and replaces your current servers and "
                    "settings with what it holds."),
                 tr("Fresh install? Restore and everything is back."))
        backup_cell = QWidget()
        backup_row = QHBoxLayout(backup_cell)
        backup_row.setContentsMargins(0, 0, 0, 0)
        backup_row.addWidget(self.btn_backup)
        backup_row.addWidget(self.btn_restore)
        group.add_row("", backup_cell)

        layout.addWidget(group)
        layout.addStretch(1)

    def _run_async(self, fn, done) -> None:
        worker = Worker(fn)

        def finish(result=None, error=None):
            try:
                self._workers.discard(worker)
                done(result=result, error=error)
            except RuntimeError:
                pass  # the window died between start and delivery

        worker.signals.finished.connect(lambda r: finish(result=r))
        worker.signals.error.connect(lambda e: finish(error=e))
        self._workers.add(worker)
        self.pool.start(worker)

    def _backup_now(self) -> None:
        if self._backup_busy:
            return
        default_name = f"sushTun-backup-{time.strftime('%Y%m%d')}.zip"
        path, _ = QFileDialog.getSaveFileName(self, tr("Back up sushTun"), default_name,
                                              "Zip archives (*.zip)")
        if not path:
            return
        self._backup_busy = True
        self.btn_backup.setEnabled(False)

        def done(result=None, error=None):
            self._backup_busy = False
            self.btn_backup.setEnabled(True)
            if error:
                QMessageBox.warning(self, tr("Backup failed"), str(error))
                return
            QMessageBox.information(self, tr("Backup complete"), tr("Saved to {path}", path=path))

        self._run_async(lambda: backup_mod.backup(Path(path)), done)

    def _restore_now(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Restore sushTun backup"), "",
                                              "Zip archives (*.zip)")
        if not path:
            return
        if QMessageBox.question(
            self, tr("Restore backup"),
            tr("This replaces your current servers and settings with the backup's. Continue?"),
        ) != QMessageBox.Yes:
            return
        try:
            backup_mod.restore(Path(path))
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, tr("Restore failed"), str(exc))
            return
        self._restored = True
        QMessageBox.information(self, tr("Restore complete"),
                                tr("Restored. sushTun will reload your settings and servers."))
        self.restored.emit(True)

    def restored_flag(self) -> bool:
        return self._restored


class _LanguagePage(QWidget):
    """Language: English / فارسی with restart note."""

    def __init__(self, current_lang: str, parent=None) -> None:
        super().__init__(parent)
        self._current_lang = current_lang
        self._language_was = current_lang
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)

        title = QLabel(tr("Language"))
        title.setObjectName("H1")
        layout.addWidget(title)

        group = InsetGroup(self)

        self.language = QComboBox()
        self.language.addItem("English", "en")
        self.language.addItem("فارسی", "fa")
        idx = self.language.findData(self._current_lang)
        self.language.setCurrentIndex(idx if idx >= 0 else 0)
        group.add_row(tr("Language"), self.language)
        set_help(self.language,
                 tr("The language of the app's menus and messages. Persian also "
                    "flips the layout to right-to-left."),
                 tr("Switch to فارسی and everything reads from the right."))

        layout.addWidget(group)
        layout.addStretch(1)

    def collect(self) -> dict:
        return {"language": self.language.currentData() or "en"}

    def apply_to(self, target: dict) -> None:
        target.update(self.collect())

    def language_changed(self) -> bool:
        return (self.language.currentData() or "en") != self._language_was


class _PlacesPage(PlacesPage):
    """PlacesPage as a settings topic: staged like the others, saved on Done."""

    def __init__(self, settings: dict, profiles: list[Profile]) -> None:
        super().__init__(
            profiles,
            user_killswitch=(settings.get("killswitch") or {}).get("enabled") is True,
            user_firewall=(settings.get("firewall") or {}).get("enabled") is True,
            enabled=settings.get("places_enabled") is True)
        self._worker = None
        self.note = QLabel("")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        self.note.hide()
        self.layout().insertWidget(self.layout().indexOf(self.btn_add) + 1, self.note)
        self.addRequested.connect(self._add_here)
        self.set_places(copy.deepcopy(settings.get("places") or []))

    def _add_here(self) -> None:
        """Read the network off the UI thread, then ask what it is."""
        self.btn_add.setEnabled(False)
        self.note.hide()
        self._worker = Worker(places_mod.current)
        self._worker.signals.finished.connect(self._found)
        self._worker.signals.error.connect(self._not_found)
        QThreadPool.globalInstance().start(self._worker)

    def _not_found(self, _message) -> None:
        self._found(None)

    def _found(self, net) -> None:
        self.btn_add.setEnabled(True)
        fp = places_mod.fingerprint(net)
        items = self.places()
        if fp is None:
            self._say(tr("I can't recognise this network, so it can't be saved."))
        elif places_mod.match(items, fp):
            self._say(tr("This network is already in your list."))
        else:
            dialog = NewPlaceDialog(self)
            if dialog.exec():
                label = {"home": tr("Home"), "work": tr("Work"),
                         "public": tr("Cafe")}[dialog.kind]
                self.set_places(places_mod.remember(
                    items, fp, net.ssid or label, dialog.kind))
            dialog.deleteLater()

    def _say(self, text: str) -> None:
        self.note.setText(text)
        self.note.show()

    def collect(self) -> dict:
        return {"places": self.places(), "places_enabled": self.enabled.isChecked()}


class SettingsWindow(QDialog):
    """System Settings style settings window with sidebar navigation."""

    # General → Check now found one. Installing it belongs to the main window,
    # which is the only thing that can quit the app afterwards.
    updateAvailable = Signal(object)
    tourRequested = Signal()

    def __init__(
        self,
        settings: dict,
        parent=None,
        topic: str = "general",
        profiles: list[Profile] | None = None,
        connection=None,
    ) -> None:
        super().__init__(parent)
        self._connection = connection
        self.setWindowTitle(tr("Settings"))
        # Same chrome as the main window: outside macOS the window draws its
        # own working traffic lights. The native title bar was light-themed
        # and, on GNOME, offered no close button at all.
        self._frameless = sys.platform != "darwin"
        if self._frameless:
            self.setWindowFlag(Qt.FramelessWindowHint)
        self.setObjectName("SettingsWindow")
        self._settings = copy.deepcopy(settings)
        self._original_settings = copy.deepcopy(settings)
        self._profiles = list(profiles or [])
        self._busy = False
        self.pool = QThreadPool.globalInstance()
        self._workers: set = set()
        self._language_was = settings.get("language", "en")

        # Build UI
        self._build_ui()

        # Select initial topic
        self._select_topic(topic)

        # Window size
        width = 820
        height = 560
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            max_h = int(screen.availableGeometry().height() * 0.85)
            height = min(height, max_h)
        self.resize(width, height)

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sidebar
        self._sidebar = QWidget()
        self._sidebar.setObjectName("Sidebar")
        self._sidebar.setFixedWidth(210)
        sidebar_layout = QVBoxLayout(self._sidebar)
        sidebar_layout.setContentsMargins(10, 16, 10, 16)
        sidebar_layout.setSpacing(2)

        if self._frameless:
            # Real buttons: close cancels (discarding edits, like Esc).
            self.btn_close = TrafficLight("close")
            self.btn_minimize = TrafficLight("minimize")
            self.btn_zoom = TrafficLight("zoom")
            self.btn_close.clicked.connect(self.reject)
            self.btn_minimize.clicked.connect(self.showMinimized)
            self.btn_zoom.clicked.connect(
                lambda: self.showNormal() if self.isMaximized() else self.showMaximized())
            self.lights = _LightGroup([self.btn_close, self.btn_minimize, self.btn_zoom])
            sidebar_layout.addWidget(self.lights, 0, Qt.AlignLeading)
            sidebar_layout.addSpacing(16)

        # Sidebar items
        self._sidebar_items = []
        for key, label, icon_name, color in TOPICS:
            # Translate at build time so a language switch mid-session sticks.
            item = SettingsSidebarItem(tr(label), icon_name, color)
            item.setProperty("topic_key", key)
            set_help(item, *_topic_help(key), title=tr(label))
            item.clicked.connect(lambda checked=False, k=key: self._select_topic(k))
            sidebar_layout.addWidget(item)
            self._sidebar_items.append(item)

        sidebar_layout.addStretch(1)
        outer.addWidget(self._sidebar)

        # Right column: inline status line, topic stack, and buttons row.
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        # Status label for validation errors -- sits at the top of the
        # current topic when visible, hidden otherwise.
        self._status_label = QLabel("")
        self._status_label.setObjectName("Muted")
        self._status_label.setWordWrap(True)
        self._status_label.setVisible(False)
        right_col.addWidget(self._status_label)

        # Stacked widget for topic pages
        self._stack = QStackedWidget()
        right_col.addWidget(self._stack, 1)

        # Create topic pages
        core_cfg = self._settings.get("core") or {}
        geo_cfg = self._settings.get("geo") or {}
        startup_cfg = self._settings.get("startup") or {}

        self._pages = {}
        self._pages["general"] = _GeneralPage(self._settings)
        self._pages["general"].updateAvailable.connect(self.updateAvailable)
        self._pages["general"].tourRequested.connect(self.tourRequested)
        self._pages["anti-filter"] = _AntiFilterPage(core_cfg)
        self._pages["local-proxy"] = _LocalProxyPage(core_cfg)
        self._pages["geo-data"] = _GeoDataPage(geo_cfg)
        self._pages["hotspot"] = _HotspotPage(self._settings.get("gateway") or {},
                                              connection=self._connection)
        self._pages["startup"] = _StartupPage(startup_cfg)
        self._pages["places"] = _PlacesPage(self._settings, self._profiles)
        self._pages["security"] = SecurityPage(self._settings, connection=self._connection)
        self._pages["general"]._security_page = self._pages["security"]
        self._pages["exits"] = _ExitsPage(self._settings.get("exits") or {}, core_cfg,
                                          self._settings.get("dns") or {}, self._profiles)
        self._pages["forwards"] = _ForwardsPage(self._settings.get("forwards"), core_cfg,
                                                self._settings.get("exits") or {})
        self._pages["backup"] = _BackupPage()
        self._pages["language"] = _LanguagePage(self._language_was)

        for page in self._pages.values():
            # A topic page can be taller than the window (Persian wraps more);
            # without scrolling its rows are squeezed and overlap each other.
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.NoFrame)
            area.setWidget(page)
            self._stack.addWidget(area)

        # Connect signals for side effects
        self._pages["geo-data"].geo_updated.connect(self._on_geo_updated)
        self._pages["backup"].restored.connect(self._on_restored)

        # Buttons: Cancel, then Done (default) last, as on macOS
        buttons_row = QHBoxLayout()
        buttons_row.setContentsMargins(18, 10, 18, 14)
        buttons_row.setSpacing(8)
        buttons_row.addStretch(1)
        btn_cancel = QPushButton(tr("Cancel"))
        btn_cancel.setAutoDefault(False)
        btn_cancel.clicked.connect(self.reject)
        buttons_row.addWidget(btn_cancel)
        self.btn_done = QPushButton(tr("Done"))
        # The theme paints #Primary blue, marking the button Enter triggers.
        self.btn_done.setObjectName("Primary")
        self.btn_done.setDefault(True)
        self.btn_done.setAutoDefault(True)
        self.btn_done.clicked.connect(self._on_done)
        buttons_row.addWidget(self.btn_done)
        right_col.addLayout(buttons_row)

        outer.addLayout(right_col, 1)

        # Store references for validation
        self._core_cfg = core_cfg
        self._start_on_login_was = self._pages["startup"].start_on_login.isChecked()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt convention
        # Without a native title bar, empty space (the sidebar, the page
        # margins) is where the window is dragged from.
        handle = self.windowHandle()
        if (self._frameless and event.button() == Qt.LeftButton
                and handle is not None and handle.startSystemMove()):
            event.accept()
            return
        super().mousePressEvent(event)

    def _select_topic(self, key: str) -> None:
        """Switch to the given topic page."""
        if key not in self._pages:
            key = "general"
        idx = list(self._pages.keys()).index(key)
        self._stack.setCurrentIndex(idx)
        for item in self._sidebar_items:
            item.setChecked(item.property("topic_key") == key)
        self._hide_status()

    def _hide_status(self) -> None:
        self._status_label.setText("")
        self._status_label.setVisible(False)

    def _show_status(self, text: str) -> None:
        self._status_label.setText(text)
        self._status_label.setVisible(True)

    def _on_geo_updated(self, _flag: bool) -> None:
        pass  # Handled in collect

    def _on_restored(self, _flag: bool) -> None:
        pass  # Handled in collect

    def _on_done(self) -> None:
        if self._busy:
            return
        problem = (self._pages["anti-filter"].problem()
                   or self._pages["exits"].problem() or self._pages["hotspot"].problem()
                   or self._pages["forwards"].problem(self._pages["exits"].collect()))
        if problem:
            self._show_status(problem)
            return
        # Dnsmasq reads the site file when the hotspot starts, so a
        # change to the site list is the one change that needs a restart -- and
        # only when a hotspot of ours is up to restart. The question comes
        # before anything is collected: "No" leaves the dialog open with what
        # was typed still in it.
        sites = self._pages["hotspot"].needs_restart()
        running = self._pages["hotspot"].has_running_hotspot()
        if sites and running:
            answer = QMessageBox.question(
                self, tr("Hotspot"),
                tr("The hotspot will restart to apply the new sites."),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if answer != QMessageBox.Yes:
                return
        restart = sites and running
        self._busy = True
        self.btn_done.setEnabled(False)
        self._show_status(tr("Validating…"))

        # Collect core config from all pages
        core_cfg = self._core_cfg.copy()
        self._pages["anti-filter"].apply_to(core_cfg)
        self._pages["local-proxy"].apply_to(core_cfg)

        toggle_login = (
            self._pages["startup"].start_on_login.isChecked()
            != self._start_on_login_was
        )
        want_login = self._pages["startup"].start_on_login.isChecked()

        def work():
            # Render config for validation
            text = render.build_text(
                _SETTINGS_CHECK_PROFILE, "lo", include_tun=False, core_cfg=core_cfg,
            )
            check_result = xraycheck.check_config(text)
            if check_result:
                return check_result, None
            if toggle_login:
                try:
                    (autostart.enable if want_login else autostart.disable)()
                except Exception as exc:
                    return None, str(exc)
            return None, None

        def done(result=None, error=None):
            self._busy = False
            self.btn_done.setEnabled(True)
            if error:
                self._show_status(tr("Validation failed: {err}", err=str(error)))
                return
            check_result, startup_error = result
            if check_result:
                self._show_status(tr("Settings invalid: {err}", err=check_result))
                return
            if startup_error:
                self._show_status(tr("Startup setting failed: {err}", err=startup_error))
                return
            self._start_on_login_was = want_login
            self._apply_all()
            if self._pages["language"].language_changed():
                QMessageBox.information(
                    self, tr("Language"),
                    tr("Restart sushTun to apply the new language."))
            # The settings are saved, so a change made
            # here has to reach a hotspot that is already running. Off the UI
            # thread like the window's other network work, and its refusal is
            # shown on the page rather than only logged.
            self._protect_running_hotspot(restart)
            # A change on its way to a running hotspot keeps the window open:
            # _protected() closes it, or shows the refusal, when it lands.
            if not self._busy:
                self.accept()

        self._run_async(work, done)

    def _protect_running_hotspot(self, restart: bool) -> None:
        """Put what was just saved onto the running hotspot, off the UI thread,
        and show the reason when it refuses. Does nothing with no hotspot of
        ours up: the next start reads the settings itself."""
        page = self._pages["hotspot"]
        page._failure.hide()
        if not page.has_running_hotspot():
            return
        # The restart gets the whole gateway dict, guard included: security,
        # band, hidden and isolation belong to the gateway, and a restart
        # reading only the guard brings the hotspot back weaker than it went
        # down. The window saves the file only after the window closes, so the
        # page hands over what it collected.
        gateway_cfg = page.collect()

        def work():
            if restart:
                page.restart_running_hotspot(gateway_cfg)
            else:
                page.apply_protection(gateway_cfg["guard"])

        self._busy = True
        self.btn_done.setEnabled(False)
        self._run_async(work, lambda result=None, error=None: self._protected(
            page, error, restart))

    def _protected(self, page, error, restart: bool) -> None:
        """What the live change came to: the window closes on success and says
        why on the page when the hotspot refused it. A restart that failed left
        nothing running, so it says that and not "the old rules are still on"."""
        self._busy = False
        self.btn_done.setEnabled(True)
        if error:
            why = str(error)
            if restart:
                page.show_restart_failure(why)
            else:
                page.show_failure(why)
            self._show_status(why)
            return
        self.accept()

    def _apply_all(self) -> None:
        """Apply all pages' collected values to _settings."""
        self._pages["general"].apply_to(self._settings)
        core_cfg = self._core_cfg.copy()
        self._pages["anti-filter"].apply_to(core_cfg)
        self._pages["local-proxy"].apply_to(core_cfg)
        self._settings["core"] = core_cfg
        self._pages["geo-data"].apply_to(self._settings.setdefault("geo", {}))
        self._pages["startup"].apply_to(self._settings.setdefault("startup", {}))
        self._pages["security"].apply_to(self._settings)
        self._pages["language"].apply_to(self._settings)
        # The hotspot page carries no apply_to: its collect() keeps the
        # gateway's own on/off keys, so it is assigned whole, like values().
        self._settings["gateway"] = self._pages["hotspot"].collect()
        self._settings.update(self._pages["places"].collect())
        # updates extra fields are carried through
        self._settings["updates"] = {
            **self._settings.get("updates", {}),
            "check": self._pages["general"].check_updates.isChecked(),
        }

    def _run_async(self, fn, done) -> None:
        worker = Worker(fn)

        def finish(result=None, error=None):
            try:
                self._workers.discard(worker)
                done(result=result, error=error)
            except RuntimeError:
                pass  # the window died between start and delivery

        worker.signals.finished.connect(lambda r: finish(result=r))
        worker.signals.error.connect(lambda e: finish(error=e))
        self._workers.add(worker)
        self.pool.start(worker)

    def values(self) -> dict:
        """Return the current candidate settings (same API as SettingsDialog)."""
        core_cfg = self._core_cfg.copy()
        self._pages["anti-filter"].apply_to(core_cfg)
        self._pages["local-proxy"].apply_to(core_cfg)

        values = {
            "ping_target": self._pages["general"].ping_target.text().strip() or "1.1.1.1",
            "sample_seconds": self._pages["general"].sample_seconds.value(),
            "tun_mtu": self._pages["general"].tun_mtu.value(),
            "log_level": self._pages["general"].log_level.currentText(),
            "killswitch": {"enabled": self._pages["security"].killswitch.isChecked()},
            "strict": self._pages["security"].collect()["strict"],
            "leakcheck": self._pages["security"].collect()["leakcheck"],
            "selfheal": self._pages["security"].collect()["selfheal"],
            "ipv6": self._pages["security"].collect()["ipv6"],
            "speedtest": self._pages["general"].collect()["speedtest"],
            "language": self._pages["language"].language.currentData() or "en",
            "geo": self._pages["geo-data"].collect(),
            "core": core_cfg,
            "startup": self._pages["startup"].collect(),
            **self._pages["places"].collect(),
            "exits": self._pages["exits"].collect(),
            "forwards": self._pages["forwards"].collect(),
            "gateway": self._pages["hotspot"].collect(),
            "updates": {
                **self._settings.get("updates", {}),
                "check": self._pages["general"].check_updates.isChecked(),
            },
        }
        # The firewall group only exists on a platform that supports it, so the
        # key is only emitted there (an unsupported platform never edits it).
        if self._pages["security"].firewall_enabled is not None:
            values["firewall"] = self._pages["security"].collect()["firewall"]
        return values

    def geo_updated(self) -> bool:
        """Whether Update now succeeded while this window was open."""
        return self._pages["geo-data"].geo_updated_flag()

    def restored(self) -> bool:
        """Whether Restore… succeeded while this window was open."""
        return self._pages["backup"].restored_flag()

    def reject(self) -> None:
        """Discard changes on Cancel/Escape."""
        # Restore original settings if needed (for side effects like geo update)
        # Note: geo update and restore already persisted on disk immediately
        super().reject()

