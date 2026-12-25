"""Dragging a ticket onto a line, on the real Routes page with real events."""
from __future__ import annotations

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QToolButton  # noqa: E402

from xrayui import i18n  # noqa: E402
from xrayui.core import settings as app_settings  # noqa: E402
from xrayui.core import siteroutes  # noqa: E402
from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.ui import route_drag, routes_state  # noqa: E402
from xrayui.ui.pages.routes_page import RoutesPage  # noqa: E402

SERVERS = {uid: Profile(uid=uid, name=name, protocol="vless", id="u", port=443,
                        address=f"203.0.113.{n}", security="tls", sni="x.example")
           for n, (uid, name) in enumerate((("fra", "Frankfurt"), ("ams", "Amsterdam"),
                                            ("par", "Paris")), 1)}
SAVED = [{"profile_uid": "ams", "domains": ["domain:example.com"], "enabled": True}]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=["en", "fa"])
def page(qapp, request):
    i18n.set_language(request.param)
    qapp.setLayoutDirection(Qt.RightToLeft if request.param == "fa" else Qt.LeftToRight)
    page = RoutesPage()
    page.resize(1000, 700)
    page.saved = []
    page.siteRoutesChanged.connect(lambda items, text: page.saved.append((items, text)))
    show(page)
    page.show()
    page.activateWindow()
    QTest.qWaitForWindowActive(page)
    yield page
    page.close()
    page.deleteLater()
    qapp.setLayoutDirection(Qt.LeftToRight)
    i18n.set_language("en")


def show(page, sites=SAVED, **changes) -> None:
    facts = routes_state.Facts(
        connected=True, profile=SERVERS["fra"], site_items=tuple(sites),
        get_profile=SERVERS.get,
        **{"routing": copy.deepcopy(app_settings.DEFAULTS["routing"]),
           "strict": copy.deepcopy(app_settings.DEFAULTS["strict"]), **changes})
    page.set_state(routes_state.build(facts))
    page.set_sites(list(sites))
    page.set_facts(facts, lambda: [(p.uid, p.name) for p in SERVERS.values()])


def ticket(page, key):
    return next(b for b in page.tickets.findChildren(QToolButton)
                if b.property("ticketKey") == key)


def on_line(page, key) -> QPoint:
    """The middle of a line, in screen coordinates."""
    end = page.map.target_point(key).toPoint()
    towards = 60 if page.map.layoutDirection() == Qt.RightToLeft else -60
    return page.map.mapToGlobal(end + QPoint(towards, 0))


def hold(page, key, *stops) -> None:
    """Press the ticket and move over *stops* with the button held."""
    button = ticket(page, key)
    QTest.mousePress(button, Qt.LeftButton, pos=button.rect().center())
    for stop in stops:
        QTest.mouseMove(button, button.mapFromGlobal(stop))


def let_go(page, key, at) -> None:
    button = ticket(page, key)
    QTest.mouseRelease(button, Qt.LeftButton, pos=button.mapFromGlobal(at))


def owner(page, **what):
    return siteroutes.owner(page.saved[-1][0], **what)


def test_a_drag_saves_the_ticket_on_the_line_and_keeps_the_rest(page):
    at = on_line(page, "sites:ams")
    hold(page, "preset:youtube", at)
    assert page.drag.state == route_drag.AIMING
    assert page.drag.target == "sites:ams"
    assert "Amsterdam" in page.pick_bar.label.text()
    let_go(page, "preset:youtube", at)
    assert len(page.saved) == 1
    assert owner(page, preset="youtube") == ("server", "ams")
    assert owner(page, site="example.com") == ("server", "ams")
    assert page.drag.state == route_drag.IDLE and page.pick_bar.isHidden()
    routes, warnings = siteroutes.prepare(page.saved[0][0], SERVERS.get)
    assert routes and not warnings


