"""The two places widgets: "where are you?" and the saved-places list.

Built offscreen in both languages; every button is clicked for real, never
asserted from a double. The page is not wired into the main window yet, so
the signals it emits are the contract a later task will read.
"""
from __future__ import annotations

import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from xrayui.core import places  # noqa: E402
from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.i18n import set_language  # noqa: E402
from xrayui.ui.help import is_help  # noqa: E402
from xrayui.ui.mac import Switch  # noqa: E402
from xrayui.ui.places_dialog import NewPlaceDialog, PlacesPage  # noqa: E402

HOME = Profile(uid="home1", name="Home", protocol="vless", address="h.example",
               port=443, id="u")
CAFE = Profile(uid="cafe1", name="Cafe", protocol="vless", address="c.example",
               port=443, id="u")

SAVED = {"id": "1", "name": "Home", "kind": "home", "networks": ["fp1"],
         "profile_uid": "", "auto_connect": False, "killswitch": False,
         "firewall": False}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


def _buttons(widget):
    return [b for b in widget.findChildren(QPushButton) if b.isVisible()]


# -- NewPlaceDialog ----------------------------------------------------------
def test_the_dialog_asks_the_question_and_offers_three_places(qapp):
    dlg = NewPlaceDialog()
    dlg.show()
    qapp.processEvents()
    try:
        head = next(w for w in dlg.findChildren(QLabel)
                    if "Where are you?" in w.text())
        assert head.text() == "You are on a new network. Where are you?"
        texts = [b.text() for b in _buttons(dlg)]
        assert texts[:3] == ["Home", "Work", "Cafe or other public place"]
        assert texts[-1] == "Not now"
    finally:
        dlg.close()


def test_every_choice_button_says_what_it_changes(qapp):
    dlg = NewPlaceDialog()
    try:
        for kind, button in dlg.choices.items():
            assert is_help(button.toolTip()), kind
            assert "Connects by itself" in button.toolTip() or \
                "Nothing changes" in button.toolTip(), kind
        assert is_help(dlg.not_now.toolTip())
    finally:
        dlg.close()


@pytest.mark.parametrize("kind", ["home", "work", "public"])
def test_a_click_answers_and_closes(qapp, kind):
    dlg = NewPlaceDialog()
    try:
        dlg.choices[kind].click()
        assert dlg.kind == kind
        assert dlg.result() == 1  # accepted
    finally:
        dlg.close()


def test_not_now_is_a_refusal_with_no_answer(qapp):
    dlg = NewPlaceDialog()
    try:
        dlg.not_now.click()
        assert dlg.kind == ""
        assert dlg.result() == 0  # rejected
    finally:
        dlg.close()


def test_the_public_answer_carries_the_default_of_a_public_place(qapp):
    # The line under the button is the promise; core.places must keep it.
    assert places.defaults("public")["auto_connect"] is True
    assert places.defaults("public")["killswitch"] is True
    assert places.defaults("home") == {"auto_connect": False, "killswitch": False,
                                       "firewall": False}


def test_the_dialog_builds_in_persian(qapp):
    set_language("fa")
    qapp.setLayoutDirection(Qt.RightToLeft)
    try:
        dlg = NewPlaceDialog()
        dlg.show()
        qapp.processEvents()
        try:
            assert dlg.windowTitle() == "شبکهٔ جدید"
            assert dlg.choices["home"].text() == "خانه"
            assert dlg.not_now.text() == "بعداً"
            assert dlg.layoutDirection() == Qt.RightToLeft
        finally:
            dlg.close()
    finally:
        set_language("en")
        qapp.setLayoutDirection(Qt.LeftToRight)


