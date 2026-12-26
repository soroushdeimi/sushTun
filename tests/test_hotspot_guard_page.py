"""Settings → Hotspot → Protection: the switch, the lists, and Joined devices.

Built on Linux (the platform the section is for) with the device read faked, so
the page can be checked without a hotspot. Done's validation is stubbed: this
file is about the page, not about the config check behind it.
"""
from __future__ import annotations

import copy
import os
import time

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QWidget,
)

from xrayui.core import hotspot_guard as guard  # noqa: E402
from xrayui.core import settings as app_settings  # noqa: E402
from xrayui.ui import settings_window as sw  # noqa: E402
from xrayui.ui.settings_window import SettingsWindow  # noqa: E402

DEVICES = [{"name": "Pixel", "ip": "10.42.0.7", "mac": "aa:bb:cc:dd:ee:ff"},
           {"name": "", "ip": "10.42.0.9", "mac": "11:22:33:44:55:66"}]

# The interface the Linux hotspot runs on; the rules name it, so a change made
# here is only for a hotspot that is really up.
AP = "sushap0"


class _Conn:
    """The connection a saved change can ask, recording every call it makes:
    whether a hotspot of ours is up, applying the protection to it, and
    restarting it. What each call was handed is kept -- the protection for a
    change that is applied, the whole gateway settings for a restart, since
    that is what the nft load and the hotspot profile are built from."""

    def __init__(self, calls: list[str], ap: str = AP) -> None:
        self.calls = calls
        self._ap_iface = ap
        self.applied: list[dict] = []
        self.restarted: list[dict] = []

    def hotspot_running(self) -> bool:
        return bool(self._ap_iface)

    def apply_protection(self, guard_cfg: dict) -> None:
        self.calls.append("protect")
        self.applied.append(copy.deepcopy(guard_cfg))

    def restart_hotspot(self, gateway_cfg: dict) -> None:
        self.calls.append("restart")
        self.restarted.append(copy.deepcopy(gateway_cfg))


def _refusing(ap: str = AP):
    """The same connection with its live change refused, the way nft refuses
    one: the call is recorded, and then the reason is raised."""
    class Refused(_Conn):
        def apply_protection(self, guard_cfg):
            super().apply_protection(guard_cfg)
            raise guard.GuardError("nft refused it")

        def restart_hotspot(self, gateway_cfg):
            super().restart_hotspot(gateway_cfg)
            raise guard.GuardError("nft refused it")

    return Refused([], ap)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def linux(monkeypatch):
    monkeypatch.setattr(sw.sys, "platform", "linux")
    # Done validates with the bundled Xray, which a plain checkout has not.
    monkeypatch.setattr(sw.xraycheck, "check_config", lambda *a, **k: None)


@pytest.fixture
def defaults():
    return copy.deepcopy(app_settings.DEFAULTS)


@pytest.fixture
def page(qapp, defaults, monkeypatch):
    """A window on the Hotspot topic, with the device read answered and Done's
    validation stubbed."""
    monkeypatch.setattr(sw.xraycheck, "check_config", lambda *a, **k: None)
    monkeypatch.setattr(guard, "devices", lambda iface: copy.deepcopy(DEVICES))
    win = SettingsWindow(defaults, topic="hotspot")
    return win, win._pages["hotspot"]


def _page_of(qapp, settings, monkeypatch) -> tuple:
    monkeypatch.setattr(sw.xraycheck, "check_config", lambda *a, **k: None)
    monkeypatch.setattr(guard, "devices", lambda iface: copy.deepcopy(DEVICES))
    win = SettingsWindow(settings, topic="hotspot")
    return win, win._pages["hotspot"]


def _pump(condition, timeout=5.0) -> None:
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)


def _refresh(page) -> None:
    page.btn_refresh.click()
    _pump(lambda: page._device_worker is None)


def _buttons(page):
    """The Block/Unblock buttons of the device list, in the order shown.

    The rows are deleted with deleteLater(), so a button of a row just removed
    is still a child until the event loop runs: process the deletes first. A
    window that was never shown reports every widget hidden, so the visibility
    of the row's own parent is what tells a live row from a deleted one.
    """
    QApplication.processEvents()
    return [b for b in page.findChildren(QPushButton)
            if b.text() in ("Block", "Unblock")
            and b.parentWidget() is not None and not b.parentWidget().isHidden()]


