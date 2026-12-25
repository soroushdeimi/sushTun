"""The right-click menu on a server row, and the three "use at the same time"
dialogs behind it. The menu is the real one built by the real window; the
dialogs are driven for real (a click, a typed line), never asserted from a
double."""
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
    QAbstractButton,
    QApplication,
    QDialog,
    QLabel,
    QMenu,
    QPushButton,
)

from xrayui import paths  # noqa: E402
from xrayui.core import chains as chains_mod  # noqa: E402
from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.i18n import set_language, tr  # noqa: E402
from xrayui.ui import server_actions  # noqa: E402
from xrayui.ui.help import is_help  # noqa: E402
from xrayui.ui.main_window import MainWindow  # noqa: E402
from xrayui.ui.server_table import COL_USED  # noqa: E402

MAIN = Profile(name="Main", uid="main", protocol="vless", address="m.example",
               port=443, id="u", security="tls", sni="m.example")
DE = Profile(name="Germany", uid="de1", protocol="vless", address="de.example",
             port=443, id="u", security="reality", sni="www.example.com",
             pbk="Z84J2IelR9ch3k8VtlVhhs5ycBUlXA7wHBWcBrjqnAw", sid="ab")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


@pytest.fixture
def win(qapp, tmp_path, monkeypatch, flush_widgets):
    flush_widgets()
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    paths.ensure_dirs()
    window = MainWindow(elevated=True)
    window.store.save(MAIN)
    window.store.save(DE)
    window._reload_profiles()
    window.show()
    qapp.processEvents()
    yield window
    window.close()


def _connected(window):
    """Make the window believe a tunnel is up, so the reconnect prompt shows."""
    class _State:
        alias = "en0"
        server_ip = "203.0.113.7"
        tun_index = 1
        gateway = "192.0.2.1"
        profile_uid = "main"
        chain_uid = ""

        def is_connected(self):
            return True

        def dns_state(self):
            return None

        def pending(self):
            return {}

    window.conn.state = _State()


def _sub(menu: QMenu, text: str):
    for action in menu.actions():
        if action.text() == text:
            return action
    raise AssertionError(f"{text!r} is not in the menu: "
                         f"{[a.text() for a in menu.actions()]}")


# -- the menu itself ---------------------------------------------------------------
def test_the_menu_is_grouped_and_keeps_every_old_action(win):
    menu = win.profiles._build_context_menu(["de1"])
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts == [tr("Connect to this server"), tr("Set active"),
                     tr("Use at the same time"), tr("Test real delay"),
                     tr("TCP ping"), tr("Copy share link"), tr("Show QR"),
                     tr("Edit"), tr("Clone"), tr("Delete")]
    submenu = _sub(menu, tr("Use at the same time")).menu()
    assert [a.text() for a in submenu.actions()] == [
        tr("Local proxy on a port…"), tr("Send sites through this server…"),
        tr("Add to chain…")]


def test_a_multi_selection_keeps_nothing_of_a_single_row(win):
    menu = win.profiles._build_context_menu(["de1", "main"])
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts == [tr("Test real delay"), tr("TCP ping"), tr("Delete")]


def test_the_whole_menu_is_explained(win):
    for uids in (["de1"], ["de1", "main"]):
        menu = win.profiles._build_context_menu(uids)
        assert menu.toolTipsVisible()
        for action in menu.actions():
            if action.isSeparator():
                continue
            assert is_help(action.toolTip()), action.text()
            submenu = action.menu()
            if submenu is not None:
                assert submenu.toolTipsVisible()
                for sub in submenu.actions():
                    assert is_help(sub.toolTip()), sub.text()


def test_connect_to_this_server_makes_it_active_and_connects(win, monkeypatch):
    clicked: list[str] = []
    monkeypatch.setattr(win, "_connect", lambda: clicked.append("connect"))
    win._connect_server("de1")
    assert clicked == ["connect"]
    assert win.store.active_uid() == "de1"
    assert win.profiles.model.data(win.profiles.model.index(
        win.profiles.model.row_of_uid("de1"), 0)) == "●"


