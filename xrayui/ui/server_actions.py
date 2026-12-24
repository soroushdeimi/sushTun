"""The right-click menu on a server row: connect, use it at the same time,
test, share, edit, clone, delete.

Everything the table offered before lives here, grouped; what is new is
"Use at the same time" (a local proxy port, site routes and chains) and
"Connect to this server", which makes a server active and connects in one
click. The menu is built on demand, so a control that cannot apply yet is
disabled with its reason in the tooltip instead of hidden.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..core import chains as chains_mod
from ..core import localproxies, siteroutes
from ..core.profiles import Profile
from ..i18n import tr
from . import clipboard_bridge
from .help import set_help

MIN_PORT, MAX_PORT = 1024, 65535


def _mark_primary(button: QPushButton) -> None:
    button.setObjectName("Primary")
    button.style().unpolish(button)
    button.style().polish(button)


def _buttons(dialog: QDialog, ok_text: str, accept) -> QDialogButtonBox:
    """An OK/Cancel row whose OK is the primary, default button. Every dialog
    here uses the same one, so Enter always means the same thing."""
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.button(QDialogButtonBox.Ok).setText(ok_text)
    box.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
    ok = box.button(QDialogButtonBox.Ok)
    ok.setDefault(True)
    ok.setAutoDefault(True)
    box.button(QDialogButtonBox.Cancel).setAutoDefault(False)
    ok.clicked.connect(accept)
    box.rejected.connect(dialog.reject)
    _mark_primary(ok)
    return box


class LocalProxyDialog(QDialog):
    """A local port for one server: SOCKS5 and HTTP on 127.0.0.1."""

    def __init__(self, profile: Profile, taken: set[int], existing: dict | None = None,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Local proxy — {name}", name=profile.name))
        self.profile = profile
        # This server's own port is not "taken" for it: it may keep it.
        self.taken = set(taken)
        self.existing = existing
        if isinstance(existing, dict) and isinstance(existing.get("port"), int):
            self.taken.discard(existing["port"])
        self.outcome: dict | None = None

        layout = QVBoxLayout(self)
        # The number is a real one, and it follows the field: a literal
        # "{port}" in the note tells the user nothing.
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.PlainText)
        set_help(self.note,
                 tr("A port of its own for this server, so one app can use it while "
                    "everything else keeps the main connection."),
                 tr("Point your download manager at it and the rest stays on the tunnel."))
        layout.addWidget(self.note)

        self.port = QSpinBox()
        self.port.setRange(MIN_PORT, MAX_PORT)
        # An existing port is pre-filled so "Save" means "keep this one";
        # otherwise the first free one is offered.
        current = existing.get("port") if isinstance(existing, dict) else None
        self.port.setValue(current if isinstance(current, int) and 1024 <= current <= 65535
                           else localproxies.first_free_port(self.taken))
        self.port.valueChanged.connect(self._sync_note)
        self._sync_note()
        set_help(self.port,
                 tr("The local port this server listens on, on 127.0.0.1 only. The "
                    "first free one from 10820 is offered."),
                 tr("Leave the offered number unless another program has it."))
        self.copy_btn = QPushButton(tr("Copy address"))
        self.copy_btn.clicked.connect(self._copy)
        set_help(self.copy_btn,
                 tr("Puts both addresses on your clipboard: socks5://127.0.0.1:PORT and "
                    "http://127.0.0.1:PORT."),
                 tr("Paste it into an app that asks for a proxy."))
        row = QHBoxLayout()
        row.addWidget(self.port, 1)
        row.addWidget(self.copy_btn)
        layout.addLayout(row)

        if existing is not None:
            self.remove_btn = QPushButton(tr("Remove"))
            self.remove_btn.clicked.connect(self._remove)
            set_help(self.remove_btn,
                     tr("Drops this port; the server stays in your list."),
                     tr("Retire a port you no longer point an app at."))
            layout.addWidget(self.remove_btn, 0, Qt.AlignLeading)

        layout.addWidget(_buttons(self, tr("Add") if existing is None else tr("Save"),
                                  self._accept))

    def _sync_note(self) -> None:
        self.note.setText(tr(
            "Apps on this computer use it as socks5://127.0.0.1:{port}, or as an HTTP "
            "proxy on the same port. No password: only this computer can reach it.",
            port=self.port.value()))

    def _copy(self) -> None:
        clipboard_bridge.set_text("\n".join((localproxies.socks_url(self.port.value()),
                                             localproxies.http_url(self.port.value()))))

    def _remove(self) -> None:
        self.remove = True
        self.outcome = {"remove": self.profile.uid}
        self.accept()

    def _accept(self) -> None:
        if self.port.value() in self.taken:
            QMessageBox.warning(self, tr("Local proxy"),
                                tr("Port {port} is already in use.", port=self.port.value()))
            return
        self.outcome = {"port": self.port.value(), "profile_uid": self.profile.uid,
                        "enabled": True}
        self.accept()


class SiteRoutesDialog(QDialog):
    """Sites that always leave through one server, one per line."""

    def __init__(self, profile: Profile, owners: dict[str, Profile],
                 routes: list[siteroutes.SiteRoute], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Send sites through {name}", name=profile.name))
        self.profile = profile
        self.owners = owners
        self.routes = routes
        self.outcome: dict | None = None

        layout = QVBoxLayout(self)
        hint = QLabel(tr("One site per line. A pasted link keeps its address; every "
                         "other site is untouched."))
        hint.setWordWrap(True)
        set_help(hint,
                 tr("The sites listed here always leave through this server; every "
                    "other site stays as your routing decides."),
                 tr("Add the sites that only open from this country."))
        layout.addWidget(hint)
        self.sites = QPlainTextEdit()
        self.sites.setPlaceholderText("example.com\nhttps://news.example.com/page")
        self.sites.setLayoutDirection(Qt.LeftToRight)
        set_help(self.sites,
                 tr("The sites that leave through this server, one per line. Paste "
                    "links or plain addresses; both work."),
                 tr("Paste a whole list from a note and trim it here."))
        layout.addWidget(self.sites)
        # Whose each pasted site already is: a site belongs to one server only.
        self.owner = QLabel("")
        self.owner.setObjectName("Muted")
        self.owner.setWordWrap(True)
        set_help(self.owner,
                 tr("A site belongs to one server only, so any one another server "
                    "already has is named here and offered to move."),
                 tr("Two servers both claim a site? Move it to the one you want."))
        layout.addWidget(self.owner)
        self.sites.textChanged.connect(self._update_owner)
        saved = [d for route in routes if route.profile is not None
                 and route.profile.uid == profile.uid for d in route.domains]
        self.had_sites = bool(saved)
        if saved:
            self.sites.setPlainText("\n".join(saved))
        self._update_owner()

        # A server that already has sites gets "Save": an empty list there
        # removes them instead of being refused.
        layout.addWidget(_buttons(self, tr("Save") if saved else tr("Add"),
                                  self._accept))

    def _domains(self) -> list[str]:
        return siteroutes.normalise_domains(self.sites.toPlainText().splitlines())

    def _update_owner(self) -> None:
        clash = next((d for d in self._domains() if d in self.owners), None)
        if clash is None:
            self.owner.setText("")
            return
        owner = self.owners[clash]
        self.owner.setText(tr("{site} already goes through {owner}. Saving moves it "
                              "here.",
                              site=clash, owner=owner.name or owner.address))

    def _accept(self) -> None:
        domains = self._domains()
        if not domains and not self.had_sites:
            QMessageBox.warning(self, tr("Send sites through"), tr("Write at least one site."))
            return
        self.outcome = {"profile_uid": self.profile.uid, "domains": domains,
                        "enabled": True}
        self.accept()


class ChainDialog(QDialog):
    """Add this server to an existing chain, or start a new one with it."""

    def __init__(self, profile: Profile, chains: list[chains_mod.Chain],
                 profiles: list[Profile], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Add to a chain"))
        self.profile = profile
        self.chains = list(chains)
        self.profiles = profiles
        self.outcome: tuple[str, str] | None = None

        layout = QVBoxLayout(self)
        self.chain = QComboBox()
        self.chain.addItem(tr("New chain with this server"), "")
        for item in self.chains:
            self.chain.addItem(item.name or tr("Unnamed"), item.uid)
        set_help(self.chain,
                 tr("The chain to add this server to as the last hop, or a new chain "
                    "that starts with it."),
                 tr("A relay inside the country first, then this server abroad."))
        layout.addWidget(self.chain)
        self.problems = QLabel("")
        self.problems.setObjectName("Muted")
        self.problems.setWordWrap(True)
        set_help(self.problems,
                 tr("What stops this chain from working, if anything."),
                 tr("A hop with no address? It is named here."))
        layout.addWidget(self.problems)
        self.chain.currentIndexChanged.connect(lambda _i: self._show_problems())
        self.add_btn = _buttons(self, tr("Add"), self._accept)
        self._show_problems()

    def _hops(self) -> list[str]:
        """The chain as it would be *with* this server as the last hop."""
        uid = self.chain.currentData()
        chain = next((c for c in self.chains if c.uid == uid), None)
        return (list(chain.hops) if chain else []) + [self.profile.uid]

    def _show_problems(self) -> None:
        problems = chains_mod.validate(chains_mod.Chain(hops=self._hops()), self.profiles)
        self.problems.setText("\n".join(problems))
        self.add_btn.setEnabled(not problems)

    def _accept(self) -> None:
        self.outcome = (self.chain.currentData(), self.profile.uid)
        self.accept()