def _muted(page):
    return [w.text() for w in page.findChildren(QLabel) if w.objectName() == "Muted"]


# -- the section is where it belongs -----------------------------------------
def test_protection_is_off_and_empty_by_default(page):
    _win, page = page
    assert page.protection.isChecked() is False
    assert page.collect()["guard"] == app_settings.DEFAULTS["gateway"]["guard"]
    assert page.problem() is None


def test_the_lists_come_back_as_lines(qapp, defaults, monkeypatch):
    defaults["gateway"]["guard"] = {"enabled": True, "block_lan": False,
                                    "ranges": ["192.0.2.0/24"], "ports": ["25"],
                                    "domains": ["example.com"],
                                    "devices": [{"mac": "aa:bb:cc:dd:ee:ff", "name": "P"}]}
    _win, page = _page_of(qapp, defaults, monkeypatch)
    assert page._lists["ranges"].toPlainText() == "192.0.2.0/24"
    assert page._lists["ports"].toPlainText() == "25"
    assert page._lists["domains"].toPlainText() == "example.com"
    assert page.block_lan.isChecked() is False
    assert page.collect()["guard"]["ranges"] == ["192.0.2.0/24"]


def test_every_control_of_the_section_is_explained(qapp, defaults, monkeypatch):
    """No control of the section slips in without its hover help."""
    from xrayui.ui.help import is_help

    _win, page = _page_of(qapp, defaults, monkeypatch)
    controls = [w for w in page.findChildren(QWidget)
                if isinstance(w, (QPushButton, QPlainTextEdit, QCheckBox))
                or type(w).__name__ == "Switch"]
    assert controls, "the section built nothing"
    assert [w.text() or w.accessibleName() for w in controls if not is_help(w.toolTip())] == []


# -- the switch ---------------------------------------------------------------
def test_the_switch_turns_the_lists_off_and_on_again(page):
    _win, page = page
    page.protection.setChecked(True)
    page._lists["ranges"].setPlainText("192.0.2.0/24")
    assert page.collect()["guard"] == {
        "enabled": True, "block_lan": True, "ranges": ["192.0.2.0/24"],
        "ports": [], "domains": [], "devices": []}
    page.protection.setChecked(False)
    assert page.block_lan.isEnabled() is False       # off: nothing to configure
    assert page.collect()["guard"]["ranges"] == []


# -- On with nothing in it -------------------------------------------
def test_on_with_nothing_listed_says_so(qapp, defaults, monkeypatch):
    """Allowed, and the page says it is not blocking anything yet."""
    _win, page = _page_of(qapp, defaults, monkeypatch)
    page.protection.setChecked(True)
    page.block_lan.setChecked(False)
    assert page.collect()["guard"]["enabled"] is True
    assert page.problem() is None
    assert not page.empty_note.isHidden()
    assert "Nothing is blocked yet" in page.empty_note.text()


def test_the_note_goes_away_once_something_is_listed(page):
    _win, page = page
    page.protection.setChecked(True)
    page.block_lan.setChecked(False)
    page._lists["ports"].setPlainText("25")
    assert page.empty_note.isHidden()


def test_the_note_stays_hidden_while_the_switch_is_off(page):
    _win, page = page
    assert page.empty_note.isHidden()


# -- The sites restart the hotspot -----------------------------------
def test_a_site_change_says_the_hotspot_will_restart(qapp, defaults, monkeypatch):
    _win, page = _page_of(qapp, defaults, monkeypatch)
    page.protection.setChecked(True)
    assert page.restart_note.isHidden()
    page._lists["domains"].setPlainText("example.com")
    assert not page.restart_note.isHidden()
    assert "restart" in page.restart_note.text()


def test_a_change_that_is_not_about_sites_does_not_ask_for_a_restart(qapp, defaults,
                                                                     monkeypatch):
    _win, page = _page_of(qapp, defaults, monkeypatch)
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    assert page.restart_note.isHidden()


def test_a_saved_site_list_is_already_applied(qapp, defaults, monkeypatch):
    """The file is read when the hotspot starts, so a saved list is not pending."""
    defaults["gateway"]["guard"] = {"enabled": True, "block_lan": True, "ranges": [],
                                    "ports": [], "domains": ["example.com"], "devices": []}
    _win, page = _page_of(qapp, defaults, monkeypatch)
    assert page.restart_note.isHidden()


