"""The two places dialogs: "where are you?" and the list of saved places.

NewPlaceDialog is asked when the machine joins a network this computer has
never seen: three big buttons and a line under each saying what it changes.
PlacesPage is the list itself -- rename, the server a place uses, the three
switches, and Forget -- with a plain empty state and one button.

Nothing here is wired into the main window yet; that is a later task.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.profiles import Profile
from ..i18n import current, tr
from .help import set_help
from .mac import Switch

# What each of the three buttons changes, in the user's own words.
_KIND_CHOICES = (
    ("home", "Home",
     "Nothing changes: your own settings stay as they are."),
    ("work", "Work",
     "Nothing changes: your own settings stay as they are."),
    ("public", "Cafe or other public place",
     "Connects by itself, and blocks the internet if the tunnel drops."),
)


class NewPlaceDialog(QDialog):
    """"You are on a new network. Where are you?" One button, one answer."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("New network"))
        self.resize(420, 380)
        self.kind = ""

        head = QLabel(tr("You are on a new network. Where are you?"))
        head.setObjectName("H1")
        head.setWordWrap(True)

        buttons = QVBoxLayout()
        buttons.setSpacing(10)
        self.choices: dict[str, QPushButton] = {}
        for kind, title, changes in _KIND_CHOICES:
            # One control per answer: a big button with the line under it
            # saying what it changes, so nothing has to be hovered to read it.
            choice = QWidget()
            box = QVBoxLayout(choice)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(2)
            button = QPushButton(tr(title))
            button.setMinimumHeight(52)
            button.clicked.connect(lambda _checked, k=kind: self._choose(k))
            set_help(button, tr(changes),
                     tr("You can change it later on the Places page."))
            note = QLabel(tr(changes))
            note.setObjectName("Muted")
            note.setWordWrap(True)
            box.addWidget(button)
            box.addWidget(note)
            self.choices[kind] = button
            buttons.addWidget(choice)
        self.not_now = QPushButton(tr("Not now"))
        self.not_now.clicked.connect(self.reject)
        set_help(self.not_now,
                 tr("Skips this network: sushTun will not ask about it again."),
                 tr("Change your mind later on the Places page."))
        buttons.addWidget(self.not_now, 0, Qt.AlignLeading)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)
        layout.addWidget(head)
        layout.addLayout(buttons)
        layout.addStretch(1)

    def _choose(self, kind: str) -> None:
        self.kind = kind
        self.accept()


