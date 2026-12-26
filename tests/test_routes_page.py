"""The Routes page: the map's contract through `map_factory`, the 310 px
panel that opens on a selection, the page's four signals, and the page
opening from the sidebar's first item in the real window."""
from __future__ import annotations

import base64
import os
import time
from dataclasses import replace
from pathlib import Path

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, Signal  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QPushButton,
    QToolButton,
    QWidget,
)

from xrayui import paths  # noqa: E402
from xrayui.core.lanes import store as store_mod  # noqa: E402
from xrayui.i18n import ltr, set_language, tr  # noqa: E402
from xrayui.ui import (  # noqa: E402
    lane_dialog,
    main_window,
    routes_state,  # noqa: E402
)
from xrayui.ui.pages.routes_page import (  # noqa: E402
    PANEL_WIDTH,
    RoutesPage,
)
from xrayui.ui.route_map import RouteMap  # noqa: E402
from xrayui.ui.routes_model import MapState, RouteLine  # noqa: E402

STATE = MapState(
    phase="connected",
    lines=(RouteLine(key="main", role="main", name="Frankfurt",
                     caption="All other traffic"),))


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    paths.ensure_dirs()
    from xrayui.ui.main_window import MainWindow
    win = MainWindow(elevated=False)
    win.show()
    qapp.processEvents()
    yield win
    win.close()


def _live(widget, kind):
    """The widgets of *kind* the panel holds, read off its own layouts.

    A show_line() empties the panel's body with deleteLater(), and those
    widgets stay in the tree until the event loop frees them -- so a plain
    findChildren() reports an old body beside the new one. A layout, on the
    other hand, keeps only what it still holds: the panel's own layout, the
    toggle row's and the scroll area's body are exactly what the user sees.
    A row the body holds as one widget -- a range row, the add row, the
    swatches -- is walked through its own layout too.

    The order is the panel's reading order: the name and the state above
    the scroll area, then the body's own labels."""
    def walk(layout, out):
        for index in range(layout.count()):
            item = layout.itemAt(index)
            if item is None:
                continue
            child = item.widget()
            if child is not None and isinstance(child, kind):
                out.append(child)
            inner = item.layout()
            if inner is None and child is not None:
                # A QScrollArea shows its body through a viewport.
                shown = getattr(child, "widget", None)
                if shown is not None and shown() is not None:
                    inner = shown().layout()
            if inner is not None:
                walk(inner, out)
            own = child.layout() if child is not None else None
            if own is not None and own is not inner:
                walk(own, out)
        return out

    def shown(source) -> bool:
        """*source* is in the live body: it is not hidden itself, and no
        widget below the panel hides it either. A row an earlier body left
        behind is deleted later; until the event loop frees it, the body it
        was reparented out of is the only thing that gives it away -- and
        the body is a widget of the panel, so the walk stops at the panel."""
        # The walk stops at the toggle row: it is hidden for a line that
        # is not a lane, and a row an earlier body left behind sits under
        # the body the next show_line() reparented -- that parent chain is
        # the only thing that says so.
        widget = source
        while widget is not None and widget is not widget_parent:
            if widget.isHidden():
                return False
            parent = widget.parentWidget()
            if parent is widget or parent is toggle_parent:
                break
            widget = parent
        return True


    def held(source):
        """The layout that shows *source*'s own children."""
        layout = source.layout()
        if layout is not None:
            return layout
        body = getattr(source, "widget", None)
        return body().layout() if body is not None and body() else None

    widget_parent = widget
    toggle_parent = getattr(widget, "toggle_row", None)
    out: list = []
    for source in (widget, getattr(widget, "toggle_row", None),
                   getattr(widget, "scroll", None)):
        if source is None:
            continue
        layout = held(source)
        if layout is not None:
            walk(layout, out)
    # One of each, and only those still on screen: the panel's layout and
    # the scroll area's both list the same body, and a row an earlier body
    # left behind is deleted later -- it is in no layout once freed, and
    # not visible until then.
    unique = []
    for child in out:
        if child not in unique and shown(child):
            unique.append(child)
    # The reading order of the panel: the name and the state above the
    # scroll area, then the body's own labels. A layout's own order is not
    # that order once a body has been rebuilt and re-inserted.
    above = [child for child in unique
             if child.parentWidget() is widget_parent
             or child.parentWidget() is toggle_parent]
    rest = [child for child in unique if child not in above]
    return above + rest


def _labels(widget) -> list[QLabel]:
    """The panel's own labels, empty ones out: Qt leaves a hidden label in the
    tree with its old text cleared, and that is not what the user reads."""
    return [label for label in _live(widget, QLabel) if label.text()]


def _buttons(widget) -> list[QPushButton]:
    return _live(widget, QPushButton)


def _page_button(widget) -> QPushButton:
    """The one button that opens another page."""
    found = [button for button in _buttons(widget)
             if button.text() in (tr("Servers"), tr("Routing"))]
    assert len(found) == 1, found
    return found[0]


def _delete_button(widget) -> QPushButton:
    """The panel's Delete, found by its own label: the panel rebuilds its
    body on every show_line(), so its place is not a fact."""
    found = [button for button in _buttons(widget)
             if button.text() == tr("Delete")]
    assert len(found) == 1, found
    return found[0]


class _Probe(QWidget):
    """The map's stand-in for a test: the contract, and nothing else."""

    lineActivated = Signal(str)
    hotspotActivated = Signal()
    importRequested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.states: list[MapState] = []
        self.selected: list[str | None] = []
        self.focused: list[str] = []
        self.rates: list[dict] = []

    def set_state(self, state: MapState) -> None:
        self.states.append(state)

    def set_rates(self, rates: dict) -> None:
        self.rates.append(rates)

    def set_selected(self, key: str | None) -> None:
        self.selected.append(key)

    def focus_line(self, key: str) -> None:
        self.focused.append(key)


# -- the page's own contract ---------------------------------------------------

def test_the_page_hands_a_state_to_its_map(qapp):
    probe = _Probe()
    page = RoutesPage(map_factory=lambda: probe)
    page.set_state(STATE)
    assert probe.states == [STATE]


def test_the_page_hands_a_speed_to_its_map(qapp):
    """The page decides nothing about a speed: `set_rates()` goes straight to
    the map, as the window read the counters and worked out the lines."""
    probe = _Probe()
    page = RoutesPage(map_factory=lambda: probe)
    page.set_rates({"main": 12.5, "direct": None})
    assert probe.rates == [{"main": 12.5, "direct": None}]
    page.set_rates({})
    assert probe.rates[-1] == {}
    # A map that carries no `set_rates()` simply takes nothing, rather than
    # the page failing to build.
    bare = QWidget()
    other = RoutesPage(map_factory=lambda: bare)
    other.set_rates({"main": 1.0})


def test_select_opens_the_panel_and_none_closes_it(qapp):
    probe = _Probe()
    page = RoutesPage(map_factory=lambda: probe)
    assert page.panel.isHidden()
    assert page.panel.width() == PANEL_WIDTH == 310

    page.set_state(STATE)
    page.select("main")
    assert not page.panel.isHidden()
    assert probe.selected == ["main"]

    # Closing the panel is the same as selecting nothing: the map's own
    # selection goes with it, so the two can never disagree.
    page.select(None)
    assert page.panel.isHidden()
    assert probe.selected == ["main", None]

    page.select("main")
    page.panel.close_btn.click()
    assert page.panel.isHidden()
    assert probe.selected == ["main", None, "main", None]
    # Closing puts the focus back on the line the user was looking at.
    assert probe.focused == ["main"]


# -- the detail panel --------------------------------------------------------


LANE = store_mod.LaneRecord(kind="wireguard", name="Office",
                            wants=["10.10.0.0/16", "192.168.50.0/24"])
LANE_LINE = RouteLine(key="lane:" + LANE.uid, role="lane", name="Office",
                      caption="10.10.0.0/16", detail="WireGuard", state="off",
                      color="purple")
BLOCKED_LINE = RouteLine(key="block", role="block", name="Blocked",
                         caption="Ads and trackers", color="muted",
                         state="off")
VPN_LINE = RouteLine(key="vpn:tun0", role="external", name="tun0",
                     caption="192.168.50.0/24", color="muted", state="up")


def test_a_lane_shows_its_name_kind_state_ranges_and_delete(qapp):
    page = RoutesPage(map_factory=_Probe)
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, LANE)

    panel = page.panel
    assert panel.name_label.text() == "Office"
    assert panel.kind_label.text() == ltr(tr("WireGuard"))
    # Switched on and not running: "Off" beside a switch that is on is wrong.
    assert panel.state_label.text() == tr("Disconnected")
    assert panel.switch.isChecked() is LANE.enabled
    # The state follows the map while the panel is open.
    page.set_state(MapState(phase="connected",
                            lines=(replace(LANE_LINE, state="up"),)))
    assert panel.state_label.text() == tr("Connected")
    texts = [widget.text() for widget in _labels(panel)]
    assert tr("Ranges that go through this tunnel") in texts
    assert ltr("10.10.0.0/16") in texts
    assert ltr("192.168.50.0/24") in texts
    # The Delete button is the panel's own; its click is the panel's report.
    assert _delete_button(panel).text() == tr("Delete")


def test_the_switch_reports_the_line_key_and_the_new_state(qapp):
    page = RoutesPage(map_factory=_Probe)
    seen: list = []
    page.panel.enabledChanged.connect(lambda uid, on: seen.append((uid, on)))
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, LANE)

    page.panel.switch.click()
    assert seen == [("lane:" + LANE.uid, False)]
    page.panel.switch.click()
    assert seen == [("lane:" + LANE.uid, False),
                    ("lane:" + LANE.uid, True)]


def test_delete_reports_the_line(qapp):
    page = RoutesPage(map_factory=_Probe)
    seen: list = []
    page.panel.deleteRequested.connect(seen.append)
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, LANE)

    _delete_button(page.panel).click()
    assert seen == ["lane:" + LANE.uid]