# -- the badge ---------------------------------------------------------------------
def test_used_for_shows_the_port_with_its_tooltip(win):
    win.settings["local_proxies"] = [{"port": 10820, "profile_uid": "de1",
                                      "enabled": True}]
    win._reload_badges()
    row = win.profiles.model.row_of_uid("de1")
    assert win.profiles.model.data(win.profiles.model.index(row, 1)) == "Germany"
    assert "Port 10820" in win.profiles.model.data(win.profiles.model.index(row, COL_USED))
    tip = win.profiles.model.data(win.profiles.model.index(row, COL_USED), Qt.ToolTipRole)
    assert "socks5://127.0.0.1:10820" in tip


def test_a_server_without_a_port_has_a_plain_name(win):
    win.settings["local_proxies"] = []
    win._reload_badges()
    row = win.profiles.model.row_of_uid("de1")
    assert win.profiles.model.data(win.profiles.model.index(row, 1)) == "Germany"


# -- the local proxy dialog ----------------------------------------------------------
def _open(win, kind, uid="de1"):
    """Click the real submenu action and hand back the dialog it opened.

    `_run_dialog` ends in `exec()`, which blocks a test, so only that call is
    replaced: the click, the dialog the real code builds, and every slot below
    it are the real ones.
    """
    made: list = []

    def show(dlg):
        made.append(dlg)
        dlg.show()
        QApplication.processEvents()
        return QDialog.Accepted

    original_exec = QDialog.exec
    QDialog.exec = show
    try:
        menu = win.profiles._build_context_menu([uid])
        action = _sub(_sub(menu, tr("Use at the same time")).menu(),
                      {"local": tr("Local proxy on a port…"),
                       "sites": tr("Send sites through this server…"),
                       "chain": tr("Add to chain…")}[kind])
        action.trigger()
    finally:
        QDialog.exec = original_exec
    QApplication.processEvents()
    assert made, f"{kind} opened no dialog"
    return made[-1]


def _click(dlg, name: str) -> None:
    button = next(b for b in dlg.findChildren(QPushButton) if b.text() == name)
    button.click()
    QApplication.processEvents()


def test_the_note_shows_the_number_and_follows_it(win):
    win.settings["local_proxies"] = []
    dlg = _open(win, "local")
    note = next(w for w in dlg.findChildren(QLabel) if "127.0.0.1" in w.text())
    assert "{port}" not in note.text()
    assert "10820" in note.text()
    dlg.port.setValue(10999)
    QApplication.processEvents()
    assert "10999" in note.text() and "10820" not in note.text()
    dlg.reject()
    dlg.deleteLater()


def test_the_dialog_offers_the_first_free_port_and_copies_both(win):
    win.settings["local_proxies"] = []
    data = win._server_dialog_data("de1")
    dlg = server_actions.LocalProxyDialog(DE, data["ports"], None, win)
    assert dlg.port.value() == 10820
    dlg.port.setValue(10830)
    dlg._copy()
    from PySide6.QtWidgets import QApplication
    assert QApplication.clipboard().text() == "socks5://127.0.0.1:10830\n" \
                                               "http://127.0.0.1:10830"
    dlg.deleteLater()


def test_a_taken_port_is_refused_and_the_dialog_stays_open(win, monkeypatch):
    win.settings["local_proxies"] = [{"port": 10830, "profile_uid": "main",
                                      "enabled": True}]
    taken = win._server_dialog_data("de1")["ports"]
    dlg = server_actions.LocalProxyDialog(DE, taken, None, win)
    dlg.port.setValue(10830)
    shown: list[str] = []
    monkeypatch.setattr(server_actions.QMessageBox, "warning",
                        lambda _p, _t, m: shown.append(m))
    dlg._accept()
    assert shown and "10830" in shown[0]
    assert dlg.outcome is None
    dlg.port.setValue(10840)
    dlg._accept()
    assert dlg.outcome == {"port": 10840, "profile_uid": "de1", "enabled": True}
    dlg.deleteLater()