class _PlaceCard(QFrame):
    """One saved place: its name, the server it uses, the three switches and
    Forget. Emits `changed` with the whole new place dict, and `forgotten`."""

    changed = Signal(dict)
    forgotten = Signal(str)

    def __init__(self, place: dict, profiles: list[Profile],
                 user_killswitch: bool = False, user_firewall: bool = False,
                 parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.place = dict(place)
        self._profiles = list(profiles or [])
        self._user_killswitch = bool(user_killswitch)
        self._user_firewall = bool(user_firewall)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        self.name_edit = QLineEdit(str(place.get("name") or ""))
        self.name_edit.setAccessibleName(tr("Place name"))
        set_help(self.name_edit,
                 tr("How this place is named in your list. Just for you."),
                 tr("\"Home\" and \"Office\" are easier to find than a network name."))
        self.name_edit.editingFinished.connect(self._emit)
        outer.addWidget(self.name_edit)

        # Filled in after the switches exist: the line names what is on.
        self.what = QLabel("")
        self.what.setObjectName("Muted")
        self.what.setWordWrap(True)

        self.server = QComboBox()
        self.server.addItem(tr("My usual server"), "")
        for profile in self._profiles:
            self.server.addItem(profile.name or profile.address, profile.uid)
        uid = str(place.get("profile_uid") or "")
        if uid and self.server.findData(uid) < 0:
            self.server.addItem(tr("(server no longer there)"), uid)
        self.server.setCurrentIndex(max(self.server.findData(uid), 0))
        self.server.currentIndexChanged.connect(self._emit)
        set_help(self.server,
                 tr("The server this place uses. Leave it on your usual server to "
                    "keep whatever you pick yourself."),
                 tr("A slower server at home, a faster one at work?"))
        outer.addWidget(self.server)
        self._missing = uid and self.server.findData(uid) >= 0 and uid not in {
            p.uid for p in self._profiles}
        self.missing_button = QPushButton(tr("Choose another server"))
        self.missing_button.clicked.connect(self._pick_another)
        set_help(self.missing_button,
                 tr("The server this place used is gone. Pick another one."),
                 tr("Deleted a server? Its place still needs one."))
        self.missing_button.setVisible(bool(self._missing))
        outer.addWidget(self.missing_button)

        self.auto_connect = _switch(tr("Connect by itself here"), place.get("auto_connect"))
        self.auto_connect.toggled.connect(self._emit)
        outer.addWidget(_row(self.auto_connect,
                             tr("Connect by itself here"),
                             tr("Connects as soon as this network appears."),
                             tr("Handy at home: no button to press.")))
        # The user's own Settings already on: a place can never turn one off,
        # so it is shown on and greyed out instead of offering a switch that
        # would do nothing.
        self.killswitch = _switch(tr("Block the internet if the tunnel drops"),
                                  place.get("killswitch") or self._user_killswitch,
                                  locked=self._user_killswitch)
        self.killswitch.toggled.connect(self._emit)
        outer.addWidget(_row(self.killswitch,
                             tr("Block the internet if the tunnel drops"),
                             tr("Nothing leaves this computer except through the tunnel."),
                             tr("A dropped tunnel must not show your real address."),
                             locked=self._user_killswitch))
        self.firewall = _switch(tr("Put the firewall on here"),
                                place.get("firewall") or self._user_firewall,
                                locked=self._user_firewall)
        self.firewall.toggled.connect(self._emit)
        outer.addWidget(_row(self.firewall,
                             tr("Put the firewall on here"),
                             tr("The system itself drops anything that is not on the tunnel."),
                             tr("The strongest guard against a leak."),
                             locked=self._user_firewall))

        # After the switches: the line names what is on.
        outer.insertWidget(2, self.what)
        self._update_what()

        self.forget = QPushButton(tr("Forget"))
        self.forget.clicked.connect(lambda: self.forgotten.emit(str(self.place.get("id"))))
        set_help(self.forget,
                 tr("Removes this place. The network becomes new again."),
                 tr("Moving router? Forget the old place and add the new one."))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.forget)
        outer.addLayout(row)

    def _pick_another(self) -> None:
        # The button only opens the choice: the combo right above it already
        # holds every server, and "My usual server" is the way back.
        self.server.setFocus()
        self.server.showPopup()

    def _update_what(self) -> None:
        """What this place does, named from its own switches."""
        on = [name for name, switch in (
            (tr("Connects by itself here"), self.auto_connect),
            (tr("Blocks the internet if the tunnel drops"), self.killswitch),
            (tr("Puts the firewall on here"), self.firewall)) if switch.isChecked()]
        self.what.setText(tr("Nothing changes: your own settings stay as they are.")
                          if not on else tr("Here: {what}.", what=", ".join(on)))

    def _emit(self) -> None:
        self.place = {**self.place, "name": self.name_edit.text().strip(),
                      "profile_uid": str(self.server.currentData() or ""),
                      "auto_connect": self.auto_connect.isChecked(),
                      "killswitch": self.killswitch.isChecked(),
                      "firewall": self.firewall.isChecked()}
        self._update_what()
        self.changed.emit(dict(self.place))

    def collect(self) -> dict:
        """The place as the controls hold it right now, whether or not a
        signal has been delivered yet."""
        return {**self.place, "name": self.name_edit.text().strip(),
                "profile_uid": str(self.server.currentData() or ""),
                "auto_connect": self.auto_connect.isChecked(),
                "killswitch": self.killswitch.isChecked(),
                "firewall": self.firewall.isChecked()}


def _switch(label: str, value, locked: bool = False) -> Switch:
    switch = Switch()
    switch.setChecked(value is True)
    switch.setAccessibleName(label)
    if locked:
        # On and greyed out: the user's own Settings already has it on, and a
        # place can never turn one of these off.
        switch.setEnabled(False)
    return switch