def test_a_fixed_line_gets_what_goes_there_and_one_button_to_its_page(qapp):
    page = RoutesPage(map_factory=_Probe)
    asked: list = []
    page.panel.openPageRequested.connect(asked.append)

    page.set_state(MapState(phase="off", lines=(LANE_LINE, BLOCKED_LINE)))
    page.select(BLOCKED_LINE.key)
    assert page.panel.name_label.text() == "Blocked"
    # No switch, no ranges, no Delete for a line that is not a lane: the only
    # button in the panel is the one to the page that owns the rules.
    assert page.panel.toggle_row.isHidden()
    assert [button.text() for button in _buttons(page.panel)] == [tr("Routing")]
    # The name and the state above the body, then what goes through.
    assert [w.text() for w in _labels(page.panel)] == [
        "Blocked", tr("Off"), tr("Ads and trackers")]

    button = _page_button(page.panel)
    assert button.text() == tr("Routing")
    button.click()
    assert asked == ["routing"]


def test_a_proxy_line_goes_to_the_servers_page(qapp):
    page = RoutesPage(map_factory=_Probe)
    asked: list = []
    page.panel.openPageRequested.connect(asked.append)
    proxy = RouteLine(key="proxy:10820", role="proxy", name="Local proxy",
                      caption="socks5://127.0.0.1:10820", state="up")
    page.set_state(MapState(phase="off", lines=(proxy,)))
    page.select(proxy.key)

    button = _page_button(page.panel)
    assert button.text() == tr("Servers")
    button.click()
    assert asked == ["servers"]


def test_another_programs_route_gets_one_sentence_and_no_button(qapp):
    page = RoutesPage(map_factory=_Probe)
    page.set_state(MapState(phase="off", lines=(VPN_LINE,)))
    page.select(VPN_LINE.key)

    # The name and the state, then the route it owns and one sentence: no
    # button at all, because no page of this app made this route.
    assert page.panel.name_label.text() == "tun0"
    assert page.panel.state_label.text() == tr("Connected")
    # The name and the state above the body, then what the line carries
    # and the one sentence in it.
    assert [w.text() for w in _labels(page.panel)] == [
        "tun0", tr("Connected"), "192.168.50.0/24",
        tr("Another program made this route.")]
    assert _buttons(page.panel) == []


def test_the_panel_says_off_for_a_state_it_does_not_know(qapp):
    page = RoutesPage(map_factory=_Probe)
    line = RouteLine(key="lane:x", role="lane", name="Office", caption="",
                     state="retrying")
    page.set_state(MapState(phase="off", lines=(line,)))
    page.select(line.key, store_mod.LaneRecord(kind="openvpn", name="Office"))
    assert page.panel.state_label.text() == tr("Connecting…")

    line = RouteLine(key="lane:y", role="lane", name="Office", caption="",
                     state="brand-new")
    page.select(line.key)
    assert page.panel.state_label.text() == tr("Off")


def test_the_window_saves_an_on_off_and_a_delete(qapp, window, monkeypatch):
    """Real clicks in the real window: what the store holds afterwards."""
    from xrayui.ui.main_window import PAGE_ROUTES

    # The window's Delete asks once with the app's own question box; the test
    # answers Yes instead of waiting for a click that never comes.
    asked: list = []

    def _ask_yes(parent, title, text, *a, **k):
        asked.append((title, text))
        return main_window.QMessageBox.Yes

    monkeypatch.setattr(main_window.QMessageBox, "question", _ask_yes)

    record = window.lane_store.save(store_mod.LaneRecord(
        kind="wireguard", name="Office", wants=["10.10.0.0/16"],
        server_ip="203.0.113.10"))
    window._show_page(PAGE_ROUTES)
    qapp.processEvents()

    page = window.routes_page
    key = "lane:" + record.uid
    page.select(key, window.lane_store.get(record.uid))
    qapp.processEvents()

    # Turn it off: the record on disk says off.
    page.panel.switch.click()
    qapp.processEvents()
    assert window.lane_store.get(record.uid).enabled is False

    # Turn it back on again.
    page.panel.switch.click()
    qapp.processEvents()
    assert window.lane_store.get(record.uid).enabled is True

    # Delete: the store holds no lane at all. The button is found by its own
    # label, not by its place: the panel builds its body fresh each time.
    page.select(key, window.lane_store.get(record.uid))
    qapp.processEvents()
    _delete_button(page.panel).click()
    qapp.processEvents()
    # Asked once, in the app's own words.
    assert asked == [(tr("Delete"), tr("Delete '{name}'?", name="Office"))]
    assert window.lane_store.list() == []


# -- the panel's ranges and colour ----------------------------------------


OTHER = store_mod.LaneRecord(kind="openvpn", name="Home",
                             wants=["10.99.0.0/16"])
OTHER_LINE = RouteLine(key="lane:" + OTHER.uid, role="lane", name="Home",
                       caption="10.99.0.0/16", detail="OpenVPN", state="off")


def _rebuild(widget) -> None:
    """Fill the panel's body again for the record it shows. `rangeAdded`
    and the swatches change the record in place; the panel redraws its own
    list, and a test that reads the list must do the same, or it reads the
    rows the deleteLater() has not freed yet."""
    widget.show_line(_line_of(widget), widget.record)


def _line_of(widget) -> RouteLine:
    line = widget._line
    return line


def _range_texts(widget) -> list[str]:
    """The range labels the user reads, un-isolated."""
    return [label.text().strip("\u2066\u2069") for label in _labels(widget)
            if _is_range(label.text())]


def _is_range(text: str) -> bool:
    import ipaddress
    try:
        ipaddress.ip_network(text.strip("\u2066\u2069"), strict=False)
    except ValueError:
        return False
    return True


def _swatches(widget) -> dict:
    """{colour: its button}, in the panel's own order."""
    from xrayui.ui.routes_panel import _SWATCHES
    buttons = [w for w in _live(widget, QToolButton)
               if w.isCheckable()]
    assert len(buttons) == len(_SWATCHES), buttons
    return {name: button for (name, _hex, _word), button
            in zip(_SWATCHES, buttons, strict=True)}


def test_adding_a_good_range_reports_it_and_shows_it(qapp):
    page = RoutesPage(map_factory=_Probe)
    added: list = []
    page.panel.rangeAdded.connect(lambda key, text: added.append((key, text)))
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, LANE)

    panel = page.panel
    assert not panel.range_error.isVisible()
    panel.range_edit.setText("172.16.0.0/12")
    panel.range_edit.returnPressed.emit()
    assert added == [("lane:" + LANE.uid, "172.16.0.0/12")]
    # The record the panel shows carries it, and the field is empty again.
    assert LANE.wants[-1] == "172.16.0.0/12"
    assert panel.range_edit.text() == ""
    _rebuild(panel)
    assert "172.16.0.0/12" in _range_texts(panel)


def test_the_add_button_adds_too(qapp):
    lane = store_mod.LaneRecord(kind="wireguard", name="Office",
                                wants=["10.10.0.0/16"])
    page = RoutesPage(map_factory=_Probe)
    added: list = []
    page.panel.rangeAdded.connect(lambda key, text: added.append(text))
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, lane)
    panel = page.panel
    panel.range_edit.setText("172.16.0.0/12")
    _add_button(panel).click()
    assert added == ["172.16.0.0/12"]
    _rebuild(panel)
    assert "172.16.0.0/12" in _range_texts(panel)


def _add_button(widget) -> QPushButton:
    found = [button for button in _buttons(widget)
             if button.text() == tr("Add")]
    assert len(found) == 1, found
    return found[0]


def test_a_bad_range_shows_the_planners_own_words(qapp):
    """The planner's own BAD_CIDR problem, in the planner's words."""
    lane = store_mod.LaneRecord(kind="wireguard", name="Office",
                                wants=["10.10.0.0/16", "192.168.50.0/24"])
    page = RoutesPage(map_factory=_Probe)
    added: list = []
    page.panel.rangeAdded.connect(lambda key, text: added.append(text))
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, lane)
    panel = page.panel

    panel.range_edit.setText("not a range")
    panel.range_edit.returnPressed.emit()
    assert added == []
    assert lane.wants == ["10.10.0.0/16", "192.168.50.0/24"]
    # The planner's sentence for the lane it is about: "<name>: <prefix> is
    # not a CIDR", with the typed text under the lane's own name.
    assert panel.range_error.text() == (
        f"{lane.name}: {'not a range'!r} is not a CIDR")
    assert not panel.range_error.isHidden()
    assert panel.range_edit.text() == "not a range"

    # A good range after it clears the error and adds.
    panel.range_edit.setText("172.16.0.0/12")
    panel.range_edit.returnPressed.emit()
    assert added == ["172.16.0.0/12"]
    assert panel.range_error.isHidden()


def test_a_range_this_lane_already_holds_says_so(qapp):
    page = RoutesPage(map_factory=_Probe)
    added: list = []
    page.panel.rangeAdded.connect(added.append)
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, LANE)
    panel = page.panel

    panel.range_edit.setText("10.10.0.0/16")
    panel.range_edit.returnPressed.emit()
    assert added == []
    assert panel.range_error.text() == tr("This tunnel already has {range}.",
                                          range=ltr("10.10.0.0/16"))
    assert LANE.wants.count("10.10.0.0/16") == 1
    assert not panel.range_error.isHidden()