def test_an_existing_port_offers_remove_and_saves_over_it(win):
    win.settings["local_proxies"] = [{"port": 10820, "profile_uid": "de1",
                                      "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.LocalProxyDialog(DE, data["ports"], data["existing"], win)
    assert dlg.port.value() == 10820  # it may keep the port it already has
    # Not hidden: the dialog itself is not on screen in a test, so isVisible()
    # would be False for every control here.
    assert not dlg.remove_btn.isHidden()
    # The real button, through the real slot: "Remove" must reach the settings.
    _click(dlg, tr("Remove"))
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.settings["local_proxies"] == []


def test_saving_a_port_reloads_the_badge_and_asks_to_reconnect(win):
    _connected(win)
    win.settings["local_proxies"] = []
    dlg = server_actions.LocalProxyDialog(DE, win._server_dialog_data("de1")["ports"],
                                          None, win)
    dlg.port.setValue(10825)
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    row = win.profiles.model.row_of_uid("de1")
    assert "Port 10825" in win.profiles.model.data(win.profiles.model.index(row, COL_USED))
    assert "reconnect to apply" in win.status_card._notice_full


# -- the site routes dialog ----------------------------------------------------------
def test_a_pasted_list_keeps_its_hosts_and_deduplicates(win):
    dlg = server_actions.SiteRoutesDialog(DE, {}, [], win)
    dlg.sites.setPlainText("https://news.example.com/a\nother.example\n"
                           " news.example.com\n# a note\n")
    # One site, spelled three ways: it is one site.
    assert dlg._domains() == ["domain:news.example.com", "domain:other.example"]
    dlg.deleteLater()


def test_an_empty_list_is_refused(win, monkeypatch):
    dlg = server_actions.SiteRoutesDialog(DE, {}, [], win)
    shown: list[str] = []
    monkeypatch.setattr(server_actions.QMessageBox, "warning",
                        lambda _p, _t, m: shown.append(m))
    dlg._accept()
    assert shown and dlg.outcome is None
    dlg.deleteLater()


def test_an_empty_list_on_a_server_that_has_sites_saves_the_removal(win):
    """A site the user deleted must leave the saved item, and a server
    whose list is now empty loses its item instead of being refused."""
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "domains": ["domain:a.example", "domain:b.example"],
         "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    assert dlg.sites.toPlainText() == "domain:a.example\ndomain:b.example"
    dlg.sites.setPlainText("a.example")
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.settings["site_routes"] == [
        {"profile_uid": "de1", "domains": ["domain:a.example"], "enabled": True}]

    # Now empty it out entirely: that removes the item, no warning.
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    assert _button_text(dlg) == tr("Save")
    dlg.sites.clear()
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.settings["site_routes"] == []


def _button_text(dlg) -> str:
    return next(b.text() for b in dlg.findChildren(QPushButton)
                if b.text() in (tr("Add"), tr("Save")))


def test_a_site_another_server_has_is_named_and_offered(win):
    win.settings["site_routes"] = [{"profile_uid": "main",
                                    "domains": ["domain:a.example"], "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    dlg.sites.setPlainText("a.example")
    assert "a.example" in dlg.owner.text() and "Main" in dlg.owner.text()
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    # Saving moves it: one server only.
    assert win.settings["site_routes"] == [
        {"profile_uid": "de1", "domains": ["domain:a.example"], "enabled": True}]


def test_a_site_of_a_deleted_server_is_free_to_take(win):
    """A route whose server was deleted has no profile, so it is not
    "owned" by anybody -- the dialog must open, name nobody, and let the site
    be taken. Building `owners` with None crashed it."""
    win.settings["site_routes"] = [{"profile_uid": "gone",
                                    "domains": ["domain:a.example"], "enabled": True}]
    data = win._server_dialog_data("de1")
    assert data["owners"] == {}          # nobody owns a deleted server's site
    # Opened from the menu, with the deleted item in the settings.
    dlg = _open(win, "sites")
    assert isinstance(dlg, server_actions.SiteRoutesDialog)
    dlg.sites.setPlainText("a.example")
    QApplication.processEvents()
    assert dlg.owner.text() == ""        # and no crash reading owner.name
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.settings["site_routes"] == [
        {"profile_uid": "de1", "domains": ["domain:a.example"], "enabled": True}]


def test_saving_keeps_the_sites_of_the_other_servers(win):
    win.settings["site_routes"] = [
        {"profile_uid": "main", "domains": ["domain:a.example"], "enabled": True},
        {"profile_uid": "de1", "domains": ["domain:b.example"], "enabled": True}]
    dlg = server_actions.SiteRoutesDialog(DE, {}, [], win)
    dlg.sites.setPlainText("b.example\n c.example")
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.settings["site_routes"] == [
        {"profile_uid": "main", "domains": ["domain:a.example"], "enabled": True},
        {"profile_uid": "de1", "domains": ["domain:b.example", "domain:c.example"],
         "enabled": True}]


def test_saving_keeps_an_items_groups_and_its_target(win):
    """The dialog writes the server's own item and nothing else: its domains
    become exactly the list, its groups stay, and a direct/block item --
    which is not a deleted server -- keeps its target and its sites."""
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "domains": ["domain:a.example"],
         "presets": ["youtube"], "enabled": True},
        {"domains": ["domain:b.example"], "target": "direct", "enabled": True},
        {"profile_uid": "de1", "presets": ["ai"], "target": "block",
         "enabled": True}]
    dlg = server_actions.SiteRoutesDialog(DE, {}, [], win)
    dlg.sites.setPlainText("z.example")
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    saved = win.settings["site_routes"]
    # One item for de1, exactly the dialog's domains, its group kept.
    assert {"profile_uid": "de1", "domains": ["domain:z.example"],
            "enabled": True, "presets": ["youtube"]} in saved
    assert len([i for i in saved if i.get("profile_uid") == "de1"
                and i.get("target", "server") == "server"]) == 1
    # The direct item kept its target and its site, untouched.
    assert {"domains": ["domain:b.example"], "target": "direct",
            "enabled": True} in saved
    # The block item kept its group. It has no hand-typed sites of its own,
    # so it saves with an empty list rather than losing the key.
    assert {"profile_uid": "de1", "presets": ["ai"], "target": "block",
            "domains": [], "enabled": True} in saved


def test_removing_one_site_of_a_server_with_groups_keeps_one_item(win):
    """A server with two sites and a group. Removing one site from
    its dialog leaves ONE item for that server with exactly the other site
    and the group -- not the old item plus a new one, which would give the
    map two lines with the same key."""
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "domains": ["domain:a.example",
                                           "domain:b.example"],
         "presets": ["ai"], "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    assert dlg.sites.toPlainText() == "domain:a.example\ndomain:b.example"
    dlg.sites.setPlainText("a.example")
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    saved = win.settings["site_routes"]
    assert saved == [
        {"profile_uid": "de1", "domains": ["domain:a.example"],
         "enabled": True, "presets": ["ai"]}]


def test_an_empty_list_on_a_server_with_groups_keeps_the_item(win):
    """The same server, emptied. The item stays with its groups;
    it would go only when it had none."""
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "domains": ["domain:a.example"],
         "presets": ["ai"], "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    dlg.sites.clear()
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.settings["site_routes"] == [
        {"profile_uid": "de1", "domains": [], "enabled": True,
         "presets": ["ai"]}]


def test_an_empty_list_on_a_server_with_no_groups_removes_the_item(win):
    """No groups, so the emptied item goes."""
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "domains": ["domain:a.example"],
         "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    dlg.sites.clear()
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.settings["site_routes"] == []


def test_a_server_with_only_groups_is_not_a_deleted_server(win):
    """A dialog opened for a server whose item holds groups only: an empty
    list there keeps the item with its groups, it does not read as a deleted
    server. (No _accept(): its message box would wait for a click that never
    comes in a test.)"""
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "presets": ["youtube"], "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    win._server_dialog_done((dlg, {"profile_uid": "de1", "domains": [],
                                   "enabled": True}))
    assert win.settings["site_routes"] == [
        {"profile_uid": "de1", "domains": [], "enabled": True,
         "presets": ["youtube"]}]