@pytest.mark.parametrize("where", ["nothing", "same line", "strict"])
def test_a_release_where_it_may_not_go_writes_nothing(page, where):
    key = "preset:ai" if where == "strict" else "site:example.com"
    if where == "strict":
        strict = copy.deepcopy(app_settings.DEFAULTS["strict"])
        strict["enabled"] = True
        show(page, strict=strict)
    at = (page.map.mapToGlobal(QPoint(page.map.width() // 2, page.map.height() - 3))
          if where == "nothing" else on_line(page, "sites:ams"))
    hold(page, key, at)
    let_go(page, key, at)
    assert page.saved == [] and page.drag.state == route_drag.IDLE


def test_a_click_on_the_ticket_then_on_the_line(page):
    button = ticket(page, "preset:youtube")
    QTest.mouseClick(button, Qt.LeftButton)
    assert page.drag.state == route_drag.PICKED and button.isChecked()
    sheet = page.map.findChild(route_drag.Sheet)
    # Beside every line the ticket stays picked; on a line it is dropped.
    QTest.mouseClick(sheet, Qt.LeftButton, pos=QPoint(sheet.width() // 2, sheet.height() - 3))
    assert page.drag.state == route_drag.PICKED and page.saved == []
    QTest.mouseClick(sheet, Qt.LeftButton, pos=sheet.mapFromGlobal(on_line(page, "sites:ams")))
    assert owner(page, preset="youtube") == ("server", "ams")
    assert not button.isChecked()


def test_a_second_click_on_the_ticket_puts_it_back(page):
    button = ticket(page, "preset:youtube")
    QTest.mouseClick(button, Qt.LeftButton)
    QTest.mouseClick(button, Qt.LeftButton)
    assert page.drag.state == route_drag.IDLE and not button.isChecked()


def test_the_keyboard_does_the_same(page):
    button = ticket(page, "preset:youtube")
    button.setFocus()
    QTest.keyClick(button, Qt.Key_Space)
    sheet = page.map.findChild(route_drag.Sheet)
    assert QApplication.focusWidget() is sheet
    seen = []
    while page.drag.target != "sites:ams" and len(seen) < 10:
        QTest.keyClick(sheet, Qt.Key_Tab if len(seen) % 2 else Qt.Key_Down)
        seen.append(page.drag.target)
    # The main line has it already, so the keys never stop there.
    assert "main" not in seen and seen[-1] == "sites:ams"
    QTest.keyClick(sheet, Qt.Key_Return)
    assert owner(page, preset="youtube") == ("server", "ams")
    assert QApplication.focusWidget() is button


@pytest.mark.parametrize("how", ["escape", "window", "lines", "button"])
def test_every_way_out_writes_nothing(page, how):
    hold(page, "preset:youtube", on_line(page, "sites:ams"))
    sheet = page.map.findChild(route_drag.Sheet)
    if how == "escape":
        QTest.keyClick(sheet, Qt.Key_Escape)
    elif how == "window":
        sheet.clearFocus()
    elif how == "lines":
        show(page, [])
    else:
        QTest.mouseClick(page.pick_bar.btn_cancel, Qt.LeftButton)
    assert page.drag.state == route_drag.IDLE
    let_go(page, "preset:youtube", page.map.mapToGlobal(QPoint(40, 40)))
    assert page.saved == []


def test_a_refresh_with_the_same_lines_does_not_disturb_the_drag(page):
    at = on_line(page, "sites:ams")
    before = ticket(page, "preset:youtube")
    hold(page, "preset:youtube", at)
    show(page)
    assert ticket(page, "preset:youtube") is before
    let_go(page, "preset:youtube", at)
    assert owner(page, preset="youtube") == ("server", "ams")


def test_the_blocked_target_is_there_without_a_blocked_line(page):
    show(page, SAVED, routing={})
    hold(page, "preset:youtube", on_line(page, "sites:ams"))
    block = page.pick_bar.targets[route_drag.BLOCK_KEY]
    at = block.mapToGlobal(block.rect().center())
    QTest.mouseMove(ticket(page, "preset:youtube"),
                    ticket(page, "preset:youtube").mapFromGlobal(at))
    let_go(page, "preset:youtube", at)
    assert owner(page, preset="youtube") == ("block", "")


def test_another_server_offers_the_ones_that_may_take_it(page):
    QTest.mouseClick(ticket(page, "site:example.com"), Qt.LeftButton)
    QTest.mouseClick(page.pick_bar.targets[route_drag.ANOTHER_KEY], Qt.LeftButton)
    menu = page.findChildren(QMenu)[-1]
    assert [a.text() for a in menu.actions()] == ["Frankfurt", "Paris"]
    menu.actions()[1].trigger()
    menu.close()
    assert owner(page, site="example.com") == ("server", "par")


def test_a_typed_address_is_picked_at_once(page):
    QTest.mouseClick(page.tickets.btn_add, Qt.LeftButton)
    QTest.keyClicks(page.tickets.address, "https://news.example.org/a?b=1")
    QTest.keyClick(page.tickets.address, Qt.Key_Return)
    assert page.drag.state == route_drag.PICKED
    sheet = page.map.findChild(route_drag.Sheet)
    QTest.mouseClick(sheet, Qt.LeftButton, pos=sheet.mapFromGlobal(on_line(page, "sites:ams")))
    assert owner(page, site="news.example.org") == ("server", "ams")


def test_every_line_is_judged_once_per_pick(page, monkeypatch):
    calls = []
    real = route_drag._subject
    monkeypatch.setattr(route_drag, "_subject", lambda *a: calls.append(1) or real(*a))
    hold(page, "preset:ai", *[page.map.mapToGlobal(QPoint(200 + i, 60 + 4 * i))
                              for i in range(40)])
    assert calls == [1]


# -- the automatic line -------------------------------------------------------


@pytest.mark.parametrize("by", ["drag", "click", "keys"])
def test_the_automatic_line_takes_a_site_and_a_group(page, by):
    for key, what in (("preset:youtube", {"preset": "youtube"}),
                      ("site:example.com", {"site": "example.com"})):
        show(page, auto_count=2)
        button = ticket(page, key)
        if by == "drag":
            at = on_line(page, "auto")
            hold(page, key, at)
            let_go(page, key, at)
        elif by == "click":
            QTest.mouseClick(button, Qt.LeftButton)
            sheet = page.map.findChild(route_drag.Sheet)
            QTest.mouseClick(sheet, Qt.LeftButton,
                             pos=sheet.mapFromGlobal(on_line(page, "auto")))
        else:
            button.setFocus()
            QTest.keyClick(button, Qt.Key_Space)
            sheet = page.map.findChild(route_drag.Sheet)
            for _ in range(10):
                if page.drag.target == "auto":
                    break
                QTest.keyClick(sheet, Qt.Key_Down)
            QTest.keyClick(sheet, Qt.Key_Return)
        assert owner(page, **what) == ("auto", "")
        assert page.drag.state == route_drag.IDLE


@pytest.mark.parametrize("by", ["drag", "click", "keys"])
def test_without_two_tested_servers_the_line_offers_the_test(page, by):
    saved = [*SAVED, {"profile_uid": "", "domains": ["domain:auto.org"],
                      "enabled": True, "target": "auto"}]
    show(page, saved, auto_count=1)
    asked = []
    page.testRequested.connect(lambda: asked.append(1))
    button = ticket(page, "preset:youtube")
    if by == "drag":
        at = on_line(page, "auto")
        hold(page, "preset:youtube", at)
        let_go(page, "preset:youtube", at)
    else:
        QTest.mouseClick(button, Qt.LeftButton)
    sheet = page.map.findChild(route_drag.Sheet)
    if by == "click":
        QTest.mouseClick(sheet, Qt.LeftButton, pos=sheet.mapFromGlobal(on_line(page, "auto")))
    if by == "keys":
        for _ in range(10):
            if page.drag.target == "auto":
                break
            QTest.keyClick(sheet, Qt.Key_Down)
    assert page.drag.state == route_drag.PICKED and page.saved == []
    assert page.pick_bar.label.text() == i18n.tr(
        "Test your servers first: this needs two that answer.")
    assert page.pick_bar.btn_test.isVisible()
    # On the way to the button the reason stays.
    QTest.mouseMove(sheet, QPoint(sheet.width() // 2, sheet.height() - 2))
    assert page.pick_bar.btn_test.isVisible()
    if by == "keys":
        QTest.keyClick(sheet, Qt.Key_Return)
    else:
        QTest.mouseClick(page.pick_bar.btn_test, Qt.LeftButton)
    assert asked == [1] and page.saved == []
    assert page.drag.state == route_drag.IDLE and page.pick_bar.btn_test.isHidden()