def test_a_range_another_lane_holds_reads_as_the_planners_problem(qapp):
    """The planner's own sentence, with the other lane under its name."""
    other = store_mod.LaneRecord(kind="wireguard", name="Home",
                                 wants=["10.99.0.0/16"])
    line = RouteLine(key="lane:" + other.uid, role="lane", name="Home",
                     caption="10.99.0.0/16", detail="WireGuard", state="off")
    lane = store_mod.LaneRecord(kind="wireguard", name="Office",
                                wants=["10.10.0.0/16"])
    page = RoutesPage(map_factory=_Probe)
    page.panel.set_lane_records([lane, other])
    page.set_state(MapState(phase="off", lines=(LANE_LINE, line)))
    page.select(LANE_LINE.key, lane)
    panel = page.panel

    # Both lanes want 10.99.0.0/16: the planner names both in one problem,
    # and the lane with the lower priority does not get it.
    other.priority = 5
    panel.range_edit.setText("10.99.0.0/16")
    panel.range_edit.returnPressed.emit()
    assert panel.range_error.text()
    assert "Home" in panel.range_error.text()
    assert "10.99.0.0/16" in panel.range_error.text()
    assert "10.99.0.0/16" not in lane.wants
    assert not panel.range_error.isHidden()

    # A range no other lane holds is added, not refused.
    panel.range_edit.setText("172.16.0.0/12")
    panel.range_edit.returnPressed.emit()
    assert lane.wants[-1] == "172.16.0.0/12"
    assert panel.range_error.isHidden()


def test_the_planners_shared_range_is_refused_in_both_uid_orders(qapp):
    """The planner names the loser in `lane` and the winner in `other`, and
    which one this tunnel is depends on the uids. Both orders must refuse."""
    for order in ((1, 2), (2, 1)):
        mine = store_mod.LaneRecord(uid="a" * 32, kind="wireguard",
                                    name="Office", wants=["10.10.0.0/16"],
                                    priority=order[0])
        theirs = store_mod.LaneRecord(uid="b" * 32, kind="wireguard",
                                      name="Home", wants=["10.99.0.0/16"],
                                      priority=order[1])
        line = RouteLine(key="lane:" + theirs.uid, role="lane", name="Home",
                         caption="10.99.0.0/16", detail="WireGuard",
                         state="off")
        page = RoutesPage(map_factory=_Probe)
        page.panel.set_lane_records([mine, theirs])
        page.set_state(MapState(phase="off", lines=(LANE_LINE, line)))
        page.select("lane:" + mine.uid, mine)
        panel = page.panel
        panel.range_edit.setText("10.99.0.0/16")
        panel.range_edit.returnPressed.emit()
        assert panel.range_error.text(), (mine.priority, theirs.priority)
        # The refusal is the planner's own sentence, naming the other lane.
        assert theirs.name in panel.range_error.text(), panel.range_error.text()
        assert "10.99.0.0/16" not in mine.wants
        assert not panel.range_error.isHidden()


def test_a_remove_button_reports_its_range(qapp):
    lane = store_mod.LaneRecord(kind="wireguard", name="Office",
                                wants=["10.10.0.0/16", "192.168.50.0/24"])
    page = RoutesPage(map_factory=_Probe)
    removed: list = []
    page.panel.rangeRemoved.connect(lambda key, text: removed.append((key, text)))
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, lane)
    panel = page.panel

    from xrayui.ui.mac import IconButton
    buttons = {w.accessibleName(): w for w in _live(panel, IconButton)
               if w.accessibleName().startswith(tr("Remove "))}
    assert len(buttons) == 2, buttons
    target = buttons[tr("Remove 10.10.0.0/16")]
    target.click()
    assert removed == [("lane:" + LANE.uid, "10.10.0.0/16")]
    assert lane.wants == ["192.168.50.0/24"]
    # The list is rebuilt without it, and the other's button still works.
    _rebuild(panel)
    names = [w.accessibleName() for w in _live(panel, IconButton)
             if w.accessibleName().startswith(tr("Remove "))]
    assert names == [tr("Remove 192.168.50.0/24")]


def test_a_colour_is_saved_and_reported(qapp):
    lane = store_mod.LaneRecord(kind="wireguard", name="Office",
                                wants=["10.10.0.0/16"], color="purple")
    page = RoutesPage(map_factory=_Probe)
    seen: list = []
    page.panel.colorChanged.connect(lambda key, color: seen.append((key, color)))
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, lane)
    panel = page.panel

    swatches = _swatches(panel)
    assert lane.color == "purple"
    assert swatches["purple"].isChecked()
    swatches["indigo"].click()
    assert seen == [("lane:" + LANE.uid, "indigo")]
    assert lane.color == "indigo"
    assert swatches["indigo"].isChecked()
    assert not swatches["purple"].isChecked()


def test_a_colour_another_lane_holds_is_disabled_and_names_its_owner(qapp):
    lane = store_mod.LaneRecord(kind="wireguard", name="Office",
                                wants=["10.10.0.0/16"], color="purple")
    other = store_mod.LaneRecord(kind="wireguard", name="Home", color="pink")
    line = RouteLine(key="lane:" + other.uid, role="lane", name="Home",
                     caption="", detail="WireGuard", state="off",
                     color="pink")
    page = RoutesPage(map_factory=_Probe)
    page.panel.set_lane_records([lane, other])
    page.set_state(MapState(phase="off", lines=(LANE_LINE, line)))
    page.select(LANE_LINE.key, lane)
    swatches = _swatches(page.panel)

    assert swatches["pink"].isEnabled() is False
    assert swatches["pink"].text() == "Home"
    assert swatches["pink"].toolTip() == "Home"
    assert swatches["pink"].accessibleName() == "Home"
    assert swatches["purple"].isEnabled()
    assert swatches["purple"].isChecked()

    # The lane that holds pink sees it free for itself.
    page.select(line.key, other)
    swatches = _swatches(page.panel)
    assert swatches["pink"].isEnabled()
    assert swatches["pink"].isChecked()
    assert swatches["purple"].isEnabled() is False


def test_a_picked_colour_frees_its_own_swatch(qapp):
    lane = store_mod.LaneRecord(kind="wireguard", name="Office",
                                wants=["10.10.0.0/16"], color="purple")
    other = store_mod.LaneRecord(kind="wireguard", name="Home", color="pink")

    line = RouteLine(key="lane:" + other.uid, role="lane", name="Home",
                     caption="", detail="WireGuard", state="off", color="pink")
    page = RoutesPage(map_factory=_Probe)
    page.panel.set_lane_records([lane, other])
    page.set_state(MapState(phase="off", lines=(LANE_LINE, line)))
    page.select(LANE_LINE.key, lane)
    swatches = _swatches(page.panel)
    assert swatches["pink"].isEnabled() is False

    # Office takes indigo, which nobody holds: its own swatch stays pressed
    # and the store keeps the new colour on the record.
    swatches["indigo"].click()
    assert lane.color == "indigo"
    assert page.panel.record is lane
    assert _swatches(page.panel)["indigo"].isChecked()
    # And Home's panel now shows indigo as taken by Office.
    page.select(line.key, other)
    assert _swatches(page.panel)["indigo"].text() == "Office"