def test_the_dialog_data_names_no_groups_hosts_as_typed_sites(win):
    """The "owners" map is for the dialog's clash check -- hand-
    typed sites only. A group's hosts are not typed sites, and a direct or
    block route has no profile to name, so neither may break it."""
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "domains": ["domain:a.example"],
         "presets": ["telegram"], "enabled": True},
        {"domains": ["domain:b.example"], "target": "direct", "enabled": True},
        {"profile_uid": "gone", "presets": ["ai"], "target": "block",
         "enabled": True}]
    data = win._server_dialog_data("de1")
    assert data["owners"] == {"domain:a.example": DE}


# -- the chain dialog ------------------------------------------------------------------
def test_a_new_chain_gets_the_server_as_its_only_hop(win):
    dlg = server_actions.ChainDialog(DE, [], [MAIN, DE], win)
    assert dlg.chain.currentData() == ""
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    saved = win.chain_store.list()
    assert [c.hops for c in saved] == [["de1"]]
    assert saved[0].name == "Germany"


def test_an_existing_chain_gets_it_as_the_last_hop(win):
    existing = chains_mod.Chain(name="Route", hops=["main"])
    win.chain_store.save(existing)
    dlg = server_actions.ChainDialog(DE, [existing], [MAIN, DE], win)
    # "New chain with this server" is the first entry: adding to a chain is a
    # deliberate choice, not the default.
    assert dlg.chain.currentData() == ""
    dlg.chain.setCurrentIndex(dlg.chain.findData(existing.uid))
    assert dlg.chain.currentData() == existing.uid
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    saved = win.chain_store.get(existing.uid)
    assert saved.hops == ["main", "de1"]