# -- PlacesPage: the empty state --------------------------------------------
def test_an_empty_page_says_so_and_offers_the_one_button(qapp):
    page = PlacesPage()
    page.show()
    qapp.processEvents()
    try:
        assert page.empty.text().startswith("No places yet.")
        assert "which server to use" in page.empty.text()  # what places are for
        assert page.empty.isVisible()
        assert page.btn_add.text() == "Add where I am now"
        assert is_help(page.btn_add.toolTip())
        fired: list = []
        page.addRequested.connect(lambda: fired.append("add"))
        page.btn_add.click()
        assert fired == ["add"]
    finally:
        page.close()


def test_the_empty_state_disappears_once_a_place_exists(qapp):
    page = PlacesPage()
    page.show()
    qapp.processEvents()
    try:
        page.set_places([dict(SAVED)])
        qapp.processEvents()
        assert not page.empty.isVisible()
        assert page.btn_add.isVisible()  # the same button stays for a new place
        assert len(page.places()) == 1
    finally:
        page.close()


# -- PlacesPage: one card per place -----------------------------------------
def test_a_card_shows_the_name_and_the_three_switches(qapp):
    page = PlacesPage([HOME, CAFE])
    page.set_places([dict(SAVED, name="Home", killswitch=True, firewall=True)])
    try:
        card = page._cards[0]
        assert card.name_edit.text() == "Home"
        assert card.auto_connect.isChecked() is False
        assert card.killswitch.isChecked() is True
        assert card.firewall.isChecked() is True
        # Every switch has its own name and its own explanation on the card:
        # nothing extra is needed to say what is on.
        assert card.auto_connect.accessibleName() == "Connect by itself here"
        assert card.killswitch.accessibleName() == \
            "Block the internet if the tunnel drops"
        assert card.firewall.accessibleName() == "Put the firewall on here"
        notes = [w.text() for w in card.findChildren(QLabel)
                 if w.objectName() == "GroupRowFootnote"]
        assert notes == ["Connects as soon as this network appears.",
                         "Nothing leaves this computer except through the tunnel.",
                         "The system itself drops anything that is not on the tunnel."]
    finally:
        page.close()


def test_the_rows_have_no_background_of_their_own(qapp):
    """The theme's generic QWidget rule paints BG over the card's SURFACE, so
    a row that keeps its own background shows a darker strip."""
    page = PlacesPage([HOME])
    page.set_places([dict(SAVED)])
    try:
        rows = [w for w in page._cards[0].findChildren(QWidget)
                if w.objectName() == "" and w.layout() is not None
                and any(isinstance(child, Switch) for child in w.findChildren(Switch))]
        assert rows, "no switch row found"
        for row in rows:
            assert row.testAttribute(Qt.WA_TranslucentBackground), row
    finally:
        page.close()


def test_a_switch_already_on_in_settings_is_on_and_greyed(qapp):
    page = PlacesPage([HOME], user_killswitch=True, user_firewall=True)
    page.set_places([dict(SAVED, killswitch=False, firewall=False)])
    try:
        card = page._cards[0]
        # A place can never turn one of these off.
        assert card.killswitch.isChecked() and not card.killswitch.isEnabled()
        assert card.firewall.isChecked() and not card.firewall.isEnabled()
        assert "Already on in Settings." in card.findChild(QLabel, "GroupRowFootnote").text() \
            or any("Already on in Settings." in w.text()
                   for w in card.findChildren(QLabel))
        # And the place still reports them on.
        assert page.places()[0]["killswitch"] is True
        assert page.places()[0]["firewall"] is True
    finally:
        page.close()


def test_a_rename_is_reported_with_the_whole_list(qapp):
    page = PlacesPage()
    page.set_places([dict(SAVED)])
    seen: list[list[dict]] = []
    page.changed.connect(seen.append)
    try:
        card = page._cards[0]
        card.name_edit.setText("Office")
        card.name_edit.editingFinished.emit()
        assert len(seen) == 1 and seen[0][0]["name"] == "Office"
        assert page.places()[0]["name"] == "Office"
    finally:
        page.close()