def test_the_range_field_reads_left_to_right_in_persian(qapp):
    set_language("fa")
    page = RoutesPage(map_factory=_Probe)
    page.setLayoutDirection(Qt.RightToLeft)
    page.set_state(MapState(phase="off", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, LANE)
    panel = page.panel

    assert panel.range_edit.layoutDirection() == Qt.LeftToRight
    assert panel.range_edit.placeholderText() == "10.20.0.0/16"
    assert _add_button(panel).text() == tr("Add")
    assert _swatches(panel)["purple"].text() == "بنفش"

    panel.range_edit.setText("172.16.0.0/12")
    panel.range_edit.returnPressed.emit()
    assert LANE.wants[-1] == "172.16.0.0/12"
    set_language("en")


def test_the_window_saves_a_range_and_a_colour(qapp, window):
    """Real clicks in the real window: what the store holds afterwards."""
    from xrayui.ui.main_window import PAGE_ROUTES

    record = window.lane_store.save(store_mod.LaneRecord(
        kind="wireguard", name="Office", wants=["10.10.0.0/16"],
        server_ip="203.0.113.10"))
    other = window.lane_store.save(store_mod.LaneRecord(
        kind="wireguard", name="Home", wants=["10.99.0.0/16"], color="pink"))
    window._show_page(PAGE_ROUTES)
    qapp.processEvents()

    page = window.routes_page
    key = "lane:" + record.uid
    page.select(key, window.lane_store.get(record.uid))
    qapp.processEvents()

    def add(text: str) -> None:
        """Type *text* into the panel's field and press Enter. A save does
        not rebuild the open panel, so its field is the same one a user
        types into."""
        page.panel.range_edit.setText(text)
        page.panel.range_edit.returnPressed.emit()
        qapp.processEvents()

    add("172.16.0.0/12")
    assert window.lane_store.get(record.uid).wants == ["10.10.0.0/16",
                                                       "172.16.0.0/12"]

    # A range Home already holds: refused, and the store keeps the old list.
    add("10.99.0.0/16")
    assert window.lane_store.get(record.uid).wants == ["10.10.0.0/16",
                                                       "172.16.0.0/12"]
    assert page.panel.range_error.text()

    # The refresh re-read the store, so the panel shows the new record;
    # the swatch is taken from it again.
    _swatches(page.panel)["indigo"].click()
    qapp.processEvents()
    assert window.lane_store.get(record.uid).color == "indigo"
    # Home's own swatch now names Office.
    other_key = "lane:" + other.uid
    page.select(other_key, window.lane_store.get(other.uid))
    qapp.processEvents()
    assert _swatches(page.panel)["indigo"].text() == "Office"


def test_the_map_sits_in_a_named_sunken_frame(qapp):
    from xrayui.ui.theme import LINE, SUNKEN

    page = RoutesPage(map_factory=_Probe)
    frame = page.frame
    assert frame.objectName() == "RouteMapFrame"
    assert frame.styleSheet() == (
        f"QFrame#RouteMapFrame{{background:{SUNKEN};"
        f"border:1px solid {LINE};border-radius:10px;}}")
    # The map scrolls inside it, and the frame is what the page stretches.
    assert page.map_scroll.widget() is page.map
    assert page.map_scroll.parentWidget() is frame
    assert frame.parentWidget() is page
    page.close()


@pytest.mark.parametrize("direction, panel_first",
                         [(Qt.LeftToRight, False), (Qt.RightToLeft, True)])
def test_the_panel_sits_on_the_trailing_side_of_the_map(qapp, direction,
                                                        panel_first):
    page = RoutesPage(map_factory=_Probe)
    page.setLayoutDirection(direction)
    page.resize(900, 600)
    page.show()
    qapp.processEvents()
    alone = page.map_scroll.width()
    page.select("main")
    qapp.processEvents()
    panel, drawing = page.panel.geometry(), page.map_scroll.geometry()
    assert panel.top() == drawing.top() and panel.height() == drawing.height()
    assert (panel.x() > drawing.x()) is (not panel_first)
    # Side by side: the map gives the panel's width up and gets it back.
    assert not panel.intersects(drawing)
    assert drawing.width() == alone - PANEL_WIDTH
    page.select(None)
    qapp.processEvents()
    assert page.map_scroll.width() == alone
    page.close()


def test_the_panel_keeps_its_width_when_the_window_shrinks(qapp):
    page = RoutesPage(map_factory=_Probe)
    page.resize(1000, 700)
    page.show()
    qapp.processEvents()
    page.select("main")
    page.resize(500, 400)
    qapp.processEvents()
    # Too narrow for both: the panel keeps its width and covers the map,
    # which keeps its own instead of being squeezed into nothing.
    assert page.panel.width() == PANEL_WIDTH
    drawing = page.map_scroll.geometry()
    assert drawing.width() > PANEL_WIDTH
    assert page.panel.geometry().intersects(drawing)
    assert page.panel.height() == drawing.height()
    page.close()


@pytest.mark.parametrize("styled", [False, True])
def test_a_map_taller_than_the_window_scrolls_and_the_buttons_stay(qapp, styled):
    from xrayui.ui import theme

    page = RoutesPage()
    if styled:  # a min-height in the stylesheet overrides setFixedHeight()
        page.setStyleSheet(theme.STYLESHEET)
    page.set_state(MapState(phase="connected", lines=tuple(
        RouteLine(key=str(i), role="main" if i == 4 else "lane", name=f"n{i}",
                  caption="") for i in range(9))))
    page.resize(560, 320)
    page.show()
    qapp.processEvents()
    assert page.map.height() >= page.map.minimumHeight()
    assert page.map_scroll.verticalScrollBar().maximum() > 0
    assert page.btn_add.height() == page.btn_network_details.height() == 28
    page.close()


def test_a_rebuilt_panel_shows_no_text_of_the_old_one(qapp):
    page = RoutesPage(map_factory=_Probe)
    page.resize(900, 600)
    page.show()
    page.set_state(MapState(phase="connected", lines=(LANE_LINE,)))
    page.select(LANE_LINE.key, LANE)
    title = tr("Ranges that go through this tunnel")
    old = next(label for label in _labels(page.panel) if label.text() == title)
    page.panel.set_lane_records([LANE])  # fills the body again at once
    assert old.isHidden()  # deleted only later, by the event loop
    qapp.processEvents()
    assert [label.text() for label in _labels(page.panel)].count(title) == 1
    page.close()


def test_the_maps_signals_reach_the_page(qapp):
    probe = _Probe()
    page = RoutesPage(map_factory=lambda: probe)
    seen: list = []
    page.lineSelected.connect(lambda key: seen.append(("line", key)))
    page.hotspotRequested.connect(lambda: seen.append(("hotspot", None)))
    page.importRequested.connect(lambda kind: seen.append(("import", kind)))

    probe.lineActivated.emit("main")
    probe.hotspotActivated.emit()
    probe.importRequested.emit("file")

    assert seen == [("line", "main"), ("hotspot", None), ("import", "file")]


def test_the_network_details_button_asks_for_the_network_page(qapp):
    page = RoutesPage(map_factory=_Probe)
    asked: list[int] = []
    page.networkDetailsRequested.connect(lambda: asked.append(1))
    assert page.btn_network_details.text() == tr("Network details")
    page.btn_network_details.click()
    assert asked == [1]


# -- the quiet "Reconnect to apply" bar ----------------------------------------

def test_the_bar_is_hidden_until_the_page_shows_it(qapp):
    page = RoutesPage(map_factory=_Probe)
    assert page.bar.isHidden()
    page.show_reconnect_bar(True)
    assert not page.bar.isHidden()
    page.show_reconnect_bar(False)
    assert page.bar.isHidden()


def test_the_bars_button_only_reports_a_reconnect(qapp):
    """The page never reconnects on its own: the button is the only way, and
    it says so through `reconnectRequested`."""
    page = RoutesPage(map_factory=_Probe)
    asked: list[int] = []
    page.reconnectRequested.connect(lambda: asked.append(1))
    page.show_reconnect_bar(True)
    assert page.bar_label.text() == tr("Reconnect to apply")
    assert page.btn_reconnect.text() == tr("Reconnect")
    page.btn_reconnect.click()
    assert asked == [1]


def test_the_add_button_offers_the_three_ways_and_the_page_reports_each(qapp):
    """The "+" button's own menu: the file, the link and the QR, each one
    reported by name so the owner -- not the page -- picks the dialog."""
    page = RoutesPage(map_factory=_Probe)
    asked: list[str] = []
    page.importRequested.connect(asked.append)
    menu = page.btn_add.menu()
    assert menu is not None
    assert [action.text() for action in menu.actions()] == [
        tr("WireGuard or OpenVPN file"), tr("Paste a link"), tr("QR image")]
    for action in menu.actions():
        action.trigger()
    assert asked == ["file", "link", "qr"]


def test_a_dropped_file_is_reported_with_its_path(qapp, tmp_path):
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    path = _write(tmp_path, "drop.conf", "[Interface]\nPrivateKey = x\n")
    page = RoutesPage(map_factory=_Probe)
    dropped: list[str] = []
    page.droppedFile.connect(dropped.append)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    page.dropEvent(QDropEvent(QPoint(4, 4), Qt.CopyAction, mime,
                              Qt.LeftButton, Qt.NoModifier))
    assert [Path(p) for p in dropped] == [path]
    # A drop with no file in it (a text selection, say) is left alone.
    plain = QMimeData()
    plain.setText("just some text")
    event = QDropEvent(QPoint(4, 4), Qt.CopyAction, plain,
                       Qt.LeftButton, Qt.NoModifier)
    page.dropEvent(event)
    assert [Path(p) for p in dropped] == [path]


def test_a_dropped_file_that_is_not_a_tunnel_goes_to_the_import(window, qapp,
                                                                tmp_path,
                                                                monkeypatch):
    """The window's own drop: a `.conf` with an [Interface] opens the tunnel
    dialog, and anything else goes on as today -- the existing import."""
    from xrayui.ui.main_window import PAGE_ROUTES

    window._show_page(PAGE_ROUTES)
    qapp.processEvents()
    opened: list = []
    imported: list = []
    monkeypatch.setattr(window, "_add_tunnel", opened.append)
    monkeypatch.setattr(window, "_import", lambda: imported.append(1))
    window._add_line_file(str(_write(tmp_path, "wg.conf", WG_CONF)))
    window._add_line_file(str(_write(tmp_path, "notes.txt", "hello\n")))
    assert opened == [tmp_path / "wg.conf"]
    assert imported == [1]


def test_the_plus_menu_opens_the_import_for_the_link_and_the_qr(window, qapp,
                                                               monkeypatch):
    from xrayui.ui.main_window import PAGE_ROUTES

    window._show_page(PAGE_ROUTES)
    qapp.processEvents()
    opened: list = []
    monkeypatch.setattr(window, "_add_tunnel", opened.append)
    monkeypatch.setattr(window, "_import", lambda: opened.append("import"))
    for kind in ("link", "qr"):
        window._add_line(kind)
    assert opened == ["import", "import"]
    # The file asks for the dialog, with no path: its own Choose button asks.
    window._add_line("file")
    assert opened[-1] is None


def test_the_tunnel_dialog_saves_the_lane_and_selects_it(window, qapp, tmp_path,
                                                        monkeypatch):
    """A WireGuard file chosen "beside the main server": the record is saved,
    the map is redrawn with it, and its line is the one on screen."""
    from xrayui.ui.main_window import PAGE_ROUTES

    window._show_page(PAGE_ROUTES)
    qapp.processEvents()
    path = _write(tmp_path, "wg.conf", WG_CONF)
    # The modal loop never returns offscreen: fill the dialog in and accept it
    # before `exec()` hands the answer back.
    filled: list = []

    def _exec(self, *a, **k):
        first = self._parsed
        self.open_file(path)
        _landed(qapp, self, first)
        self.beside_main.click()
        self._accept()
        filled.append(self.result_record)
        return int(bool(self.result_record))

    monkeypatch.setattr(lane_dialog.LaneDialog, "exec", _exec)
    window._add_line("file")
    qapp.processEvents()

    record = filled[0]
    assert record is not None
    assert window.lane_store.get(record.uid).wants == ["10.10.0.0/16"]
    # The new line is the one selected, with its details open.
    page = window.routes_page
    assert page.panel.record is not None
    assert page.panel.record.uid == record.uid
    assert page.panel.record.name == "wg"


def test_a_wireguard_file_chosen_as_the_main_server_becomes_a_server(window,
                                                                     qapp,
                                                                     tmp_path,
                                                                     monkeypatch):
    """The other choice: no lane is saved, and the Servers list gets the file
    as a server -- what the old Import action did."""
    from xrayui.ui.main_window import PAGE_ROUTES

    window._show_page(PAGE_ROUTES)
    qapp.processEvents()
    path = _write(tmp_path, "wg.conf", WG_CONF)
    filled: list = []

    def _exec(self, *a, **k):
        first = self._parsed
        self.open_file(path)
        _landed(qapp, self, first)
        self._accept()  # the default is "Use as main server"
        filled.append(self.result_record)
        return int(bool(self.result_record))

    monkeypatch.setattr(lane_dialog.LaneDialog, "exec", _exec)
    window._add_line("file")
    qapp.processEvents()

    assert window.lane_store.list() == []
    saved = window.store.list()
    assert [p.name for p in saved] == ["wg"]
    assert saved[0].protocol == "wireguard"
    assert window.store.active_uid() == saved[0].uid
    assert window.step_label.text() == tr("Imported {n} server(s).", n=1)
    assert filled[0] is not None


# -- adding a tunnel ------------------------------------------------------


PRIV = base64.b64encode(bytes(range(32))).decode()
PUB = base64.b64encode(bytes(range(32, 64))).decode()

WG_CONF = ("[Interface]\n"
           f"PrivateKey = {PRIV}\n"
           "Address = 10.13.0.2/32\n"
           "\n"
           "[Peer]\n"
           f"PublicKey = {PUB}\n"
           "Endpoint = 203.0.113.10:51820\n"
           "AllowedIPs = 10.10.0.0/16\n"
           "PersistentKeepalive = 25\n")

OVPN_WITH_LOGIN = ("client\n"
                   "dev tun\n"
                   "remote 203.0.113.11 1194 udp\n"
                   "auth-user-pass\n"
                   "route 192.168.50.0 255.255.255.0\n"
                   "remote-cert-tls server\n"
                   "<ca>\n"
                   "-----BEGIN CERTIFICATE-----\n"
                   "ROOT\n"
                   "-----END CERTIFICATE-----\n"
                   "</ca>\n")


def _write(tmp_path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def warns(monkeypatch):
    """Capture QMessageBox.warning instead of blocking on a modal."""
    seen: list = []
    monkeypatch.setattr(lane_dialog.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: seen.append(a[2])),
                        raising=False)
    return seen


def _landed(qapp, dialog, first) -> None:
    """Spin the event loop until the dialog's own read has come back. The read
    runs on the pool's thread and lands through a queued signal, so waiting
    for it is a race, not a call."""
    assert _wait(qapp, lambda: dialog._parsed is not first), \
        "the file read never came back"


def _wait(qapp, predicate, tries: int = 400) -> bool:
    """Spin the event loop until *predicate* holds. A background read lands
    through a queued signal, so the answer is a race, not a call."""
    for _ in range(tries):
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    qapp.processEvents()
    return predicate()


def test_a_good_wireguard_file_fills_the_dialog(qapp, tmp_path, warns):
    path = _write(tmp_path, "wg.conf", WG_CONF)
    dlg = lane_dialog.LaneDialog()
    first = dlg._parsed
    dlg.open_file(path)
    _landed(qapp, dlg, first)

    assert dlg._parsed.kind == lane_dialog.KIND_WIREGUARD
    assert dlg._parsed.error == ""
    # The name is the file's own, the address is the peer's endpoint, and the
    # file's AllowedIPs are the ranges on offer, ticked.
    assert dlg.name.text() == "wg"
    assert dlg.server.text() == "203.0.113.10"
    assert [(box.text(), box.isChecked()) for box, _ in dlg._range_rows] == [
        (ltr("10.10.0.0/16"), True)]
    # A WireGuard .conf is the one file that may become the main server. The
    # dialog is not on screen here, so a frame's own visibility is read as
    # "not hidden", not as "isVisible" (a child of a hidden window is not
    # visible whatever it was asked to be).
    assert not dlg.use_box.isHidden()
    assert dlg.as_main.isChecked() and not dlg.beside_main.isChecked()
    assert dlg.credentials.isHidden()


def test_a_good_openvpn_file_asks_for_the_login(qapp, tmp_path, warns):
    path = _write(tmp_path, "home.ovpn", OVPN_WITH_LOGIN)
    dlg = lane_dialog.LaneDialog()
    first = dlg._parsed
    dlg.open_file(path)
    _landed(qapp, dlg, first)

    assert dlg._parsed.kind == lane_dialog.KIND_OPENVPN
    assert dlg.server.text() == "203.0.113.11"
    assert [(box.text(), box.isChecked()) for box, _ in dlg._range_rows] == [
        (ltr("192.168.50.0/24"), True)]
    # An OpenVPN file always runs beside the main server: no choice to make.
    assert dlg.use_box.isHidden()
    assert not dlg.credentials.isHidden()

    # Without both credentials the dialog refuses, in one sentence.
    dlg._accept()
    assert warns == [tr("This tunnel needs a user name and a password.")]
    assert dlg.result_record is None
    dlg.user.setText("office")
    dlg.password.setText("s3cret")
    dlg._accept()
    record = dlg.result_record
    assert record is not None
    assert (record.kind, record.wants, record.server_ip) == (
        "openvpn", ["192.168.50.0/24"], "203.0.113.11")
    assert (record.username, record.password) == ("office", "s3cret")


def test_a_broken_file_says_what_is_wrong(qapp, tmp_path, warns):
    # [Interface] and nothing else: no [Peer], so no tunnel to run.
    path = _write(tmp_path, "broken.conf", "[Interface]\nPrivateKey = x\n")
    dlg = lane_dialog.LaneDialog()
    first = dlg._parsed
    dlg.open_file(path)
    _landed(qapp, dlg, first)

    assert dlg._parsed.kind == lane_dialog.KIND_WIREGUARD
    assert dlg._parsed.error == tr("The file has no [Peer] section.")
    # Nothing is filled in from a file that could not be read.
    assert dlg.server.text() == ""
    assert dlg._range_rows == []


def test_a_file_over_a_megabyte_is_refused(qapp, tmp_path, warns):
    # 1 MB is the limit; this one is a little over it.
    text = "client\nremote h 1194 udp\n" + "# pad\n" * 200_000
    path = _write(tmp_path, "big.ovpn", text)
    assert path.stat().st_size > lane_dialog.MAX_FILE_BYTES == 1024 * 1024
    dlg = lane_dialog.LaneDialog()
    first = dlg._parsed
    dlg.open_file(path)
    _landed(qapp, dlg, first)
    mb = round(path.stat().st_size / (1024 * 1024))
    assert dlg._parsed.error == tr("That file is too big to read ({mb} MB).",
                                   mb=mb)
    assert lane_dialog.is_tunnel_file(path) is False
    # And the window sends such a file to the existing import, not here.
    assert lane_dialog.read_file(path).text == ""


def test_a_binary_file_is_read_once_without_raising(qapp, tmp_path):
    path = tmp_path / "hostile.conf"
    path.write_bytes(b"\x00\x01\x02\xff\xfe[Interface]\nPrivateKey = x\n")
    parsed = lane_dialog.read_file(path)
    # Read once and never raised out of: the invalid UTF-8 became replacement
    # characters, and what is missing is said in words.
    assert parsed.error == tr("The file has no [Peer] section.")
    assert "\ufffd" in parsed.text
    assert parsed.kind == lane_dialog.KIND_WIREGUARD
    # It does have an [Interface], so this dialog takes it and says what is
    # missing rather than the window dropping it on the floor.
    assert lane_dialog.is_tunnel_file(path) is True


def test_cancel_stores_nothing(qapp, tmp_path, warns):
    path = _write(tmp_path, "wg.conf", WG_CONF)
    dlg = lane_dialog.LaneDialog()
    first = dlg._parsed
    dlg.open_file(path)
    _landed(qapp, dlg, first)
    dlg.reject()
    assert dlg.result_record is None
    assert warns == []
    # And the same file twice is one read: the second open_file does not start
    # a second read.
    worker = dlg._read_worker
    dlg.open_file(path)
    assert dlg._read_worker is worker


def test_no_key_and_no_password_reach_the_log(qapp, tmp_path, monkeypatch):
    """A private key and a password must not reach the log the user reads, the
    record's own repr, or the profile the Servers list gets -- the places the
    objects that hold them end up in."""
    from xrayui import paths as paths_mod

    log = tmp_path / "xray.log"
    monkeypatch.setattr(paths_mod, "log_file", lambda: log)
    conf = _write(tmp_path, "wg.conf", WG_CONF)
    secret = "s3cr3t-pass"

    parsed = lane_dialog.read_file(conf)
    dlg = lane_dialog.LaneDialog(parsed=parsed)
    dlg.user.setText("office")
    dlg.password.setText(secret)
    dlg._accept()
    record = dlg.result_record
    assert record is not None and record.password == secret

    for text in (repr(record), repr(parsed), repr(parsed.profile), repr(dlg)):
        assert secret not in text, text
    # The WireGuard file's own private key never appears in any of them either.
    assert parsed.profile.private_key_hex not in repr(parsed)

    # The window then hands the .conf to the existing import: the profile it
    # makes for the Servers list carries the key, and the log the user reads
    # still holds nothing but the one line about the import.
    from xrayui.ui import main_window as mw

    window = mw.MainWindow(elevated=False)
    try:
        window._show_page(main_window.PAGE_ROUTES)
        qapp.processEvents()
        window._tunnel_as_main(record)
        qapp.processEvents()
        saved = window.store.list()
        # The name is the one the user left in the dialog; the address, the
        # port and the peer's public key are the file's.
        assert [p.name for p in saved] == ["wg"]
        assert (saved[0].protocol, saved[0].address, saved[0].port) == (
            "wireguard", "203.0.113.10", 51820)
        assert saved[0].pbk == PUB
        assert secret not in repr(saved[0])
        assert window.step_label.text() == tr("Imported {n} server(s).", n=1)
        assert secret not in window.log.visible_text()
    finally:
        window.close()


# -- the default factory -------------------------------------------------------

def test_the_page_draws_with_the_route_map(qapp):
    page = RoutesPage()
    assert type(page.map) is RouteMap
    page.set_state(STATE)
    assert page.map._state is STATE


# -- the real window -----------------------------------------------------------

def test_a_range_added_beside_learned_ones_keeps_them(window):
    record = store_mod.LaneRecord(kind="openvpn", name="Office",
                                  learned=["10.99.0.0/16"])
    window.lane_store.save(record)
    window._refresh_routes()
    window._select_line("lane:" + record.uid)
    panel = window.routes_page.panel
    panel.range_edit.setText("10.20.0.0/16")
    panel._add()
    assert window.lane_store.get(record.uid).wants == ["10.99.0.0/16", "10.20.0.0/16"]


def test_the_map_follows_a_tunnel_that_changes_by_itself(qapp, window, monkeypatch):
    from xrayui.core.lanes import ovpnrun
    from xrayui.ui import main_window

    record = store_mod.LaneRecord(kind="openvpn", name="Office")
    window.lane_store.save(record)
    now = {"status": ovpnrun.Status(uid=record.uid, state="connecting")}
    monkeypatch.setattr(ovpnrun, "status", lambda uid, **_kw: now["status"])
    monkeypatch.setattr(ovpnrun, "statuses", lambda: (
        (record.uid, now["status"].state, now["status"].reason),))
    monkeypatch.setattr(window.conn, "is_connected", lambda: True)
    monkeypatch.setattr(window.conn.xray, "is_running", lambda: True)
    window._show_page(main_window.PAGE_ROUTES)
    window._select_line("lane:" + record.uid)
    window._refresh_status()
    panel = window.routes_page.panel
    assert panel.state_label.text() == tr("Connecting…")

    # It came up and learned a range: the open panel shows both.
    saved = window.lane_store.get(record.uid)
    saved.learned = ["10.99.0.0/16"]
    window.lane_store.save(saved)
    now["status"] = ovpnrun.Status(uid=record.uid, state=ovpnrun.NEEDS_RECONNECT)
    window._refresh_status()
    assert panel.note_label.text() == tr("The server sent its ranges. Reconnect to use them.")
    assert not panel.note_label.isHidden()
    qapp.processEvents()
    assert ltr("10.99.0.0/16") in [label.text() for label in _labels(panel)]

    now["status"] = ovpnrun.Status(uid=record.uid, state="up")
    window._refresh_status()
    assert panel.state_label.text() == tr("Connected")
    assert panel.note_label.isHidden()

    # Nothing changed: the map is left alone.
    drawn = []
    monkeypatch.setattr(window, "_draw_routes", lambda: drawn.append(1))
    window._refresh_status()
    assert drawn == []


def test_the_map_is_drawn_before_the_network_is_read(window, monkeypatch):
    """A slow read must not leave the page empty: what the app knows already
    is on the map at once."""
    waiting = []
    monkeypatch.setattr(window, "_run_async", lambda work, done: waiting.append(done))
    window.lane_store.save(store_mod.LaneRecord(kind="wireguard", name="Office",
                                                wants=["10.10.0.0/16"]))
    window._refresh_routes()
    assert waiting
    assert "Office" in [line.name for line in window.routes_page.map._state.lines]


def test_the_routes_item_opens_the_page_and_servers_still_works(window, qapp):
    from xrayui.ui.main_window import PAGE_ROUTES, PAGE_SERVERS

    window.sidebar.item_routes.click()
    qapp.processEvents()
    assert window._stack.currentWidget() is window.routes_page
    assert window._stack.currentIndex() == PAGE_ROUTES
    assert window.toolbar.title.text() == tr("Routes")
    assert window.sidebar.item_routes.isChecked()

    window.sidebar.item_servers.click()
    qapp.processEvents()
    assert window._stack.currentIndex() == PAGE_SERVERS
    assert window.sidebar.item_servers.isChecked()
    assert window.toolbar.title.text() == tr("Servers")


def test_the_network_item_is_gone_and_the_page_still_opens(window, qapp,
                                                            monkeypatch):
    """Network left the sidebar: its page is reached from the Routes page's
    own button, and left again by that page's back button."""
    from xrayui.ui.main_window import PAGE_NETWORK, PAGE_ROUTES

    assert not hasattr(window.sidebar, "item_network")
    assert [item.text() for item in window.sidebar._nav_items] == [
        tr(text) for text in ("Routes", "Servers", "Subscriptions", "Routing",
                              "DNS", "Activity", "Chains")]

    window.routes_page.btn_network_details.click()
    qapp.processEvents()
    assert window._stack.currentIndex() == PAGE_NETWORK
    assert window.toolbar.title.text() == tr("Network")
    # The Routes item stays ticked: the page it opened is still the one on
    # screen behind the Network page, and no item opens this one.
    assert window.sidebar.page_of_item(0) == PAGE_ROUTES
    assert not [index for index in range(7)
                if window.sidebar.page_of_item(index) == PAGE_NETWORK]

    window.network_page.btn_back.click()
    qapp.processEvents()
    assert window._stack.currentIndex() == PAGE_ROUTES
    assert window.sidebar.item_routes.isChecked()
    assert window.toolbar.title.text() == tr("Routes")


def test_the_window_opens_on_the_page_this_machine_has_a_reason_for(window,
                                                                    qapp):
    """A saved line means the map is the place to start; no server at all
    means the same, because there would be nothing to pick."""
    from xrayui.core.profiles import Profile
    from xrayui.ui.main_window import PAGE_ROUTES, PAGE_SERVERS

    # No lane, no proxy, no site route, and no server: Routes.
    assert window._start_page() == PAGE_ROUTES

    window.store.save(Profile(name="Frankfurt", address="de.example.com",
                              port=443, id="u", uid="srv"))
    assert window._start_page() == PAGE_SERVERS

    window.lane_store.save(store_mod.LaneRecord(
        kind="wireguard", name="Office", wants=["10.10.0.0/16"],
        server_ip="203.0.113.10"))
    assert window._start_page() == PAGE_ROUTES


def test_showing_the_page_draws_the_map_from_what_the_window_knows(window, qapp,
                                                            monkeypatch):
    from xrayui.ui.main_window import PAGE_ROUTES

    monkeypatch.setattr(window, "_run_async",
                        lambda work, done: done(result=work()))
    # The window opens on this page already (no server, no saved lane), so
    # _show_page() is a no-op here: the read below is what draws the map.
    assert window._stack.currentIndex() == PAGE_ROUTES
    window._refresh_routes()
    qapp.processEvents()
    # Nothing is saved yet: no server, no lane, no proxy -- a first run.
    assert isinstance(window.routes_page.map, RouteMap)
    assert window.routes_page.map._state.phase == "first_run"

    window.lane_store.save(store_mod.LaneRecord(kind="wireguard", name="Office",
                                                wants=["10.10.0.0/16"]))
    window._refresh_routes()
    qapp.processEvents()
    state = window.routes_page.map._state
    assert state.phase == "off"
    # The drawing order is the planner's: blocked, then the lanes, then main,
    # direct and the proxies -- the lane keeps its place before the main one.
    keys = [line.key for line in state.lines]
    assert keys.index("lane:" + window.lane_store.list()[0].uid) < keys.index("main")
    assert "Office" in [line.name for line in state.lines]


# -- the quiet "Reconnect to apply" bar, in the real window -----------------

def _connected(window, monkeypatch, profile):
    """Pretend a tunnel is up: the connection's own state file says so, and
    `is_connected()` reads that file. `running_lanes` is the reference the
    quiet bar reads, so it is taken here as a real connect would take it."""
    from xrayui.core.network import DnsState, Interface

    window.conn.state.save(Interface("eth0", "192.0.2.2", "192.0.2.1"),
                           "203.0.113.10", 7, DnsState(), profile_uid=profile.uid)
    monkeypatch.setattr(window.conn, "is_connected", lambda: True)
    window._remember_running_lanes()


def _lane_saved(window, name="Office", wants=("10.10.0.0/16",)):
    record = window.lane_store.save(store_mod.LaneRecord(
        kind="wireguard", name=name, wants=list(wants),
        server_ip="203.0.113.10"))
    return record


def test_a_change_while_connected_shows_the_bar(window, qapp, monkeypatch):
    """A lane saved while the tunnel is up: the bar comes up, and the
    reconnect it offers is the existing one."""
    from xrayui.core.profiles import Profile

    monkeypatch.setattr(window, "_run_async",
                        lambda work, done: done(result=work()))
    profile = window.store.save(Profile(name="Frankfurt", address="de.example.com",
                                        port=443, id="u", uid="srv"))
    window.store.set_active(profile.uid)
    _connected(window, monkeypatch, profile)
    window._refresh_routes()
    qapp.processEvents()
    assert window.routes_page.bar.isHidden()

    record = _lane_saved(window)
    window._refresh_routes()
    qapp.processEvents()
    page = window.routes_page
    assert not page.bar.isHidden()
    assert page.bar_label.text() == tr("Reconnect to apply")

    # The bar's button is the window's own reconnect -- and nothing else runs.
    asked: list = []
    monkeypatch.setattr(window, "_reconnect_now", lambda: asked.append(1))
    page.btn_reconnect.click()
    qapp.processEvents()
    assert asked == [1]

    # The reference the bar reads: the store now differs from it.
    facts = window._routes_facts()
    assert routes_state.lanes_differ(facts)
    assert facts.running_lanes != routes_state.running_lanes_of(
        window.lane_store.list())
    assert record.uid in [rec.uid for rec in facts.lanes]


def test_a_reconnect_makes_the_bar_go_away(window, qapp, monkeypatch):
    """After the reconnect lands, the store and the tunnel agree again: the
    bar goes, and no reconnect happened before the click."""
    from xrayui.core.profiles import Profile

    monkeypatch.setattr(window, "_run_async",
                        lambda work, done: done(result=work()))
    profile = window.store.save(Profile(name="Frankfurt", address="de.example.com",
                                        port=443, id="u", uid="srv"))
    window.store.set_active(profile.uid)
    _connected(window, monkeypatch, profile)
    window._refresh_routes()
    qapp.processEvents()

    record = _lane_saved(window)
    window._refresh_routes()
    qapp.processEvents()
    assert not window.routes_page.bar.isHidden()

    # The user's click: _reconnect_now, then _on_conn_done, which is where the
    # reference is taken again.
    calls: list = []
    monkeypatch.setattr(window.conn, "reconnect",
                        lambda target: calls.append(("reconnect", target.uid)))
    window.routes_page.btn_reconnect.click()
    qapp.processEvents()
    assert calls == [("reconnect", profile.uid)]

    facts = window._routes_facts()
    assert routes_state.lanes_differ(facts) is False
    assert window.routes_page.bar.isHidden()
    assert record.uid in [entry[0] for entry in facts.running_lanes]


def test_a_disconnect_sends_the_bar_away(window, qapp, monkeypatch):
    """Nothing is connected, so nothing is behind: the bar goes with the
    tunnel."""
    from xrayui.core.profiles import Profile

    monkeypatch.setattr(window, "_run_async",
                        lambda work, done: done(result=work()))
    profile = window.store.save(Profile(name="Frankfurt", address="de.example.com",
                                        port=443, id="u", uid="srv"))
    window.store.set_active(profile.uid)
    _connected(window, monkeypatch, profile)
    window._refresh_routes()
    record = _lane_saved(window)
    window._refresh_routes()
    qapp.processEvents()
    assert not window.routes_page.bar.isHidden()

    window._running_lanes = None      # what a disconnect leaves behind
    window._refresh_routes()
    qapp.processEvents()
    assert window.routes_page.bar.isHidden()
    assert window.lane_store.list() == [record]


def test_no_change_no_bar(window, qapp, monkeypatch):
    """Connected with a lane the tunnel already carries: no bar, and no
    reconnect asked for."""
    from xrayui.core.profiles import Profile

    monkeypatch.setattr(window, "_run_async",
                        lambda work, done: done(result=work()))
    profile = window.store.save(Profile(name="Frankfurt", address="de.example.com",
                                        port=443, id="u", uid="srv"))
    window.store.set_active(profile.uid)
    record = _lane_saved(window)
    _connected(window, monkeypatch, profile)
    window._refresh_routes()
    qapp.processEvents()
    assert window.routes_page.bar.isHidden()
    assert window._running_lanes == routes_state.running_lanes_of(
        window.lane_store.list())
    assert record.uid in [entry[0] for entry in window._running_lanes]


# -- the connection card on the Routes page, in the real window ----------------

def test_the_window_has_one_connection_card_and_routes_shows_it(window, qapp):
    """No server saved and no line: the window opens on Routes, and the card
    is at the top of it -- the only ConnectionHeader in the window."""
    from xrayui.ui.connection_header import ConnectionHeader
    from xrayui.ui.main_window import PAGE_ROUTES

    assert window._stack.currentIndex() == PAGE_ROUTES
    cards = window.findChildren(ConnectionHeader)
    assert cards == [window.status_card], cards
    assert window.status_card.parent() is window.routes_page
    assert window.routes_page.header_slot.indexOf(window.status_card) == 0
    window.show()
    qapp.processEvents()
    assert window.status_card.isVisible()
    # The card is above the map: the page's own layout puts it first.
    assert window.routes_page.layout().itemAt(0).layout() is \
        window.routes_page.header_slot


def test_the_card_is_on_both_pages_and_stays_one(window, qapp):
    """Going to Servers and back moves the same widget, never copies it."""
    from xrayui.core.profiles import Profile
    from xrayui.ui.connection_header import ConnectionHeader
    from xrayui.ui.main_window import PAGE_ROUTES, PAGE_SERVERS

    card = window.status_card
    window.store.save(Profile(name="Frankfurt", address="de.example.com",
                              port=443, id="u", uid="srv"))
    window._show_page(PAGE_SERVERS)
    qapp.processEvents()
    assert card.parent() is window.servers_page
    assert window.servers_page.header_slot.indexOf(card) == 0

    window._show_page(PAGE_ROUTES)
    qapp.processEvents()
    assert card.parent() is window.routes_page
    assert window.findChildren(ConnectionHeader) == [card]
    window.show()
    qapp.processEvents()
    assert window.status_card.isVisible()


def test_connect_works_from_the_card_on_either_page(window, qapp, monkeypatch):
    """The card is one widget and the window's one Connect handler: pressing
    it on Routes and on Servers both reach that handler."""
    from xrayui.core.profiles import Profile
    from xrayui.ui.main_window import PAGE_ROUTES, PAGE_SERVERS

    monkeypatch.setattr(window, "_run_async",
                        lambda work, done: done(result=work()))
    profile = window.store.save(Profile(name="Frankfurt",
                                        address="de.example.com", port=443,
                                        id="u", uid="srv"))
    window.store.set_active(profile.uid)
    asked: list = []
    monkeypatch.setattr(window.conn, "connect",
                        lambda prof: asked.append(prof.uid))

    for page in (PAGE_ROUTES, PAGE_SERVERS):
        window._show_page(page)
        qapp.processEvents()
        assert window.status_card.parent() is window._page_widgets[page]
        window.status_card.btn_connect.click()
        qapp.processEvents()
    assert asked == [profile.uid, profile.uid]


def test_the_window_opens_on_routes_only_for_a_lane_or_no_server(window, qapp):
    """A local proxy or a site route alone is not a reason to open on the
    map: today's users keep opening on Servers."""
    from xrayui.core.profiles import Profile
    from xrayui.ui.main_window import PAGE_ROUTES, PAGE_SERVERS

    window.store.save(Profile(name="Frankfurt", address="de.example.com",
                              port=443, id="u", uid="srv"))
    window.settings["local_proxies"] = [{"port": 10820, "profile_uid": "srv"}]
    window.settings["site_routes"] = [
        {"profile_uid": "srv", "domains": ["a.example"]}]
    assert window._start_page() == PAGE_SERVERS

    window.settings["serverless"] = {"enabled": True}
    assert window._start_page() == PAGE_SERVERS

    window.lane_store.save(store_mod.LaneRecord(kind="wireguard", name="Office"))
    assert window._start_page() == PAGE_ROUTES


def test_the_page_has_no_title_of_its_own_and_the_row_is_small(window, qapp):
    """The title row above the page already says "Routes", so the page's own
    heading is gone; the two buttons are the small ones on the trailing end."""
    from PySide6.QtWidgets import QLabel

    page = window.routes_page
    # Nothing of the page's own sits above the map any more: the heading is
    # gone, and the card and the two buttons take its place. (The panel holds
    # one empty heading of its own, filled in when a line is selected.)
    own = [label for label in page.findChildren(QLabel)
           if label.parent() is page]
    assert own == []
    assert [label for label in page.findChildren(QLabel)
            if label.objectName() == "H1" and label.parent() not in (page.panel,
                                                                    window.status_card)] == []
    # The panel keeps its own heading for the selected line's name.
    assert any(label.objectName() == "H1"
               for label in page.panel.findChildren(QLabel))
    assert page.btn_network_details.objectName() == "SmallAction"
    assert page.btn_add.objectName() == "SmallAction"
    # The two share the page's own row, with nothing before them but the
    # stretch: on the trailing side, in the reading order of the layout.
    row = next(inner for index in range(page.layout().count())
               for inner in [page.layout().itemAt(index).layout()]
               if inner is not None and any(
                   inner.itemAt(where).widget() is page.btn_add
                   for where in range(inner.count())))
    assert row.indexOf(page.btn_network_details) < row.indexOf(page.btn_add)
    # Nothing after them but each other: the row ends with the "+" button.
    assert row.count() == row.indexOf(page.btn_add) + 1


def test_the_cards_connect_button_is_the_one_the_window_wires(window, qapp,
                                                             monkeypatch):
    """Moving the card between pages keeps its wiring: the window's own
    handlers are still what it calls."""
    from xrayui.core.profiles import Profile
    from xrayui.ui.main_window import PAGE_ROUTES, PAGE_SERVERS

    asked: list = []
    for name in ("_connect", "_disconnect", "_cleanup", "_reconnect_now"):
        monkeypatch.setattr(window, name, lambda _n=name: asked.append(_n))
    window.store.save(Profile(name="Frankfurt", address="de.example.com",
                              port=443, id="u", uid="srv"))
    for page in (PAGE_ROUTES, PAGE_SERVERS):
        window._show_page(page)
        window.status_card.btn_connect.click()
        window.status_card.btn_disconnect.click()
        window.status_card.btn_reconnect.click()
    qapp.processEvents()
    assert asked == ["_connect", "_reconnect_now"] * 2


# -- the ticket strip, the drop and the receipt ------------------------------

def _sites_of(window) -> list:
    """The saved site route list, read straight off the settings."""
    return list(window.settings.get("site_routes") or [])


def test_the_page_draws_the_saved_sites_as_tickets(window, qapp):
    """The strip holds the saved sites: the window hands the list over when
    it draws the map."""
    from xrayui.core.profiles import Profile

    window.store.save(Profile(name="Frankfurt", address="de.example.com",
                              port=443, id="u", uid="srv"))
    window.settings["site_routes"] = [
        {"profile_uid": "srv", "domains": ["example.com"], "enabled": True}]
    window._show_page(main_window.PAGE_ROUTES)
    window._refresh_routes()
    qapp.processEvents()
    keys = [ticket.property("ticketKey")
            for ticket in window.routes_page.tickets._tickets]
    assert "site:example.com" in keys


def test_a_drop_saves_the_list_and_shows_the_receipt(window, qapp, monkeypatch):
    """A drop on a line: the window saves the list, keeps the old one for
    Undo, refreshes the map and the badges, and shows the receipt."""
    from xrayui.core.profiles import Profile

    profile = window.store.save(Profile(name="Frankfurt",
                                        address="de.example.com", port=443,
                                        id="u", uid="srv"))
    window.store.set_active(profile.uid)
    window.settings["site_routes"] = []
    window._show_page(main_window.PAGE_ROUTES)
    qapp.processEvents()

    page = window.routes_page
    # The drop's own answer: the saved list with the ticket assigned.
    items = [{"profile_uid": "srv", "domains": ["domain:youtube.com"],
              "enabled": True, "target": "server"}]
    page.siteRoutesChanged.emit(items, "Saved.")
    qapp.processEvents()

    assert _sites_of(window) == items
    assert not page.receipt.isHidden()
    assert page.receipt_label.text()
    assert not page.btn_undo.isHidden()
    # Not connected: nothing to reconnect.
    assert page.btn_receipt_reconnect.isHidden()
    # The badges were refreshed: the server now carries one site.
    uses = main_window.routes_state.server_uses(
        window.settings.get("local_proxies") or [],
        window.settings.get("site_routes") or [])
    assert uses["srv"].sites == 1


def test_undo_twice_walks_back_both_drops(window, qapp):
    """Undo restores the exact list from before each drop, one press at a
    time: two drops, two undos, back to the empty list."""
    from xrayui.core.profiles import Profile

    profile = window.store.save(Profile(name="Frankfurt",
                                        address="de.example.com", port=443,
                                        id="u", uid="srv"))
    window.store.set_active(profile.uid)
    window.settings["site_routes"] = []
    window._show_page(main_window.PAGE_ROUTES)
    qapp.processEvents()
    page = window.routes_page

    first = [{"profile_uid": "srv", "domains": ["domain:youtube.com"],
              "enabled": True, "target": "server"}]
    second = [{"profile_uid": "srv", "domains": ["domain:youtube.com",
                                                 "domain:instagram.com"],
               "enabled": True, "target": "server"}]
    page.siteRoutesChanged.emit(first, "Saved.")
    qapp.processEvents()
    assert _sites_of(window) == first
    page.siteRoutesChanged.emit(second, "Saved.")
    qapp.processEvents()
    assert _sites_of(window) == second

    # Undo once: the first list, exactly.
    page.btn_undo.click()
    qapp.processEvents()
    assert _sites_of(window) == first
    # Undo twice: the empty list, exactly.
    page.btn_undo.click()
    qapp.processEvents()
    assert _sites_of(window) == []
    # And no third undo: nothing left to walk back.
    page.btn_undo.click()
    qapp.processEvents()
    assert _sites_of(window) == []


def test_undo_never_overwrites_a_later_change(window, qapp):
    window.settings["site_routes"] = []
    dropped = [{"profile_uid": "", "domains": ["domain:a.example"],
                "enabled": True, "target": "direct"}]
    elsewhere = [{"profile_uid": "", "domains": ["domain:b.example"],
                  "enabled": True, "target": "block"}]
    window.routes_page.siteRoutesChanged.emit(dropped, "Saved.")
    window.settings["site_routes"] = elsewhere
    window.routes_page.btn_undo.click()
    assert _sites_of(window) == elsewhere
    assert window.routes_page.btn_undo.isHidden()


def test_the_receipt_asks_for_a_reconnect_and_then_says_it_is_active(
        window, qapp, monkeypatch):
    monkeypatch.setattr(window.conn, "is_connected", lambda: True)
    page = window.routes_page
    asked = []
    monkeypatch.setattr(window, "_reconnect", lambda *a: asked.append(1),
                        raising=False)
    page.siteRoutesChanged.emit([], "Saved.")
    assert not page.btn_receipt_reconnect.isHidden() and not asked
    page.receipt_applied()
    assert page.btn_receipt_reconnect.isHidden()
    assert tr("It is active now.") in page.receipt_label.text()


def test_a_drop_renders_through_siteroutes_prepare_without_a_warning(
        window, qapp):
    """The saved settings after a drop: `siteroutes.prepare()` renders them
    with no warning at all."""
    from xrayui.core import siteroutes
    from xrayui.core.profiles import Profile

    profile = window.store.save(Profile(name="Frankfurt",
                                        address="de.example.com", port=443,
                                        id="u", uid="srv"))
    window.store.set_active(profile.uid)
    window.settings["site_routes"] = []
    window._show_page(main_window.PAGE_ROUTES)
    qapp.processEvents()
    page = window.routes_page
    items = [{"profile_uid": "srv", "domains": ["domain:youtube.com"],
              "enabled": True, "target": "server"}]
    page.siteRoutesChanged.emit(items, "Saved.")
    qapp.processEvents()

    routes, warnings = siteroutes.prepare(
        window.settings["site_routes"], window.store.get)
    assert warnings == []
    assert len(routes) == 1
    assert routes[0].profile is not None


def test_the_first_use_hint_is_shown_once(window, qapp):
    """The one-line hint of the first-use frame shows on the Routes page
    until the first pick, and is remembered in settings."""
    from xrayui.ui.main_window import PAGE_ROUTES

    assert window.settings.get("site_hint_seen") is False
    window._show_page(PAGE_ROUTES)
    qapp.processEvents()
    page = window.routes_page
    assert page.tickets.hint.text() == tr(
        "Grab a ticket and drag it onto a line.")
    # A pick dismisses it for good, and the setting says so.
    page.set_facts(window._routes_facts(), list)
    page.tickets.picked.emit("preset:youtube")
    qapp.processEvents()
    assert window.settings.get("site_hint_seen") is True
    assert page.tickets.hint.text() != tr(
        "Grab a ticket and drag it onto a line.")


# -- the map's speeds, fed by the window's own status tick --------------------

def test_the_status_tick_feeds_the_maps_speeds(window, qapp, monkeypatch):
    """One reading answers the status card and the map: the
    per-outbound counters go to `flowstats.Rates`, `line_rates()` says which
    line each of them belongs to, and the map gets the answer. No new process
    and no new timer: the reading is the tick's own."""
    from xrayui.core.profiles import Profile

    clock = [100.0]
    monkeypatch.setattr(main_window.time, "monotonic", lambda: clock[0])
    profile = window.store.save(Profile(name="Frankfurt", address="de.example.com",
                                        port=443, id="u", uid="srv"))
    window.store.set_active(profile.uid)
    _connected(window, monkeypatch, profile)
    window._refresh_routes()
    qapp.processEvents()

    # The first reading has nothing to compare with: no speed yet, and the
    # Blocked line is one of them -- never a zero.
    window._sample_routes({"up": 0, "down": 0,
                           "outbounds": {"proxy": (0, 0), "direct": (0, 0)}}, clock[0])
    rates = window.routes_page.map._rates
    assert rates["main"] is None and rates["direct"] is None
    assert rates["block"] is None

    # Two seconds and 4 MB on the tunnel's own outbound: 16 Mbit/s on "main".
    clock[0] = 102.0
    window._sample_routes({"up": 0, "down": 0,
                           "outbounds": {"proxy": (0, 4_000_000),
                                         "direct": (0, 250_000)}}, clock[0])
    rates = window.routes_page.map._rates
    assert rates["main"] == pytest.approx(16.0)
    assert rates["direct"] == pytest.approx(1.0)
    # And the page handed them to its own map, which is the whole of it.
    assert window.routes_page.map._rates == rates


def test_a_disconnect_takes_the_maps_speeds_away(window, qapp, monkeypatch):
    """Nothing carries traffic without the tunnel: the counters are forgotten
    and the map is cleared, so no stale number stays on a line that is off."""
    from xrayui.core.profiles import Profile

    clock = [0.0]
    monkeypatch.setattr(main_window.time, "monotonic", lambda: clock[0])
    profile = window.store.save(Profile(name="Frankfurt", address="de.example.com",
                                        port=443, id="u", uid="srv"))
    window.store.set_active(profile.uid)
    _connected(window, monkeypatch, profile)
    window._refresh_routes()
    qapp.processEvents()

    window._sample_routes({"up": 0, "down": 0, "outbounds": {"proxy": (0, 0)}}, clock[0])
    clock[0] = 1.0
    window._sample_routes({"up": 0, "down": 0, "outbounds": {"proxy": (500_000, 0)}}, clock[0])
    assert window.routes_page.map._rates["main"] == pytest.approx(4.0)

    window._clear_route_rates()
    assert window.routes_page.map._rates == {}
    # The counters really are forgotten: a new tunnel counts from its own zero.
    window._sample_routes({"up": 0, "down": 0, "outbounds": {"proxy": (0, 0)}}, clock[0])
    clock[0] = 2.0
    window._sample_routes({"up": 0, "down": 0, "outbounds": {"proxy": (500_000, 0)}}, clock[0])
    assert window.routes_page.map._rates["main"] == pytest.approx(4.0)


def test_a_tunnel_file_that_cannot_be_used_says_why_and_is_not_saved(qapp, tmp_path,
                                                                     monkeypatch):
    path = tmp_path / "peerless.conf"
    path.write_text("[Interface]\nPrivateKey = x\n", encoding="utf-8")
    parsed = lane_dialog.read_file(path)
    assert parsed.error
    said: list = []
    monkeypatch.setattr(lane_dialog.QMessageBox, "warning", lambda *a: said.append(a[2]))
    dlg = lane_dialog.LaneDialog()
    dlg._read_path = path
    dlg._on_read(path, parsed)
    assert dlg.notes_label.text() == parsed.error
    assert dlg.no_ranges.isHidden()
    dlg.range_edit.setText("10.1.0.0/16")
    dlg._add_range()
    dlg._accept()
    assert said == [parsed.error] and dlg.result_record is None
    dlg.deleteLater()


def test_an_empty_tunnel_dialog_says_that_no_file_is_chosen(qapp):
    # Path() is truthy, so the label read "." until a file was picked.
    dlg = lane_dialog.LaneDialog()
    assert dlg.file_label.text() == "No file chosen yet."


def test_a_main_server_file_that_cannot_be_one_says_why(window, monkeypatch):
    # The dialog let it through; the import then raised and nothing was shown.
    said: list[str] = []
    monkeypatch.setattr(main_window.QMessageBox, "warning",
                        lambda *a, **k: said.append(a[2]))
    record = store_mod.LaneRecord(profile={"conf": "[Interface]\n[Peer]\n"})
    before = len(window.store.list())
    window._tunnel_as_main(record)
    assert said and "PrivateKey" in said[0]
    assert len(window.store.list()) == before
