"""`ui/tickets.py`: the row of tickets above the Routes map -- the ready-made
groups first, then the user's own typed sites, then "+ Site address". A
ticket is a real QToolButton, so Tab reaches it, arrow keys move over it and
a click or Enter picks it; the strip pages horizontally when it overflows."""
from __future__ import annotations

import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from xrayui.core import sitepresets  # noqa: E402
from xrayui.i18n import set_language, tr  # noqa: E402
from xrayui.ui import tickets  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


def _strip(qapp, items=None, width=1100) -> tickets.TicketStrip:
    strip = tickets.TicketStrip()
    strip.set_items(items or [])
    strip.resize(width, 90)
    strip.show()
    qapp.processEvents()
    return strip


def _keys(strip) -> list[str]:
    return [ticket.property("ticketKey") for ticket in strip._tickets]


# -- the ready-made groups ---------------------------------------------------
def test_the_groups_come_first_in_their_own_order(qapp):
    strip = _strip(qapp)
    assert _keys(strip)[:len(sitepresets.PRESETS)] == [
        f"preset:{preset.key}" for preset in sitepresets.PRESETS]


def test_the_user_own_sites_come_after_the_groups(qapp):
    items = [{"profile_uid": "srv", "domains": ["example.com",
                                                "https://example.org/x"],
              "enabled": True}]
    strip = _strip(qapp, items)
    # Both spellings of example.com are one site; example.org is another.
    assert _keys(strip)[-2:] == ["site:example.com", "site:example.org"]


def test_a_saved_group_is_still_a_ticket(qapp):
    """A group the user saved anywhere keeps its ticket: its ticket is the
    group, wherever its item sits."""
    items = [{"profile_uid": "srv", "presets": ["telegram"], "enabled": True}]
    strip = _strip(qapp, items)
    assert "preset:telegram" in _keys(strip)


# -- picking -----------------------------------------------------------------
def test_a_click_picks_and_reports_the_key(qapp):
    strip = _strip(qapp)
    seen: list[str] = []
    strip.picked.connect(seen.append)
    youtube = next(t for t in strip._tickets
                   if t.property("ticketKey") == "preset:youtube")
    youtube.click()
    assert seen == ["preset:youtube"]


def test_set_picked_draws_without_emitting(qapp):
    strip = _strip(qapp)
    seen: list[str] = []
    strip.picked.connect(seen.append)
    strip.set_picked("site:example.com")
    assert seen == []
    assert strip.pick() == "site:example.com"
    strip.set_picked(None)
    assert strip.pick() == ""


def test_the_accessible_name_says_where_it_goes(qapp):
    strip = _strip(qapp, [{"profile_uid": "srv",
                           "domains": ["example.com"], "enabled": True}])
    youtube = next(t for t in strip._tickets
                   if t.property("ticketKey") == "preset:youtube")
    assert youtube.accessibleName() == tr("YouTube ticket")
    typed = next(t for t in strip._tickets
                 if t.property("ticketKey") == "site:example.com")
    assert "example.com" in typed.accessibleName()


# -- the address field --------------------------------------------------------
def test_the_add_button_turns_the_strip_into_a_field(qapp):
    strip = _strip(qapp)
    assert not strip.add_site_open()
    strip.btn_add.click()
    qapp.processEvents()
    assert strip.add_site_open()
    assert strip.address.isVisible()
    assert not strip.btn_add.isVisible()
    assert strip.hint.text() == tr("Type a site address, then press Enter.")


def test_a_pasted_link_shows_the_host_that_gets_added(qapp):
    strip = _strip(qapp)
    hosts: list[str] = []
    strip.addressChanged.connect(hosts.append)
    strip.btn_add.click()
    strip.address.setText("https://example.org/binary")
    qapp.processEvents()
    # The field promises the host, not the link.
    assert hosts[-1] == "example.org"


def test_enter_starts_the_selection_with_the_host(qapp):
    strip = _strip(qapp)
    hosts: list[str] = []
    strip.addressEntered.connect(hosts.append)
    strip.btn_add.click()
    strip.address.setText("https://example.org/binary")
    strip.address.returnPressed.emit()
    qapp.processEvents()
    assert hosts == ["example.org"]
    assert not strip.add_site_open()
    assert strip.address.isVisible() is False
    assert strip.btn_add.isVisible()


def test_invalid_text_says_one_sentence(qapp):
    strip = _strip(qapp)
    strip.btn_add.click()
    strip.address.setText("not a site")
    strip.address.returnPressed.emit()
    qapp.processEvents()
    assert strip.hint.text() == tr("That is not a site address.")
    # The field keeps focus and its text: the user can fix it.
    assert strip.address.isVisible()
    assert strip.address.text() == "not a site"


# -- the strip at 760 px ------------------------------------------------------
def test_the_strip_pages_when_the_tickets_do_not_fit(qapp):
    items = [{"profile_uid": "srv", "domains": [
        "example.com", "example.org", "shetab.org", "mahsan.co",
        "www.test.com", "www.google.com", "www.microsoft.com",
        "www.cloudflare.com", "browserleaks.com", "challenges.cloudflare.com"],
        "enabled": True}]
    strip = _strip(qapp, items, width=760)
    qapp.processEvents()
    # The paging arrows show while the tickets overflow, and the add button
    # stays reachable.
    assert strip.btn_next.isVisible() or strip.btn_prev.isVisible()
    assert strip.btn_add.isVisible()
    # Every ticket is still there: the strip pages, it never drops one.
    assert len(strip._tickets) >= 14


def test_the_add_site_is_reachable_at_760(qapp):
    strip = _strip(qapp, width=760)
    qapp.processEvents()
    assert strip.btn_add.isVisible()
    assert strip.btn_add.height() == tickets.TICKET_HEIGHT


# -- the hint -----------------------------------------------------------------
def test_the_hint_says_what_to_do(qapp):
    strip = _strip(qapp)
    assert strip.hint.text() == tr(
        "Drag to a line or click a site, then a line.")


def test_the_first_use_hint_is_one_line(qapp):
    strip = _strip(qapp)
    strip.set_hint(tr("Grab a ticket and drag it onto a line."))
    assert strip.hint.text() == tr(
        "Grab a ticket and drag it onto a line.")
    assert strip.hint.isVisible()
    strip.set_hint("")
    assert not strip.hint.isVisible()


# -- the ticket's own drawing --------------------------------------------------
def test_a_ticket_is_a_real_tool_button(qapp):
    strip = _strip(qapp)
    for ticket in strip._tickets:
        assert isinstance(ticket, QToolButton)
        assert ticket.height() == tickets.TICKET_HEIGHT


def test_the_arrows_page_the_strip(qapp):
    items = [{"profile_uid": "srv", "domains": [
        "example.com", "example.org", "shetab.org", "mahsan.co",
        "www.test.com", "www.google.com", "www.microsoft.com",
        "www.cloudflare.com", "browserleaks.com", "challenges.cloudflare.com"],
        "enabled": True}]
    strip = _strip(qapp, items, width=760)
    qapp.processEvents()
    before = strip._scroll.horizontalScrollBar().value()
    strip.btn_next.click()
    qapp.processEvents()
    after = strip._scroll.horizontalScrollBar().value()
    assert after != before