def test_a_switch_and_a_server_choice_are_reported(qapp):
    page = PlacesPage([HOME, CAFE])
    page.set_places([dict(SAVED)])
    seen: list[list[dict]] = []
    page.changed.connect(seen.append)
    try:
        card = page._cards[0]
        card.auto_connect.setChecked(True)
        card.server.setCurrentIndex(card.server.findData("cafe1"))
        assert card.auto_connect.isChecked() is True
        assert seen[-1][0]["profile_uid"] == "cafe1"
        assert page.places()[0]["auto_connect"] is True
    finally:
        page.close()


def test_a_place_whose_server_was_deleted_says_so_and_offers_a_choice(qapp):
    page = PlacesPage([HOME])
    page.set_places([dict(SAVED, profile_uid="gone")])
    page.show()
    qapp.processEvents()
    try:
        card = page._cards[0]
        assert card.missing_button.isVisible()
        assert card.missing_button.text() == "Choose another server"
        texts = [card.server.itemText(i) for i in range(card.server.count())]
        assert "(server no longer there)" in texts
        assert is_help(card.missing_button.toolTip())
    finally:
        page.close()


def test_forget_removes_the_place_and_shows_the_empty_state_again(qapp):
    page = PlacesPage()
    page.set_places([dict(SAVED), dict(SAVED, id="2", name="Cafe", kind="public")])
    page.show()
    qapp.processEvents()
    seen: list[list[dict]] = []
    page.changed.connect(seen.append)
    try:
        assert len(page.places()) == 2
        first = page._cards[0]
        first.forget.click()
        qapp.processEvents()
        # The card that was removed is gone from the list; a deleted card is
        # still a child until the event loop frees it, so read the page.
        assert [p["name"] for p in page.places()] == ["Cafe"]
        assert seen and seen[-1][0]["name"] == "Cafe"
        assert not page.empty.isVisible()
        page._cards[0].forget.click()
        qapp.processEvents()
        assert page.places() == [] and page.empty.isVisible()
    finally:
        page.close()


def test_broken_items_of_a_hand_edited_file_are_skipped(qapp):
    page = PlacesPage()
    page.set_places(["Home", None, 7, dict(SAVED)])
    try:
        assert len(page.places()) == 1
        assert page.places()[0]["name"] == "Home"
        assert not page.empty.isVisible()
    finally:
        page.close()


def test_the_page_builds_in_persian_right_to_left(qapp):
    set_language("fa")
    try:
        page = PlacesPage([HOME])
        page.show()
        qapp.processEvents()
        try:
            assert page.layoutDirection() == Qt.RightToLeft
            assert page.empty.text().startswith("هنوز مکانی نیست.")
            assert page.btn_add.text() == "همین‌جایی که هستم رو اضافه کن"
            page.set_places([dict(SAVED, name="خانه")])
            qapp.processEvents()
            card = page._cards[0]
            assert card.name_edit.text() == "خانه"
            assert card.killswitch.accessibleName() == \
                "اگه تونل قطع شد، اینترنت بسته شه"
            assert card.auto_connect.accessibleName() == "اینجا خودش وصل شه"
            assert card.firewall.accessibleName() == "اینجا فایروال روشن باشه"
        finally:
            page.close()
    finally:
        set_language("en")


def test_every_control_of_the_page_is_explained(qapp):
    """No control slips in without its hover help, in either language."""
    from xrayui.ui.mac import Switch

    for lang in ("en", "fa"):
        set_language(lang)
        page = PlacesPage([HOME, CAFE])
        page.set_places([dict(SAVED)])
        try:
            controls = [w for w in page.findChildren(QWidget)
                        if isinstance(w, (QPushButton, QLineEdit))
                        or isinstance(w, Switch)]
            assert controls, f"{lang}: the page built nothing"
            missing = [w.accessibleName() or w.text() for w in controls
                       if not is_help(w.toolTip())]
            assert missing == [], (lang, missing)
        finally:
            page.close()
    set_language("en")