def _row(switch: Switch, name: str, what: str, example: str,
         locked: bool = False) -> QWidget:
    """One switch with its name in normal text and the explanation under it in
    muted text, exactly like an InsetGroup row: nothing has to be hovered or
    guessed from a bare toggle, and a screen reader reads the same words.

    The row has no background of its own -- the theme's generic QWidget rule
    paints BG over the card's SURFACE, so the strip would show."""
    row = QWidget()
    row.setAttribute(Qt.WA_TranslucentBackground, True)
    row.setStyleSheet("background: transparent;")
    box = QHBoxLayout(row)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(10)
    text = QVBoxLayout()
    text.setSpacing(2)
    title = QLabel(tr(name))
    title.setObjectName("GroupRowLabel")
    title.setWordWrap(True)
    text.addWidget(title)
    note = QLabel(tr(what) + ("" if not locked else "  " + tr("Already on in Settings.")))
    note.setObjectName("GroupRowFootnote")
    note.setWordWrap(True)
    text.addWidget(note)
    box.addLayout(text, 1)
    box.addWidget(switch, 0, Qt.AlignVCenter)
    set_help(switch, what, example, title=tr(name))
    set_help(title, what, example, title=tr(name))
    set_help(note, what, example, title=tr(name))
    return row


class PlacesPage(QWidget):
    """The list of places, with one button when it is empty."""

    changed = Signal(list)

    def __init__(self, profiles: list[Profile] | None = None, parent=None,
                 user_killswitch: bool = False, user_firewall: bool = False) -> None:
        super().__init__()
        self._profiles = list(profiles or [])
        self._user_killswitch = bool(user_killswitch)
        self._user_firewall = bool(user_firewall)
        self._cards: list[_PlaceCard] = []
        self.setLayoutDirection(Qt.RightToLeft if current() == "fa" else Qt.LeftToRight)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(12)

        title = QLabel(tr("Places"))
        title.setObjectName("H1")
        outer.addWidget(title)
        intro = QLabel(tr("What should happen on each network you use."))
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        outer.addWidget(intro)

        # The empty state's own button, and the one that stays for a list
        # that already has places: both are "Add where I am now".
        self.btn_add = QPushButton(tr("Add where I am now"))
        self.btn_add.setObjectName("Primary")
        self.btn_add.clicked.connect(self.addRequested)
        set_help(self.btn_add,
                 tr("Remembers the network you are on right now as a place."),
                 tr("Sit down at a new Wi-Fi and press this once."))
        outer.addWidget(self.btn_add, 0, Qt.AlignLeading)

        # The empty state sits right under the button: one sentence saying
        # what places are for, then nothing else but empty space.
        self.empty = QLabel(tr(
            "No places yet.\n\nA place remembers one network and what should "
            "happen there: which server to use, and whether to connect by "
            "itself."))
        self.empty.setObjectName("Muted")
        self.empty.setWordWrap(True)
        outer.addWidget(self.empty)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        host.setAttribute(Qt.WA_TranslucentBackground, True)
        self._rows = QVBoxLayout(host)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(12)
        area.setWidget(host)
        outer.addWidget(area, 1)

    # -- signals the window wires ----------------------------------------
    addRequested = Signal()

    def set_profiles(self, profiles: list[Profile]) -> None:
        """The servers a place may choose from. A rebuild keeps the cards."""
        self._profiles = list(profiles or [])
        for card in self._cards:
            card.server.clear()
            card.server.addItem(tr("My usual server"), "")
            for profile in self._profiles:
                card.server.addItem(profile.name or profile.address, profile.uid)
            uid = str(card.place.get("profile_uid") or "")
            card.server.setCurrentIndex(max(card.server.findData(uid), 0))

    def set_places(self, items: list[dict]) -> None:
        """Redraw the list. Broken items from a hand-edited file are skipped."""
        while self._rows.count():
            item = self._rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._cards = []
        good = [item for item in (items or []) if isinstance(item, dict)]
        for item in good:
            card = _PlaceCard(item, self._profiles, self._user_killswitch,
                              self._user_firewall)
            card.changed.connect(self._on_changed)
            card.forgotten.connect(self._on_forgotten)
            self._cards.append(card)
            self._rows.addWidget(card)
        self.empty.setVisible(not good)

    def places(self) -> list[dict]:
        """Every place as its controls hold it now."""
        return [card.collect() for card in self._cards]

    def _on_changed(self, place: dict) -> None:
        for card in self._cards:
            if str(card.place.get("id")) == str(place.get("id")):
                card.place = place
        self.changed.emit(self.places())

    def _on_forgotten(self, place_id: str) -> None:
        kept = [c for c in self._cards if str(c.place.get("id")) != place_id]
        self.set_places([c.place for c in kept])
        self.changed.emit(self.places())