def test_the_chain_dialog_validates_the_chain_with_the_new_hop(win):
    """The chain is validated *with* this server as the last hop, so a
    chain that would break is refused before Save, not after."""
    # main -> de1 over ws is fine; the same chain with de1 twice is not.
    good = chains_mod.Chain(name="Good", hops=["main"])
    win.chain_store.save(good)
    dlg = server_actions.ChainDialog(DE, [good], [MAIN, DE], win)
    dlg.chain.setCurrentIndex(dlg.chain.findData(good.uid))
    assert dlg.problems.text() == ""
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert win.chain_store.get(good.uid).hops == ["main", "de1"]

    # A server that is already the chain's last hop would appear twice.
    twice = chains_mod.Chain(name="Twice", hops=["main", "de1"])
    win.chain_store.save(twice)
    dlg2 = server_actions.ChainDialog(DE, [twice], [MAIN, DE], win)
    dlg2.chain.setCurrentIndex(dlg2.chain.findData(twice.uid))
    assert "twice" in dlg2.problems.text()
    assert _add_button(dlg2).isEnabled() is False


def _add_button(dlg) -> QAbstractButton:
    # The dialog's own Add button: it holds the box _buttons() built.
    return dlg.add_btn


def test_the_chain_dialog_shows_what_stops_the_chain(win):
    # A new chain has one hop: too short, and the dialog says so before Save.
    dlg = server_actions.ChainDialog(DE, [], [MAIN, DE], win)
    assert "between 2 and 8 hops" in dlg.problems.text()
    # A one-hop chain with this server added is two hops: nothing stops it.
    one_hop = chains_mod.Chain(name="One", hops=["main"])
    win.chain_store.save(one_hop)
    dlg2 = server_actions.ChainDialog(DE, [one_hop], [MAIN, DE], win)
    dlg2.chain.setCurrentIndex(dlg2.chain.findData(one_hop.uid))
    assert dlg2.problems.text() == ""
    assert _add_button(dlg2).isEnabled()
    # Two hops of the same server: chains.validate says that too.
    broken = chains_mod.Chain(name="Broken", hops=["de1", "de1"])
    win.chain_store.save(broken)
    dlg3 = server_actions.ChainDialog(DE, [broken], [MAIN, DE], win)
    dlg3.chain.setCurrentIndex(dlg3.chain.findData(broken.uid))
    assert "twice" in dlg3.problems.text()
    assert not _add_button(dlg3).isEnabled()
    dlg.deleteLater()
    dlg2.deleteLater()
    dlg3.deleteLater()


def test_the_sites_dialog_keeps_the_apps_of_every_item(win):
    tg = {"key": "/A/T.app", "name": "Telegram", "matchers": ["/A/T.app/"]}
    mail = {"key": "/A/M.app", "name": "Mail", "matchers": ["/A/M.app/"]}
    win.settings["site_routes"] = [
        {"profile_uid": "de1", "domains": [], "apps": [tg], "enabled": True},
        {"target": "direct", "domains": [], "apps": [mail], "enabled": True}]
    data = win._server_dialog_data("de1")
    dlg = server_actions.SiteRoutesDialog(DE, data["owners"], data["routes"], win)
    dlg.sites.setPlainText("a.example")
    dlg._accept()
    win._server_dialog_done((dlg, dlg.outcome))
    assert [item.get("apps") for item in win.settings["site_routes"]] == [[mail], [tg]]
