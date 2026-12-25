"""The "Used for" column of the Servers table, and its colour mark."""
from __future__ import annotations

import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QModelIndex, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.i18n import set_language  # noqa: E402
from xrayui.ui import routes_state  # noqa: E402
from xrayui.ui.server_table import (  # noqa: E402
    COL_ACTIVE,
    COL_NAME,
    COL_USED,
    MARK_ROLE,
    ServerUse,
)
from xrayui.ui.theme import ACCENT  # noqa: E402
from xrayui.ui.widgets import ProfilePanel  # noqa: E402

PINK = "#ff375f"
SERVERS = [Profile(name=n, protocol="vless", address=f"{n}.example.com", port=443,
                   id="u", network="tcp", security="tls", uid=n) for n in "abcd"]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    set_language("en")
    made = ProfilePanel()
    made.set_profiles(SERVERS, "a")
    yield made
    made.close()
    made.deleteLater()
    set_language("en")


def used(panel, uid, role=Qt.DisplayRole):
    model = panel.model
    return model.data(model.index(model.row_of_uid(uid), COL_USED), role)


def test_the_text_and_the_mark_of_each_use(panel):
    panel.set_uses({"a": ServerUse(port=10820, sites=3, color=PINK),
                    "b": ServerUse(port=10821, color=PINK),
                    "c": ServerUse(sites=1, color=PINK)})
    assert used(panel, "a") == "Main tunnel · Port 10820 · 3 sites"
    assert used(panel, "b") == "Port 10821"
    assert used(panel, "c") == "1 site"
    assert used(panel, "d") == "—"
    # The main tunnel's blue wins over the colour of its other uses.
    assert [used(panel, u, MARK_ROLE) for u in "abcd"] == [ACCENT, PINK, PINK, None]


def test_choosing_another_server_moves_the_main_tunnel(panel):
    changed: list[QModelIndex] = []
    panel.model.dataChanged.connect(lambda first, last, *_: changed.append(first))
    panel.set_active("b")
    assert used(panel, "a") == "—"
    assert used(panel, "b") == "Main tunnel"
    assert sorted((i.row(), i.column()) for i in changed) == [
        (0, COL_ACTIVE), (0, COL_USED), (1, COL_ACTIVE), (1, COL_USED)]


def test_the_uses_come_from_the_saved_items_in_the_maps_colours():
    proxies = [{"port": 1, "profile_uid": "off", "enabled": False},
               {"port": 10820, "profile_uid": "a", "enabled": True},
               {"port": 10821, "profile_uid": "a"},
               {"port": "x", "profile_uid": "bad"}, None]
    sites = [{"domains": ["one.example", "two.example"], "profile_uid": "a"},
             {"domains": ["three.example"], "profile_uid": "c"},
             {"domains": ["four.example"], "profile_uid": "off", "enabled": False},
             {"domains": ["five.example"], "profile_uid": None},
             {"domains": [], "profile_uid": "empty"}]
    uses = routes_state.server_uses(proxies, sites)
    assert set(uses) == {"a", "c"}
    lines = {line.key: line.color for line in (
        *routes_state.proxy_lines(routes_state.Facts(proxy_items=tuple(proxies))),
        *routes_state.site_lines(routes_state.Facts(site_items=tuple(sites))))}
    assert uses["a"] == ServerUse(port=10820, sites=2,
                                  color=routes_state.LINE_HEX[lines["proxy:10820"]])
    assert uses["c"] == ServerUse(sites=1, color=routes_state.LINE_HEX[lines["sites:c"]])


def test_a_group_counts_for_the_badge_like_one_site():
    """A server carrying groups must get its badge: a group is one thing,
    counted next to the sites of the same item."""
    sites = [{"domains": ["one.example"], "presets": ["youtube", "ai"],
              "profile_uid": "a"},
             {"presets": ["telegram"], "profile_uid": "b"},
             {"presets": ["ai"], "target": "block", "profile_uid": "c"},
             {"presets": ["ai"], "profile_uid": "d", "enabled": False}]
    uses = routes_state.server_uses([], sites)
    assert uses["a"].sites == 3  # one typed site + two groups
    assert uses["b"].sites == 1  # a group only: still a use
    assert "c" not in uses and "d" not in uses  # a block item, and an off one


def test_a_switched_off_proxy_or_site_line_is_off_on_the_map():
    item = {"port": 1, "profile_uid": "a", "domains": ["one.example"], "enabled": False}
    facts = routes_state.Facts(connected=True, proxy_items=(item,), site_items=(item,))
    assert [line.state for line in (*routes_state.proxy_lines(facts),
                                    *routes_state.site_lines(facts))] == ["off", "off"]


@pytest.mark.parametrize("rtl", [False, True])
def test_the_mark_is_painted_on_the_leading_edge(panel, qapp, rtl):
    panel.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    panel.set_uses({"b": ServerUse(port=10821, color=PINK)})
    panel.table.clearSelection()
    panel.resize(900, 400)
    panel.show()
    qapp.processEvents()
    index = panel.proxy.mapFromSource(panel.model.index(1, COL_USED))
    cell = panel.table.visualRect(index)
    image = panel.table.viewport().grab().toImage()
    scale = image.devicePixelRatio()
    y = int(cell.center().y() * scale)
    marked = [x for x in range(cell.left(), cell.right() + 1)
              if image.pixelColor(int(x * scale), y).name() == PINK]
    assert len(marked) == 3
    middle = cell.center().x()
    assert (min(marked) > middle) if rtl else (max(marked) < middle)
    assert cell.left() < min(marked) and max(marked) < cell.right()


def test_it_sits_after_the_name_and_can_be_hidden(panel):
    header = panel.table.horizontalHeader()
    assert header.visualIndex(COL_USED) == header.visualIndex(COL_NAME) + 1
    assert not panel.table.isColumnHidden(COL_USED)
    action = next(a for a in panel._build_header_menu().actions() if a.text() == "Used for")
    action.setChecked(False)
    assert panel.table.isColumnHidden(COL_USED)


def test_apps_on_a_server_are_counted_and_named(panel):
    app = {"key": "/opt/x", "name": "X", "matchers": ["/opt/x/"]}
    items = [{"profile_uid": "b", "domains": ["a.com"], "apps": [app], "enabled": True},
             {"profile_uid": "c", "domains": [], "apps": [app, app], "enabled": True},
             {"profile_uid": "", "target": "block", "domains": [], "apps": [app],
              "enabled": True}]
    panel.set_uses(routes_state.server_uses([], items))
    assert used(panel, "b") == "1 site · 1 app"
    assert used(panel, "c") == "2 apps"
    assert used(panel, "d") == "—"
