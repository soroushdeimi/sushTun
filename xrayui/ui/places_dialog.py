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

    def __init__(self, place: dict, profiles: list[Profile], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.place = dict(place)
        self._profiles = list(profiles or [])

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

        what = QLabel(_kind_sentence(place.get("kind") or ""))
        what.setObjectName("Muted")
        what.setWordWrap(True)
        outer.addWidget(what)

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
                             tr("Connects as soon as this network appears."),
                             tr("Handy at home: no button to press.")))
        self.killswitch = _switch(tr("Block the internet if the tunnel drops"),
                                  place.get("killswitch"))
        self.killswitch.toggled.connect(self._emit)
        outer.addWidget(_row(self.killswitch,
                             tr("Nothing leaves this computer except through the tunnel."),
                             tr("A dropped tunnel must not show your real address.")))
        self.firewall = _switch(tr("Put the firewall on here"), place.get("firewall"))
        self.firewall.toggled.connect(self._emit)
        outer.addWidget(_row(self.firewall,
                             tr("The system itself drops anything that is not on the tunnel."),
                             tr("The strongest guard against a leak.")))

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

    def _emit(self) -> None:
        self.place = {**self.place, "name": self.name_edit.text().strip(),
                      "profile_uid": str(self.server.currentData() or ""),
                      "auto_connect": self.auto_connect.isChecked(),
                      "killswitch": self.killswitch.isChecked(),
                      "firewall": self.firewall.isChecked()}
        self.changed.emit(dict(self.place))

    def collect(self) -> dict:
        """The place as the controls hold it right now, whether or not a
        signal has been delivered yet."""
        return {**self.place, "name": self.name_edit.text().strip(),
                "profile_uid": str(self.server.currentData() or ""),
                "auto_connect": self.auto_connect.isChecked(),
                "killswitch": self.killswitch.isChecked(),
                "firewall": self.firewall.isChecked()}


def _switch(label: str, value) -> Switch:
    switch = Switch()
    switch.setChecked(value is True)
    switch.setAccessibleName(label)
    return switch


def _row(switch: Switch, what: str, example: str) -> QWidget:
    """One switch with its own words beside it: a screen reader and a hover
    read the same sentence, and nothing has to be guessed from a bare toggle."""
    row = QWidget()
    box = QHBoxLayout(row)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(10)
    text = QLabel(tr(what))
    text.setWordWrap(True)
    box.addWidget(text, 1)
    box.addWidget(switch, 0, Qt.AlignVCenter)
    set_help(switch, what, example, title=tr(what))
    set_help(text, what, example, title=tr(what))
    return row


def _kind_sentence(kind: str) -> str:
    """One plain line saying what this kind of place does."""
    for key, _title, changes in _KIND_CHOICES:
        if key == kind:
            return tr(changes)
    return tr("A place you named yourself.")


class PlacesPage(QWidget):
    """The list of places, with one button when it is empty."""

    changed = Signal(list)

    def __init__(self, profiles: list[Profile] | None = None, parent=None) -> None:
        super().__init__()
        self._profiles = list(profiles or [])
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

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        self._rows = QVBoxLayout(host)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(12)
        area.setWidget(host)
        outer.addWidget(area, 1)

        self.empty = QLabel(tr("No places yet."))
        self.empty.setObjectName("Muted")
        self.empty.setWordWrap(True)
        outer.addWidget(self.empty)
        outer.addStretch(1)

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
            card = _PlaceCard(item, self._profiles)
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