def test_sites_need_a_restart_and_the_page_says_so(qapp, defaults, monkeypatch):
    """The site list is the one change that restarts the hotspot, so
    the page asks before saving it."""
    _win, page = _page_of(qapp, defaults, monkeypatch)
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    assert page.needs_restart() is True
    page._lists["domains"].setPlainText("")
    assert page.needs_restart() is False


def test_a_device_change_needs_no_restart(qapp, defaults, monkeypatch):
    _win, page = _page_of(qapp, defaults, monkeypatch)
    page.protection.setChecked(True)
    _refresh(page)
    _buttons(page)[0].click()
    assert page.needs_restart() is False


# -- the window asks before restarting the hotspot ---------------------------
def test_done_asks_before_it_restarts_the_hotspot(qapp, defaults, monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(sw.QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k:
                                     asked.append(text) or QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=_Conn([], AP))
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert any("restart" in text for text in asked)


def test_done_does_not_ask_when_nothing_needs_a_restart(qapp, defaults, monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(sw.QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k:
                                     asked.append(text) or QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot")
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    win._on_done()
    _pump(lambda: not win._busy)
    assert asked == []


def test_saying_no_keeps_the_edit(qapp, defaults, monkeypatch):
    """The answer is asked before the values are collected, so "No" leaves the
    dialog open with what was typed still in it."""
    monkeypatch.setattr(sw.QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.No))
    win = SettingsWindow(defaults, topic="hotspot")
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert not win._busy                      # nothing was collected
    assert page._lists["domains"].toPlainText() == "example.com"
    assert page.collect()["guard"]["domains"] == ["example.com"]


def test_a_list_is_never_saved_while_the_switch_is_off(page):
    _win, page = page
    page._lists["ports"].setPlainText("25")
    assert page.collect()["guard"]["ports"] == []
    page.protection.setChecked(True)
    assert page.collect()["guard"]["ports"] == ["25"]


# -- a bad line, marked with its reason ---------------------------------------
def test_a_bad_range_is_marked_under_the_list(page):
    _win, page = page
    page.protection.setChecked(True)
    page._lists["ranges"].setPlainText("192.0.2.0/24\nnot a range")
    hint = page._marks["ranges"]
    assert hint.text()
    assert "not a range" in hint.text()
    assert "address range" in hint.text()
    # The other lists are untouched.
    assert not page._marks["ports"].text()
    assert not page._marks["domains"].text()


def test_a_range_covering_the_hotspot_own_network_is_marked(qapp, defaults, monkeypatch):
    """The page knows the hotspot's subnet only once it has started, and then
    a range that swallows it is refused with the reason."""
    defaults["gateway"]["ap_subnet"] = "10.42.0.0/24"
    _win, page = _page_of(qapp, defaults, monkeypatch)
    page.protection.setChecked(True)
    page._lists["ranges"].setPlainText("10.42.0.0/24")
    assert "the hotspot's own network" in page._marks["ranges"].text()


def test_fixing_the_line_clears_the_mark(page):
    _win, page = page
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("70000")
    assert page._marks["ports"].text()
    page._lists["ports"].setPlainText("25")
    assert not page._marks["ports"].text()


def test_the_mark_names_the_line_it_is_under(page):
    _win, page = page
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25\n70000\n6881-6889")
    assert "70000" in page._marks["ports"].text()


def test_a_bad_line_blocks_done_and_says_why(page):
    win, page = page
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com\n1.2.3.4")
    win._on_done()
    QApplication.processEvents()
    assert not win._busy
    assert "1.2.3.4" in win._status_label.text()
    assert "Hotspot protection" in win._status_label.text()


def test_a_good_setting_passes_done(page):
    win, page = page
    page.protection.setChecked(True)
    page._lists["ranges"].setPlainText("192.0.2.0/24")
    win._on_done()
    _pump(lambda: not win._busy)
    assert "192.0.2.0/24" not in win._status_label.text()


# -- Joined devices -----------------------------------------------------------
def test_refresh_lists_the_joined_devices(page):
    _win, page = page
    _refresh(page)
    assert any("Pixel" in text for text in _muted(page))
    assert [b.text() for b in _buttons(page)] == ["Block", "Block"]


def test_block_adds_the_device_and_unblock_removes_it_again(page):
    _win, page = page
    page.protection.setChecked(True)
    _refresh(page)
    _buttons(page)[0].click()
    assert page.collect()["guard"]["devices"] == [
        {"mac": "aa:bb:cc:dd:ee:ff", "name": ""}]
    assert [b.text() for b in _buttons(page)] == ["Unblock", "Block"]
    _buttons(page)[0].click()
    assert page.collect()["guard"]["devices"] == []


def test_a_blocked_device_keeps_its_own_name(qapp, defaults, monkeypatch):
    """A name the user gave a device is not overwritten by a Refresh."""
    defaults["gateway"]["guard"] = {"enabled": True, "block_lan": True, "ranges": [],
                                    "ports": [], "domains": [],
                                    "devices": [{"mac": "aa:bb:cc:dd:ee:ff",
                                                 "name": "Guest phone"}]}
    _win, page = _page_of(qapp, defaults, monkeypatch)
    _refresh(page)
    assert any("Guest phone" in text for text in _muted(page))
    assert page.collect()["guard"]["devices"] == [
        {"mac": "aa:bb:cc:dd:ee:ff", "name": "Guest phone"}]


def test_a_device_that_is_not_a_mac_is_refused(qapp, defaults, monkeypatch):
    defaults["gateway"]["guard"] = {"enabled": True, "block_lan": True, "ranges": [],
                                    "ports": [], "domains": [],
                                    "devices": [{"mac": "nope", "name": "P"}]}
    _win, page = _page_of(qapp, defaults, monkeypatch)
    assert "MAC address" in page.problem()


# -- A random MAC is a convenience, not a wall ------------------------
def test_the_device_help_says_a_phone_can_change_its_address(qapp, defaults, monkeypatch):
    from xrayui.ui.help import is_help

    _win, page = _page_of(qapp, defaults, monkeypatch)
    _refresh(page)
    tips = " ".join(b.toolTip() for b in _buttons(page))
    assert is_help(tips)
    assert "random" in tips or "changes" in tips


# -- Windows ------------------------------------------------------------------
def test_windows_shows_one_sentence_and_no_switch(qapp, defaults, monkeypatch):
    monkeypatch.setattr(sw.sys, "platform", "win32")
    defaults["gateway"]["guard"] = {"enabled": True, "block_lan": True,
                                    "ranges": ["192.0.2.0/24"], "ports": [],
                                    "domains": [], "devices": []}
    win = SettingsWindow(defaults, topic="hotspot")
    page = win._pages["hotspot"]
    assert not hasattr(page, "protection")
    assert page._lists == {}          # built empty: nothing to show
    assert any("Linux only" in text for text in _muted(page))
    # The saved setting is still carried through, untouched.
    assert win.values()["gateway"]["guard"] == defaults["gateway"]["guard"]


def test_a_platform_with_no_hotspot_needs_nothing(qapp, defaults, monkeypatch):
    monkeypatch.setattr(sw.sys, "platform", "darwin")
    win = SettingsWindow(defaults, topic="hotspot")
    assert win._pages["hotspot"].problem() is None
    assert "guard" not in win.values()["gateway"] or \
        win.values()["gateway"]["guard"] == defaults["gateway"]["guard"]


# -- A saved change reaches a running hotspot --------------------
def test_done_applies_the_protection_to_a_running_hotspot(qapp, defaults, monkeypatch):
    """Saving must not leave the running hotspot on the old rules."""
    conn = _Conn([])
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == ["protect"]
    assert conn.applied and conn.applied[-1]["ports"] == ["25"]


def test_a_device_change_is_applied_too(qapp, defaults, monkeypatch):
    monkeypatch.setattr(guard, "devices", lambda iface: copy.deepcopy(DEVICES))
    conn = _Conn([])
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    _refresh(page)
    _buttons(page)[0].click()
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == ["protect"]
    assert conn.applied and conn.applied[-1]["devices"] == [
        {"mac": "aa:bb:cc:dd:ee:ff", "name": ""}]


def test_a_saved_change_leaves_the_hotspot_alone_otherwise(qapp, defaults, monkeypatch):
    """Only the protection is reloaded: the hotspot keeps running on its own
    name and password, which is what the page's own note promises."""
    conn = _Conn([])
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == ["protect"] and "restart" not in conn.calls


def test_nothing_is_applied_without_a_running_hotspot(qapp, defaults, monkeypatch):
    """With no hotspot of ours up there is nothing to protect: the rules wait
    for the next start instead of being loaded against no interface."""
    conn = _Conn([], "")
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == []


# -- The restart question is asked, and "No" saves nothing -------
def test_saying_no_leaves_the_window_open_with_the_edit(qapp, defaults, monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k:
                                     asked.append(text) or QMessageBox.No))
    win = SettingsWindow(defaults, topic="hotspot", connection=_Conn([], AP))
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert any("restart" in text for text in asked)
    assert page._lists["domains"].toPlainText() == "example.com"
    assert win.values()["gateway"]["guard"]["domains"] == ["example.com"]


def test_saying_yes_saves_the_new_sites(qapp, defaults, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot")
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert win.values()["gateway"]["guard"]["domains"] == ["example.com"]


def test_saying_yes_restarts_the_running_hotspot_itself(qapp, defaults, monkeypatch):
    """dnsmasq reads the site file when the hotspot starts, so "Yes" has to
    take it down and bring it back up -- on the next connect would be too late
    for the devices already joined."""
    conn = _Conn([])
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == ["restart"]
    assert conn.restarted and conn.restarted[-1]["guard"]["domains"] == ["example.com"]


def test_saying_no_restarts_nothing(qapp, defaults, monkeypatch):
    conn = _Conn([])
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.No))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == [] and not win._busy   # the window stayed open


