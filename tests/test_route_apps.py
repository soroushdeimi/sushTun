"""The apps tab of the Routes page, with real events and made-up apps."""
from __future__ import annotations

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402

from tests.test_route_drag import (  # noqa: E402
    SERVERS,
    hold,
    let_go,
    on_line,
    page,  # noqa: F401 - fixture
    qapp,  # noqa: F401 - fixture
    show,
    ticket,
)
from xrayui.core import apps as apps_mod  # noqa: E402
from xrayui.core import siteroutes  # noqa: E402
from xrayui.i18n import ltr, tr  # noqa: E402
from xrayui.ui import route_drag, routes_state, tickets  # noqa: E402


def wait_for(done) -> bool:
    for _ in range(200):
        if done():
            return True
        QTest.qWait(10)
    return False


def made(name, running=False, note="", icon=""):
    path = f"/Apps/{name}.app"
    return apps_mod.App(path, name, () if note else (path + "/",), icon, running, note)


FOUND = [made("Courier", True), made("Bank"), made("Surfer", note=apps_mod.NOTE_SHARED_PROCESS)]
GONE = {"key": "/Apps/Gone.app", "name": "Gone", "matchers": ["/Apps/Gone.app/"]}


@pytest.fixture
def scans(monkeypatch):
    calls = []
    monkeypatch.setattr(apps_mod, "list_apps", lambda: calls.append(1) or list(FOUND))
    return calls


def open_apps(page, count=3):  # noqa: F811
    QTest.mouseClick(page.tickets.btn_apps, Qt.LeftButton)
    assert wait_for(lambda: page.tickets._found is not None)
    assert len(page.tickets._tickets) >= count
    QTest.qWait(10)


def key(name):
    return f"app:/Apps/{name}.app"


def test_nothing_is_scanned_until_the_tab_is_opened_and_only_once(page, scans):  # noqa: F811
    show(page)
    assert scans == []
    open_apps(page)
    QTest.mouseClick(page.tickets.btn_sites, Qt.LeftButton)
    assert ticket(page, "preset:youtube").isVisible()
    QTest.mouseClick(page.tickets.btn_apps, Qt.LeftButton)
    assert len(scans) == 1
    QTest.mouseClick(page.tickets.btn_refresh, Qt.LeftButton)
    assert wait_for(lambda: len(scans) == 2 and page.tickets.btn_refresh.isEnabled())


def test_a_drag_puts_the_app_on_the_line(page, scans):  # noqa: F811
    open_apps(page)
    at = on_line(page, "sites:ams")
    hold(page, key("Courier"), at)
    assert page.drag.state == route_drag.AIMING and "Courier" in page.pick_bar.label.text()
    let_go(page, key("Courier"), at)
    items = page.saved[-1][0]
    assert siteroutes.owner(items, app="/Apps/Courier.app") == ("server", "ams")
    assert siteroutes.apps_of(items[0])[0]["matchers"] == ["/Apps/Courier.app/"]


def test_click_and_keys_do_the_same(page, scans):  # noqa: F811
    open_apps(page)
    button = ticket(page, key("Bank"))
    button.setFocus()
    QTest.keyClick(button, Qt.Key_Space)
    sheet = page.map.findChild(route_drag.Sheet)
    for _ in range(10):
        if page.drag.target == "direct":
            break
        QTest.keyClick(sheet, Qt.Key_Down)
    assert page.pick_bar.label.text() == tr("{name} connects without the VPN.", name=ltr("Bank"))
    QTest.keyClick(sheet, Qt.Key_Return)
    assert siteroutes.owner(page.saved[-1][0], app="/Apps/Bank.app") == ("direct", "")


def test_an_app_with_a_note_is_grey_and_cannot_be_dragged(page, scans):  # noqa: F811
    open_apps(page)
    button = ticket(page, key("Surfer"))
    assert button.note == tr(apps_mod.NOTE_SHARED_PROCESS)
    hold(page, key("Surfer"), on_line(page, "sites:ams"))
    assert page.drag.state == route_drag.IDLE
    let_go(page, key("Surfer"), on_line(page, "sites:ams"))
    QTest.mouseClick(button, Qt.LeftButton)
    assert page.drag.state == route_drag.IDLE and page.saved == []
    assert page.tickets.hint.text() == button.note


