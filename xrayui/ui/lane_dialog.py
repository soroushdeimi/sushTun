"""Adding a tunnel: read the file the user picked, and save what it became.

One dialog for both kinds. A `.conf` with an [Interface] section is a
WireGuard lane (`core/lanes/wgconf.py` parses it); a `.ovpn` is an OpenVPN
lane (`core/lanes/ovpn.py`). The file is read once, on the UI thread's caller
side, and only the parsed profile is kept -- the original text never goes
into the record, because the user's file may move or change under us.

What the file holds that the lane does not use (`dropped`, `problems`, the
notes) is shown in plain words, and the ranges come with a tick each, so a
full-tunnel file asks one question instead of guessing: only the ranges the
user picks go through it.

Never shown or logged: a private key, a password.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.lanes import ovpn, wgconf
from ..core.lanes import store as store_mod
from ..i18n import ltr, tr
from .help import set_help
from .workers import Worker

KIND_WIREGUARD = "wireguard"
KIND_OPENVPN = "openvpn"

# What a file with [Interface] is, and what a .ovpn is.
_WG_SUFFIX = ".conf"
_OVPN_SUFFIX = ".ovpn"

_FILTER = "Tunnels (*.conf *.ovpn);;All files (*)"

# A file the user picks or drags in is read once, off the UI thread, and never
# executed. At most this big: a bigger one is refused with a word rather than
# read to the end.
MAX_FILE_BYTES = 1024 * 1024


def is_tunnel_file(path: Path) -> bool:
    """True for a file this dialog reads: a `.conf` with an [Interface]
    section, or a `.ovpn`. Nothing else opens here. Never raises: a path that
    is gone, a directory, or a file over `MAX_FILE_BYTES` is not one."""
    if path.suffix.lower() not in (_WG_SUFFIX, _OVPN_SUFFIX):
        return False
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return False
        return bool(kind_of(path, path.read_text(encoding="utf-8",
                                                 errors="replace")))
    except OSError:
        return False


def read_file_async(path: Path, done) -> Worker:
    """Read *path* once off the UI thread, and hand the `Parsed` to *done*.

    The read is the only part that blocks; *done* runs on the UI thread, the
    same way every other background read in this app is delivered. A file
    that is gone, unreadable or too big comes back as `Parsed.error`, never
    as an exception -- a hostile file must not raise out of a Qt slot. The
    worker is handed back so the caller keeps it alive until the result
    lands: the pool drops a QRunnable nothing holds."""
    worker = Worker(lambda: read_file(path))
    worker.signals.finished.connect(done)
    QThreadPool.globalInstance().start(worker)
    return worker


@dataclass
class Parsed:
    """One picked file, read once. `kind` is "" when nothing in it says."""

    path: Path = Path()
    kind: str = ""
    text: str = ""
    name: str = ""
    # wgconf.WgConf or ovpn.OvpnProfile, or None when the file could not be read.
    profile: object = None
    error: str = ""
    ranges: list[str] = field(default_factory=list)
    dropped: list[tuple[str, str]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    needs_auth: bool = False
    full_tunnel: bool = False
    server: str = ""


def kind_of(path: Path, text: str = "") -> str:
    """WireGuard for a `.conf` with an [Interface], OpenVPN for a `.ovpn`.
    A `.conf` with no [Interface] is neither, and says so."""
    suffix = path.suffix.lower()
    if suffix == _OVPN_SUFFIX:
        return KIND_OPENVPN
    if suffix == _WG_SUFFIX:
        return KIND_WIREGUARD if "[interface]" in text.lower() else ""
    return ""


def read_file(path: Path) -> Parsed:
    """Read one file once, size-limited. Never raises: a hostile file is an
    error string, not a traceback."""
    out = Parsed(path=path, name=path.stem)
    try:
        size = path.stat().st_size
    except OSError as exc:
        out.error = str(exc)
        return out
    if size > MAX_FILE_BYTES:
        out.error = tr("That file is too big to read ({mb} MB).",
                       mb=round(size / (1024 * 1024)))
        return out
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        out.error = str(exc)
        return out
    out.text = text
    out.kind = kind_of(path, text)
    if not out.kind:
        out.error = tr("This is not a .conf with an [Interface] or a .ovpn.")
        return out
    try:
        if out.kind == KIND_WIREGUARD:
            conf = wgconf.parse(text, name=out.name)
            out.profile = conf
            out.problems = list(conf.problems)
            out.dropped = list(conf.dropped)
            out.full_tunnel = wgconf.is_full_tunnel(conf)
            out.ranges = wgconf.allowed_cidrs(conf)
            peers = conf.peers
            if peers:
                out.server = peers[0].endpoint_host or ""
            if not peers:
                out.error = tr("The file has no [Peer] section.")
        else:
            profile = ovpn.parse(text, base_dir=str(path.parent), name=out.name)
            out.profile = profile
            out.problems = list(profile.problems)
            out.dropped = list(profile.dropped)
            out.notes = list(profile.missing_files and
                             [tr("Missing file: {name}", name=name)
                              for name in profile.missing_files] or [])
            out.ranges = list(profile.routes)
            out.needs_auth = profile.needs_auth
            out.full_tunnel = bool(profile.redirect_gateway)
            if profile.remotes:
                out.server = profile.remotes[0].host
    except ValueError as exc:
        out.error = str(exc)
    return out


class LaneDialog(QDialog):
    """Name, server, ranges with a tick each, and the credentials.

    Accepting saves a `LaneRecord` (see `result()`); the ranges the user did
    not tick are simply not asked for, so a full-tunnel file carries only
    what they picked.
    """

    saved = Signal(object)   # the LaneRecord

    def __init__(self, parsed: Parsed | None = None,
                 record: store_mod.LaneRecord | None = None,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Add a tunnel"))
        self.resize(480, 560)
        self._record = record
        self._parsed = parsed if parsed is not None else Parsed()
        self.result_record: store_mod.LaneRecord | None = None
        # The file being read, and the worker reading it: one file is read
        # once, and the worker is kept until its result lands (a QRunnable the
        # pool drops as soon as nothing holds it).
        self._read_path: Path | None = None
        self._read_worker = None

        outer = QVBoxLayout(self)
        outer.setSpacing(10)

        head = QHBoxLayout()
        self.file_label = QLabel(self._file_text())
        self.file_label.setWordWrap(True)
        self.file_label.setObjectName("Muted")
        head.addWidget(self.file_label, 1)
        pick = QPushButton(tr("Choose file…"))
        pick.clicked.connect(self.pick_file)
        set_help(pick,
                 tr("Reads a WireGuard .conf or an OpenVPN .ovpn. The file is "
                    "read once; only what the lane needs is kept."),
                 tr("Your provider sent you a file? Choose it here."))
        head.addWidget(pick)
        outer.addLayout(head)

        body = QScrollArea()
        body.setWidgetResizable(True)
        body.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        body.setWidget(inner)
        form = QVBoxLayout(inner)
        form.setSpacing(8)

        self.name = QLineEdit(record.name if record else (self._parsed.name or ""))
        set_help(self.name,
                 tr("The name this tunnel gets on the Routes page and in the list."),
                 tr("Call it \"Office\" so you know which one it is."))
        form.addWidget(self.name)

        self.server = QLineEdit(record.server_ip if record else self._parsed.server)
        self.server.setLayoutDirection(Qt.LeftToRight)
        set_help(self.server,
                 tr("The address the tunnel dials. Read from the file when it "
                    "names one; type it when it does not."),
                 tr("The address your provider's file has."))
        form.addWidget(self.server)

        # Ranges, with a tick each.
        ranges_box = QVBoxLayout()
        ranges_box.setSpacing(4)
        self._range_rows: list[tuple[QCheckBox, str]] = []
        self.ranges_title = QLabel(tr("Ranges that go through this tunnel"))
        set_help(self.ranges_title,
                 tr("Only these ranges use the tunnel. Everything else keeps "
                    "the main connection, so a full-tunnel file carries just "
                    "what you tick."),
                 tr("Tick the networks you want on the other side."))
        ranges_box.addWidget(self.ranges_title)
        self.ranges_host = QVBoxLayout()
        self.ranges_host.setSpacing(4)
        ranges_box.addLayout(self.ranges_host)
        self.no_ranges = QLabel(tr("This file names no range. Type one below."))
        self.no_ranges.setObjectName("Muted")
        self.no_ranges.setWordWrap(True)
        ranges_box.addWidget(self.no_ranges)
        self.range_edit = QLineEdit()
        self.range_edit.setLayoutDirection(Qt.LeftToRight)
        self.range_edit.setPlaceholderText("10.20.0.0/16")
        self.range_add = QPushButton(tr("Add"))
        self.range_add.clicked.connect(self._add_range)
        add_row = QHBoxLayout()
        add_row.addWidget(self.range_edit, 1)
        add_row.addWidget(self.range_add)
        ranges_box.addLayout(add_row)
        self.range_error = QLabel("")
        self.range_error.setObjectName("Muted")
        self.range_error.setWordWrap(True)
        ranges_box.addWidget(self.range_error)
        form.addLayout(ranges_box)

        # What the file held that the lane does not use, in plain words.
        self.notes_label = QLabel("")
        self.notes_label.setWordWrap(True)
        self.notes_label.setObjectName("Muted")
        form.addWidget(self.notes_label)

        # Credentials, only when the file asks for them.
        self.user = QLineEdit(record.username if record else "")
        self.password = QLineEdit(record.password if record else "")
        self.password.setEchoMode(QLineEdit.Password)
        for widget, what, example in (
            (self.user, tr("The user name the server checks."),
             tr("The one your provider gave you.")),
            (self.password, tr("The password the server checks. It is stored on "
                               "this computer and never shown again."),
             tr("Leave it empty if your provider's file carries no password.")),
        ):
            widget.setLayoutDirection(Qt.LeftToRight)
            set_help(widget, what, example)
        self.credentials = QFrame()
        cred = QVBoxLayout(self.credentials)
        cred.setContentsMargins(0, 0, 0, 0)
        cred.setSpacing(6)
        cred.addWidget(QLabel(tr("Login")))
        cred.addWidget(self.user)
        cred.addWidget(self.password)
        self.credentials.setVisible(self._parsed.needs_auth
                                    or (record is not None and record.kind == "openvpn"))
        form.addWidget(self.credentials)

        # A WireGuard .conf used to become a main server in the Servers list.
        # Both are still possible, and the choice is one of these two. The
        # default follows the record: editing one keeps what it is, and a new
        # one starts on what the Import action did -- a main server.
        self.as_main = QRadioButton(tr("Use as main server"))
        self.beside_main = QRadioButton(tr("Use beside the main server"))
        self.as_main.setChecked(record is None)
        set_help(self.as_main,
                 tr("Replaces the main server: the Servers list gets this one, "
                    "and everything that is not routed elsewhere uses it."),
                 tr("Your provider's file is the server you want everywhere?"))
        set_help(self.beside_main,
                 tr("Keeps the main server and adds this tunnel beside it: it "
                    "carries only the ranges you tick."),
                 tr("A second tunnel for one network, next to the main one."))
        self.use_box = QFrame()
        use = QVBoxLayout(self.use_box)
        use.setContentsMargins(0, 0, 0, 0)
        use.setSpacing(6)
        use.addWidget(self.as_main)
        use.addWidget(self.beside_main)
        self.use_box.setVisible(False)
        form.addWidget(self.use_box)

        outer.addWidget(body, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("Add") if record is None
                                                    else tr("Save"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        ok = buttons.button(QDialogButtonBox.Ok)
        ok.setDefault(True)
        ok.setAutoDefault(True)
        buttons.button(QDialogButtonBox.Cancel).setAutoDefault(False)
        ok.clicked.connect(self._accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self._fill_ranges(record)
        self._show_notes()

    # -- the file ---------------------------------------------------------
    def _file_text(self) -> str:
        if self._record is not None:
            return tr("Editing {name}", name=self._record.name or self._record.uid)
        if self._parsed.path == Path():  # an empty Path is truthy
            return tr("No file chosen yet.")
        return ltr(str(self._parsed.path))

    def open_file(self, path: Path | str) -> None:
        """Read *path* once, off the UI thread, and take it in.

        The window calls this for a file the user dropped or picked; the
        dialog's own Choose button goes through `pick_file()`. Every read is
        this one: the file is read once, and never read again after that.
        """
        path = Path(path)
        if self._read_path == path:
            return  # the same file twice is one read
        self._read_path = path
        # A read still in flight is dropped with its result: the callback
        # carries the path it read, so a late one finds nothing to do.
        self._read_worker = read_file_async(path, lambda parsed: self._on_read(path, parsed))

    def pick_file(self) -> None:
        """Choose a file with the file dialog, then read it as `open_file`
        does."""
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(self, tr("Add a tunnel"), "", _FILTER)
        if path:
            self.open_file(Path(path))

    def _on_read(self, path: Path, parsed: Parsed) -> None:
        """The read landed: show the file, its ranges and what it needs.

        A read that lands after the user chose another file is dropped: the
        path it read is not the one the dialog shows any more."""
        if path != self._read_path:
            return
        self._parsed = parsed
        self.file_label.setText(self._file_text())
        if not parsed.error:
            self.name.setText(parsed.name or self.name.text())
            self.server.setText(parsed.server or self.server.text())
            self.credentials.setVisible(parsed.needs_auth)
            # The choice only exists for a WireGuard file: an OpenVPN one
            # always runs beside the main server.
            self.use_box.setVisible(parsed.kind == KIND_WIREGUARD
                                    and self._record is None)
            self._fill_ranges(None)
        else:
            # Nothing of an earlier file may stay beside the refusal.
            self._fill_ranges(None)
            self.no_ranges.hide()
            self.use_box.setVisible(False)
        self._show_notes()

    # -- the ranges -------------------------------------------------------
    def _fill_ranges(self, record: store_mod.LaneRecord | None) -> None:
        while self.ranges_host.count():
            item = self.ranges_host.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._range_rows = []
        wants = list(record.wants) if record is not None else list(self._parsed.ranges)
        if not wants:
            self.no_ranges.show()
            self.ranges_title.hide()
            return
        self.no_ranges.hide()
        self.ranges_title.show()
        for text in wants:
            box = QCheckBox(ltr(text))
            box.setChecked(True)
            self.ranges_host.addWidget(box)
            self._range_rows.append((box, text))

    def _add_range(self) -> None:
        text = self.range_edit.text().strip()
        if not text:
            return
        try:
            import ipaddress

            net = ipaddress.ip_network(text, strict=False)
        except ValueError:
            self.range_error.setText(tr("{text} is not a range like 10.20.0.0/16.",
                                        text=ltr(text)))
            return
        self.range_error.setText("")
        self.range_edit.clear()
        box = QCheckBox(ltr(str(net)))
        box.setChecked(True)
        self.ranges_host.addWidget(box)
        self._range_rows.append((box, str(net)))
        self.no_ranges.hide()
        self.ranges_title.show()

    def _chosen_ranges(self) -> list[str]:
        return [text for box, text in self._range_rows if box.isChecked()]

    def _show_notes(self) -> None:
        """What the file held that this lane does not use, in plain words.
        No key and no password is ever in any of these strings."""
        if self._parsed.error:
            self.notes_label.setText(self._parsed.error)
            self.notes_label.setVisible(True)
            return
        notes: list[str] = list(self._parsed.problems)
        notes.extend(self._parsed.notes)
        for key, why in self._parsed.dropped:
            notes.append(tr("{key} — {why}", key=key, why=why))
        if self._parsed.full_tunnel:
            notes.insert(0, tr("This file would carry everything. Only the ranges "
                               "you tick go through it."))
        self.notes_label.setText("\n".join(notes))
        self.notes_label.setVisible(bool(notes))

    # -- saving -----------------------------------------------------------
    def result(self) -> store_mod.LaneRecord | None:
        """The record the dialog would save, or None when it cannot."""
        record = self._record if self._record is not None else store_mod.LaneRecord()
        record.kind = self._parsed.kind or (self._record.kind if self._record else "")
        if not record.kind:
            return None
        record.name = self.name.text().strip() or record.name or record.uid
        record.file = str(self._parsed.path) if self._parsed.path else record.file
        record.wants = self._chosen_ranges()
        record.server_ip = self.server.text().strip()
        record.username = self.user.text().strip()
        record.password = self.password.text()
        if isinstance(self._parsed.profile, ovpn.OvpnProfile):
            record.profile = {"ovpn": _ovpn_text(self._parsed.profile)}
        elif self._parsed.text:
            record.profile = {"conf": self._parsed.text}
        return record

    def _needs_credentials(self, record: store_mod.LaneRecord) -> bool:
        """An OpenVPN file with `auth-user-pass` checks a name and a password.
        A saved record holds no parsed profile, so its own kind decides."""
        if self._parsed.needs_auth:
            return True
        return record.kind == KIND_OPENVPN

    @property
    def as_main_server(self) -> bool:
        """True when the user chose "Use as main server" for a WireGuard file:
        the Servers list gets it, exactly as the existing Import did. Only a
        WireGuard file can be one -- an OpenVPN file always runs beside the
        main server, whatever the button says."""
        return (self.as_main.isChecked()
                and self._parsed.kind == KIND_WIREGUARD)

    def _accept(self) -> None:
        if self._parsed.error:
            QMessageBox.warning(self, tr("Add a tunnel"), self._parsed.error)
            return
        record = self.result()
        if record is None:
            QMessageBox.warning(self, tr("Add a tunnel"),
                                tr("Choose a .conf with an [Interface] or a .ovpn."))
            return
        if self.as_main_server:
            # A main server carries everything the tunnel does not route
            # elsewhere: no range is asked of it, and the ranges ticked in
            # the dialog are simply not part of it.
            record.wants = []
        elif not record.wants:
            QMessageBox.warning(self, tr("Add a tunnel"),
                                tr("Tick at least one range, or add one."))
            return
        if self._needs_credentials(record) and not (
                record.username and record.password):
            QMessageBox.warning(self, tr("Add a tunnel"),
                                tr("This tunnel needs a user name and a password."))
            return
        self.result_record = record
        self.saved.emit(record)
        self.accept()


def _ovpn_text(profile: ovpn.OvpnProfile) -> str:
    """The .ovpn as stored: the text is not kept, so the record holds what
    the parsed profile says and nothing else."""
    return profile.name