def test_a_restart_is_asked_only_for_a_running_hotspot(qapp, defaults, monkeypatch):
    """Nothing is running yet: the next start reads the file, so there is
    nothing to restart and no question to ask."""
    conn = _Conn([], "")
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k:
                                     asked.append(text) or QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert asked == [] and conn.calls == []
    assert win.values()["gateway"]["guard"]["domains"] == ["example.com"]


# -- The temp file dnsmasq skips --------------------------------
def test_no_half_written_file_is_left_for_dnsmasq(monkeypatch, tmp_path):
    """dnsmasq reads every file in the directory: "Any files whose names end in
    ~ or start with . or start and end with # are always skipped." A half
    written file must carry one of those marks, or a crash leaves it loaded."""
    written = guard.write_sites({"enabled": True, "domains": ["example.com"]}, tmp_path)
    assert written is not None
    assert written.name == "sushtun-guard.conf"
    assert [p.name for p in tmp_path.iterdir()] == ["sushtun-guard.conf"]


def test_a_failed_write_leaves_no_file_behind(monkeypatch, tmp_path):
    """A rename that fails must not leave the half-written file for dnsmasq."""
    def boom(*_a, **_k):
        raise OSError("read-only")

    monkeypatch.setattr(guard.os, "replace", boom)
    with pytest.raises(OSError):
        guard.write_sites({"enabled": True, "domains": ["example.com"]}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == []


# -- The failure is shown, not only logged ----------------------
def test_a_failed_change_is_shown_on_the_page(qapp, defaults, monkeypatch):
    """A change the hotspot refused must not be only a line in the log: the
    user is looking at this page when they press Done, and the old rules are
    still on."""
    conn = _refusing(AP)
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    win._on_done()
    _pump(lambda: not win._busy)
    assert "nft refused it" in page._failure.text()
    assert "could not be changed" in page._failure.text()
    assert "old rules are still on" in page._failure.text()
    assert not page._failure.isHidden()


def test_a_failed_change_keeps_the_window_open(qapp, defaults, monkeypatch):
    """The edit stays: the user can fix it and press Done again, and the lists
    they typed are not lost."""
    conn = _refusing(AP)
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    win._on_done()
    _pump(lambda: not win._busy)
    assert win.result() == 0                 # the window is still open
    assert page._lists["ports"].toPlainText() == "25"
    assert win.values()["gateway"]["guard"]["ports"] == ["25"]


def test_a_change_that_works_says_nothing_is_wrong(qapp, defaults, monkeypatch):
    conn = _Conn([], AP)
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    win._on_done()
    _pump(lambda: not win._busy)
    assert page._failure.isHidden()
    assert win.result() == 1


def test_a_failed_restart_is_shown_too(qapp, defaults, monkeypatch):
    """The same sentence for the site restart: it failed, so the old sites are
    still what dnsmasq answers."""
    conn = _refusing(AP)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert "nft refused it" in page._failure.text()
    assert win.result() == 0


def test_a_restart_that_is_refused_keeps_the_sites_typed(qapp, defaults, monkeypatch):
    """The restart is the change that failed, so the site list stays on the
    page instead of being saved as applied."""
    conn = _refusing(AP)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert "example.com" in page._lists["domains"].toPlainText()
    assert conn.calls == ["restart"]


# -- A restart keeps the hotspot as it was configured ------------
def test_a_restart_keeps_every_setting_that_is_not_a_site(qapp, defaults, monkeypatch):
    """Security, band, hidden and isolation are not protection settings, so a
    restart reading only the guard turns them off: WPA3 becomes WPA2, a hidden
    network becomes visible and the clients can reach one another."""
    seen: list[dict] = []

    class _Recording(_Conn):
        def restart_hotspot(self, gateway_cfg: dict) -> None:
            super().restart_hotspot(gateway_cfg)
            seen.append(copy.deepcopy(gateway_cfg))

    conn = _Recording([])
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.security.setCurrentIndex(1)            # wpa3
    page.band.setCurrentIndex(2)                # a
    page.hidden.setChecked(True)
    page.isolation.setChecked(True)
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == ["restart"]
    assert seen and seen[-1]["guard"]["domains"] == ["example.com"]
    assert seen[-1]["security"] == "wpa3"
    assert seen[-1]["band"] == "a"
    assert seen[-1]["hidden"] is True and seen[-1]["isolation"] is True


def test_a_name_changed_in_the_same_dialog_restarts_on_it(qapp, defaults, monkeypatch):
    """The restart brings the hotspot back up on what the dialog now holds, so
    a rename and a new site list take effect together."""
    seen: list[dict] = []

    class _Recording(_Conn):
        def restart_hotspot(self, gateway_cfg: dict) -> None:
            super().restart_hotspot(gateway_cfg)
            seen.append(copy.deepcopy(gateway_cfg))

    conn = _Recording([])
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.ssid.setText("Hotel Mesh")
    page.password.setText("newpassword9")
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert seen and seen[-1]["ssid"] == "Hotel Mesh"
    assert seen[-1]["password"] == "newpassword9"


def test_a_restart_hands_over_the_whole_gateway_settings(qapp, defaults, monkeypatch):
    """The page hands over what it collected, guard included: the connection
    cannot read the settings from disk, which the window saves only on closing."""
    conn = _Conn([])
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["ports"].setPlainText("25")
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert conn.calls == ["restart"]
    assert conn.restarted and conn.restarted[-1]["guard"]["enabled"] is True
    assert conn.restarted[-1]["guard"]["ports"] == ["25"]


def test_a_failed_restart_says_the_hotspot_could_not_start_again(qapp, defaults, monkeypatch):
    """The stop worked and the start failed, so the message about
    the old rules being on is the wrong one -- nothing is up any more."""
    class _FailedStart(_Conn):
        def restart_hotspot(self, gateway_cfg: dict) -> None:
            self.calls.append("restart")
            raise RuntimeError("NetworkManager refused the hotspot profile")

    conn = _FailedStart([])
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda parent, title, text, *a, **k: QMessageBox.Yes))
    win = SettingsWindow(defaults, topic="hotspot", connection=conn)
    page = win._pages["hotspot"]
    page.protection.setChecked(True)
    page._lists["domains"].setPlainText("example.com")
    win._on_done()
    _pump(lambda: not win._busy)
    assert "could not start again" in page._failure.text()
    assert "NetworkManager refused the hotspot profile" in page._failure.text()
    assert win.result() == 0


def test_macos_says_nothing_about_windows(qapp, defaults, monkeypatch):
    monkeypatch.setattr(sw.sys, "platform", "darwin")
    page = sw._HotspotPage(defaults)
    assert not [lab.text() for lab in page.findChildren(QLabel)
                if "Windows" in lab.text() and not lab.isHidden()]