def test_search_by_typing(page, scans):  # noqa: F811
    open_apps(page)
    QTest.keyClicks(page.tickets.search, "cour")
    assert [t.text() for t in page.tickets._tickets if t.isVisible()] == ["Courier"]
    QTest.keyClicks(page.tickets.search, "zz")
    assert page.tickets.hint.text() == tr("No app by that name.")


def test_the_hint_waits_and_says_when_apps_cannot_work(page, scans):  # noqa: F811
    QTest.mouseClick(page.tickets.btn_apps, Qt.LeftButton)
    assert page.tickets.hint.text() == tr("Looking for your apps…")
    assert wait_for(lambda: page.tickets._found is not None)
    page.set_facts(routes_state.Facts(apps_off=True), lambda: [])
    assert page.tickets.hint.text() == tr(
        "Apps cannot be told apart on this connection, so they follow your other rules.")


def test_switching_tabs_puts_a_picked_ticket_back(page, scans):  # noqa: F811
    QTest.mouseClick(ticket(page, "preset:youtube"), Qt.LeftButton)
    QTest.mouseClick(page.tickets.btn_apps, Qt.LeftButton)
    assert page.drag.state == route_drag.IDLE


def test_an_uninstalled_app_keeps_its_name_on_the_line_and_in_its_sheet(page, scans):  # noqa: F811
    saved = [{"profile_uid": "ams", "domains": [], "apps": [GONE], "enabled": True}]
    show(page, saved)
    assert "Gone" in page.line_for("sites:ams").caption
    open_apps(page)
    assert ticket(page, key("Gone")).text() == "Gone"
    page.select("sites:ams")
    assert page.line_apps.isVisible()

    def press(action):
        button = next(b for b in page.line_apps.findChildren(QPushButton)
                      if b.property("appAction") == f"{action}:{GONE['key']}")
        QTest.mouseClick(button, Qt.LeftButton)

    press("remove")
    assert page.saved[-1][0] == []
    press("move")
    assert page.drag.state == route_drag.PICKED and page.panel.isHidden()
    sheet = page.map.findChild(route_drag.Sheet)
    QTest.mouseClick(sheet, Qt.LeftButton, pos=sheet.mapFromGlobal(on_line(page, "direct")))
    assert siteroutes.owner(page.saved[-1][0], app=GONE["key"]) == ("direct", "")


def test_every_target_names_its_apps_and_the_sheet_lists_them():
    facts = routes_state.Facts(
        profile=SERVERS["fra"], get_profile=SERVERS.get, auto_count=2,
        site_items=tuple({"target": t, "apps": [dict(GONE, key=t, name=f"App-{t}")]}
                         for t in ("direct", "block", "auto")))
    lines = {line.key: line for line in routes_state.build(facts).lines}
    for target in ("direct", "block", "auto"):
        assert f"App-{target}" in lines[target].full
        assert [a["key"] for a in routes_state.apps_on(facts, target)] == [target]


def test_only_tickets_on_screen_decode_their_icon(page, monkeypatch):  # noqa: F811
    many = [made(f"App{n:03}", icon=f"/icons/{n}.icns") for n in range(150)]
    monkeypatch.setattr(apps_mod, "list_apps", lambda: list(many))
    decoded = set()
    real = tickets._app_icon
    monkeypatch.setattr(tickets, "_app_icon", lambda path: decoded.add(path) or real(path))
    open_apps(page, 150)
    page.tickets.grab()
    assert 0 < len(decoded) < 20


def test_a_scan_that_outlives_the_page_is_dropped(qapp, scans):  # noqa: F811
    from shiboken6 import delete

    strip = tickets.TicketStrip()
    strip.set_mode("app")
    delete(strip)
    assert wait_for(lambda: len(scans) == 1)
    QTest.qWait(30)


def test_a_disabled_item_has_no_apps_in_its_sheet():
    facts = routes_state.Facts(site_items=(
        {"target": "direct", "apps": [copy.deepcopy(GONE)], "enabled": False},))
    assert routes_state.apps_on(facts, "direct") == []


def test_the_site_field_is_wide_enough_to_read(qapp):  # noqa: F811 - fixture
    strip = tickets.TicketStrip()
    strip.resize(800, strip.sizeHint().height())
    strip.show()
    strip._open_address()
    qapp.processEvents()
    assert strip.address.width() >= 240
    strip.close()
