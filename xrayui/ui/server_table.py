"""Server table: model, filter/sort proxy, and the share-link QR dialog.

ProfilePanel (ui/widgets.py) wires these into the actual widget.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from math import inf

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
)

from ..core import geo_exit, localproxies
from ..core.profiles import Profile
from ..i18n import current, ltr, tr
from . import clipboard_bridge
from .flags import flag_icon
from .help import help_html
from .theme import ACCENT, ERR, MUTED, OK, WARN

COLUMNS = ["", "Name", "Used for", "Delay", "Transport", "Subscription", "Type"]
(COL_ACTIVE, COL_NAME, COL_USED, COL_DELAY, COL_TRANSPORT, COL_SUB,
 COL_TYPE) = range(len(COLUMNS))
# Optional columns a viewer can hide from the header's right-click menu.
OPTIONAL_COLUMNS = ((COL_USED, "Used for"), (COL_TRANSPORT, "Transport"),
                    (COL_SUB, "Subscription"), (COL_TYPE, "Type"))

# The colour of a row's mark in the "Used for" column, as "#rrggbb".
MARK_ROLE = Qt.UserRole + 1

# Thresholds match v2rayN's rough real-delay bands.
_OK_MS = 300
_WARN_MS = 800

_EXIT_KEYS = ("country", "exit_ip")

_ROOT = QModelIndex()  # a fresh QModelIndex() per call is a ruff B008 default-arg smell


def _transport_text(p: Profile) -> str:
    proto = (p.protocol or "").lower()
    if proto == "wireguard":
        return "wg"
    if proto == "socks":
        return "socks"
    if proto == "http":
        return "http/tls" if p.security == "tls" else "http"
    if proto == "hysteria2":
        # Hysteria2 runs over QUIC/UDP and has no tcp/ws-style network field:
        # the Profile default ("tcp/none") would claim a transport it never
        # uses. Display-only; the config builder and share links never read this.
        return "hy2"
    return f"{p.network}/{p.security}"


def _column_help(section: int) -> str:
    if section == COL_ACTIVE:
        return help_html(
            tr("A dot marks the server Connect will use."),
            tr("Not sure which one is live? Look for the dot."),
            title=tr("Active"))
    if section == COL_NAME:
        return help_html(
            tr("The server's name. Double-click a row to edit it."),
            tr("Rename \"server-7\" to \"Berlin, fast\" so you know it next week."),
            title=tr("Name"))
    if section == COL_USED:
        return help_html(
            tr("What this server does right now: the main tunnel, a local proxy "
               "port, or the sites you send through it."),
            tr("The colour is the one its line has on the Routes page."),
            title=tr("Used for"))
    if section == COL_DELAY:
        return help_html(
            tr("How long the server took to answer in the last test. Lower is "
               "better; click the header to sort."),
            tr("Under 300 ms feels snappy, over 800 ms feels like wading through honey."),
            title=tr("Delay"))
    if section == COL_TRANSPORT:
        return help_html(
            tr("How the server's traffic is carried and protected, such as "
               "tcp/reality or ws/tls."),
            tr("If one transport is blocked on your network, try a server with "
               "another."),
            title=tr("Transport"))
    if section == COL_SUB:
        return help_html(
            tr("The subscription the server came from, or a dash if you added "
               "it yourself."),
            tr("Find every server one provider gave you."),
            title=tr("Subscription"))
    return help_html(
        tr("The server's protocol, such as vless, vmess or trojan."),
        tr("Handy when a provider says \"use a Trojan server\"."),
        title=tr("Type"))


@dataclass(frozen=True)
class ServerUse:
    """What a server carries besides the main tunnel."""

    port: int = 0    # its local proxy's port, 0 for none
    sites: int = 0   # how many sites go through it
    apps: int = 0    # how many apps go through it
    color: str = ""  # its line's colour on the Routes page, "#rrggbb"


class UsedForDelegate(QStyledItemDelegate):
    """The text of "Used for" with a 3 px colour mark on its leading edge."""

    MARK_W = 3
    GAP = 8  # the edge to the mark, and the mark to the text

    def _inset(self) -> int:
        return self.MARK_W + self.GAP

    def mark_rect(self, option) -> QRect:
        cell = option.rect
        x = (cell.right() - self.GAP - self.MARK_W + 1
             if option.direction == Qt.RightToLeft else cell.left() + self.GAP)
        return QRect(x, cell.top() + 5, self.MARK_W, cell.height() - 10)

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setWidth(size.width() + self._inset())
        return size

    def paint(self, painter, option, index) -> None:
        selected = bool(option.state & QStyle.State_Selected)
        if selected:
            # The inset below would otherwise leave an unselected strip.
            painter.fillRect(option.rect, option.palette.highlight())
        text = type(option)(option)
        if option.direction == Qt.RightToLeft:
            text.rect = option.rect.adjusted(0, 0, -self._inset(), 0)
        else:
            text.rect = option.rect.adjusted(self._inset(), 0, 0, 0)
        super().paint(painter, text, index)
        color = index.data(MARK_ROLE)
        if color:
            # On the selection's blue the main tunnel's own blue would vanish.
            painter.fillRect(self.mark_rect(option),
                             option.palette.highlightedText().color() if selected
                             else QColor(color))


class ProfileTableModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self._profiles: list[Profile] = []
        self._store_order: list[Profile] = []
        self._store_to_row: list[int] = []
        self._row_by_uid: dict[str, int] = {}
        self._active_uid: str | None = None
        self._results: dict[str, dict] = {}
        self._sub_names: dict[str, str] = {}
        # uid -> what else it carries. Set by the window on every reload.
        self._uses: dict[str, ServerUse] = {}

    # -- population ----------------------------------------------------
    def _index_rows(self) -> None:
        row_by_uid: dict[str, int] = {}
        for i, p in enumerate(self._profiles):
            row_by_uid.setdefault(p.uid, i)
        self._row_by_uid = row_by_uid

    def set_profiles(self, profiles: list[Profile], active_uid: str | None) -> None:
        self.beginResetModel()
        self._store_order = list(profiles)
        self._profiles = list(profiles)
        self._store_to_row = list(range(len(profiles)))
        self._index_rows()
        self._active_uid = active_uid
        self.endResetModel()

    def apply_order(self, new_order: list[int]) -> None:
        # Permute source rows relative to store order while preserving selection.
        if len(new_order) != len(self._store_order):
            return
        new_row_of_old = [0] * len(self._profiles)
        for new_row, store_idx in enumerate(new_order):
            old_row = self._store_to_row[store_idx]
            new_row_of_old[old_row] = new_row
        if new_row_of_old == list(range(len(self._profiles))):
            return
        self.layoutAboutToBeChanged.emit()
        self._profiles = [self._store_order[i] for i in new_order]
        for new_row, store_idx in enumerate(new_order):
            self._store_to_row[store_idx] = new_row
        current = self.persistentIndexList()
        self.changePersistentIndexList(
            current,
            [self.index(new_row_of_old[i.row()], i.column()) for i in current])
        self._index_rows()
        self.layoutChanged.emit()

    def _redraw(self) -> None:
        # A plain data refresh, not a structural change: dataChanged (not a
        # begin/endResetModel pair) so the view's selection survives it.
        # _reload_profiles() calls set_results/set_sub_names before
        # set_profiles, and a reset here would clear the selection set_
        # profiles later tries to preserve, before it ever gets a chance to.
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(self.rowCount() - 1, self.columnCount() - 1))

    def set_results(self, results: dict) -> None:
        self._results = dict(results)
        self._redraw()

    def set_sub_names(self, names: dict) -> None:
        self._sub_names = dict(names)
        self._redraw()

    def set_uses(self, uses: dict[str, ServerUse]) -> None:
        """The local proxy and the sites of each server, for "Used for"."""
        self._uses = dict(uses)
        self._redraw()

    def _used_for(self, uid: str) -> str:
        parts = [tr("Main tunnel")] if uid == self._active_uid else []
        use = self._uses.get(uid)
        if use is not None:
            if use.port:
                parts.append(tr("Port {port}", port=use.port))
            if use.sites:
                parts.append(tr("1 site") if use.sites == 1
                             else tr("{count} sites", count=use.sites))
            if use.apps:
                parts.append(tr("1 app") if use.apps == 1
                             else tr("{count} apps", count=use.apps))
        return " · ".join(parts) or "—"

    def _mark(self, uid: str) -> str:
        if uid == self._active_uid:
            return ACCENT
        use = self._uses.get(uid)
        return use.color if use is not None else ""

    def set_active_uid(self, uid: str | None) -> None:
        # Only the ● and "Used for" cells of the old and new active rows
        # change -- no reset, so a multi-selection made for Test/Delete
        # survives.
        old = self._active_uid
        self._active_uid = uid
        for u in (old, uid):
            if not u:
                continue
            row = self.row_of_uid(u)
            if row is not None:
                for col in (COL_ACTIVE, COL_USED):
                    idx = self.index(row, col)
                    self.dataChanged.emit(idx, idx)

    def update_result(
        self, uid: str, delay_ms: float | None, error: str | None, skipped: bool = False,
    ) -> None:
        entry = {"delay_ms": delay_ms, "error": error, "skipped": skipped}
        # The exit is a property of the server, not of one measurement: a
        # failed or skipped run must not wipe what an earlier one learned.
        for key in _EXIT_KEYS:
            if key in self._results.get(uid, {}):
                entry[key] = self._results[uid][key]
        self._results[uid] = entry
        self._row_changed(uid)

    def update_detail(self, uid: str, fields: dict) -> None:
        entry = dict(self._results.get(uid, {}))
        entry.update(fields)
        self._results[uid] = entry
        self._row_changed(uid)

    def _row_changed(self, uid: str) -> None:
        row = self.row_of_uid(uid)
        if row is not None:
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def country_of(self, uid: str) -> str | None:
        return geo_exit.normalize((self._results.get(uid) or {}).get("country"))

    # -- lookups ---------------------------------------------------------
    def profile_at(self, row: int) -> Profile | None:
        return self._profiles[row] if 0 <= row < len(self._profiles) else None

    def row_of_uid(self, uid: str) -> int | None:
        return self._row_by_uid.get(uid)

    def _delay_value(self, uid: str) -> float | None:
        r = self._results.get(uid)
        return r.get("delay_ms") if r else None

    def fastest_uid(self) -> str | None:
        # Skipped and failed profiles both have delay_ms=None, so they're
        # already excluded here without checking "skipped" separately.
        best_uid, best = None, inf
        for p in self._profiles:
            v = self._delay_value(p.uid)
            if v is not None and v < best:
                best, best_uid = v, p.uid
        return best_uid

    def _exit_tooltip(self, result: dict) -> str:
        code = geo_exit.normalize(result.get("country"))
        if not code:
            return tr("Press Test to find out where this server exits")
        country = geo_exit.country_name(code, current())
        ip = result.get("exit_ip")
        if ip:
            return tr("Exits in {country} · {ip}", country=country, ip=ip)
        return tr("Exits in {country}", country=country)

    # -- Qt model interface ------------------------------------------------
    def rowCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self._profiles)

    def columnCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return tr(COLUMNS[section])
        if orientation == Qt.Horizontal and role == Qt.ToolTipRole:
            return _column_help(section)
        return None

    def data_for_profile(self, p: Profile, col: int, role: int = Qt.DisplayRole):
        result = self._results.get(p.uid) or {}

        if role == Qt.UserRole:
            if col == COL_DELAY:
                v = self._delay_value(p.uid)
                return v if v is not None else inf
            return None

        if role == Qt.DisplayRole:
            if col == COL_ACTIVE:
                return "●" if p.uid == self._active_uid else ""
            if col == COL_NAME:
                return p.name
            if col == COL_USED:
                return self._used_for(p.uid)
            if col == COL_TYPE:
                return p.protocol
            if col == COL_TRANSPORT:
                return _transport_text(p)
            if col == COL_SUB:
                return (self._sub_names.get(p.sub_uid) or "—") if p.sub_uid else "—"
            if col == COL_DELAY:
                delay = self._delay_value(p.uid)
                if delay is not None:
                    # Never let the bidi algorithm reorder "84 ms" into
                    # "ms 84" when the app runs in fa (RTL).
                    return ltr(f"{round(delay)} ms")
                if result.get("skipped"):
                    return tr("n/a")
                return tr("Failed") if result.get("error") else "—"
            return None

        if role == Qt.DecorationRole and col == COL_NAME:
            return flag_icon(result.get("country"))

        if role == Qt.ToolTipRole and col == COL_NAME:
            return self._exit_tooltip(result)

        if role == MARK_ROLE and col == COL_USED:
            return self._mark(p.uid) or None

        if role == Qt.ToolTipRole and col == COL_USED:
            use = self._uses.get(p.uid)
            if use is None or not use.port:
                return None
            return tr("Local proxy: {url}", url=localproxies.socks_url(use.port))

        if role == Qt.ToolTipRole and col == COL_DELAY:
            if result.get("error"):
                return result["error"]
            cold = result.get("cold_ms")
            if cold is not None and result.get("delay_ms") is not None:
                return tr("First connection: {time}", time=ltr(f"{round(cold)} ms"))
            return None

        if role == Qt.ForegroundRole and col == COL_DELAY:
            if result.get("skipped"):
                return QColor(MUTED)
            delay = self._delay_value(p.uid)
            if delay is None:
                return QColor(ERR if result.get("error") else MUTED)
            if delay < _OK_MS:
                return QColor(OK)
            if delay < _WARN_MS:
                return QColor(WARN)
            return QColor(ERR)

        if role == Qt.TextAlignmentRole and col in (COL_ACTIVE, COL_DELAY):
            return Qt.AlignCenter

        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = index.row()
        if not (0 <= row < len(self._profiles)):
            return None
        return self.data_for_profile(self._profiles[row], index.column(), role)


class ProfileFilterProxy(QSortFilterProxyModel):
    """Matches name or address (case-insensitive); sorts Delay numerically
    with untested/failed profiles last."""

    def __init__(self) -> None:
        super().__init__()
        self._needle = ""
        # The active user sort, applied to the source rows (see sort()).
        self._sort_column = -1
        self._sort_order = Qt.AscendingOrder

    def set_needle(self, text: str) -> None:
        self._needle = text.strip().lower()
        self.invalidate()

    def filterAcceptsRow(self, source_row, source_parent) -> bool:
        if not self._needle:
            return True
        model = self.sourceModel()
        p = model.profile_at(source_row)
        if p is None:
            return False
        return self._needle in p.name.lower() or self._needle in (p.address or "").lower()

    @property
    def sorted_column(self) -> int:
        return self._sort_column

    def sort(self, column: int, order: Qt.SortOrder = Qt.AscendingOrder) -> None:
        # Pre-computes keys and sorts source rows via apply_order to avoid
        # thousands of Python lessThan comparisons.
        if column < 0:
            self._sort_column = -1
            self.reapply_sort()
            return
        self._sort_column = column
        self._sort_order = order
        if not self.reapply_sort():
            super().sort(column, order)

    def reapply_sort(self) -> bool:
        model = self.sourceModel()
        if model is None:
            return True
        if self._sort_column < 0:
            model.apply_order(list(range(len(model._store_order))))
            return True
        keys = self._snapshot_sort_keys(self._sort_column)
        if keys is None or len(keys) != len(model._store_order):
            return False
        order = sorted(range(len(keys)), key=keys.__getitem__,
                       reverse=self._sort_order == Qt.DescendingOrder)
        model.apply_order(order)
        return True

    def _snapshot_sort_keys(self, column: int) -> list | None:
        model = self.sourceModel()
        if model is None or column < 0:
            return None
        if column == COL_DELAY:
            vals = [model.data_for_profile(p, column, Qt.UserRole)
                    for p in model._store_order]
            return [inf if v is None else v for v in vals]
        if self.sortRole() != Qt.DisplayRole:
            return None
        texts = [model.data_for_profile(p, column, Qt.DisplayRole)
                 for p in model._store_order]
        if not all(isinstance(t, str) for t in texts):
            return None
        # QString orders by UTF-16 code units; compare UTF-16 bytes to match Qt order.
        return [t.encode("utf-16-be") for t in texts]

    def lessThan(self, left, right) -> bool:
        if left.column() == COL_DELAY:
            lv = self.sourceModel().data(left, Qt.UserRole)
            rv = self.sourceModel().data(right, Qt.UserRole)
            return (inf if lv is None else lv) < (inf if rv is None else rv)
        return super().lessThan(left, right)


class QrDialog(QDialog):
    """A share link rendered as a QR code, with a Copy link button."""

    def __init__(self, name: str, link: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("QR — {name}", name=name))
        self._link = link

        # Local import: segno (~8 MB) is only needed to draw this dialog, and
        # this module is imported at startup for the server table itself.
        import segno

        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        buf = io.BytesIO()
        segno.make(link, error="m").save(buf, kind="png", scale=8, border=2)
        pix = QPixmap()
        pix.loadFromData(buf.getvalue(), "PNG")
        self.image_label.setPixmap(pix)

        copy_btn = QPushButton(tr("Copy link"))
        copy_btn.clicked.connect(self._copy)
        close_btn = QPushButton(tr("Close"))
        close_btn.clicked.connect(self.accept)
        close_btn.setDefault(True)
        copy_btn.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(copy_btn)
        row.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(self.image_label)
        layout.addLayout(row)

    def _copy(self) -> None:
        clipboard_bridge.set_text(self._link)
