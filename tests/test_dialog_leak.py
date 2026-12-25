"""Two late-widget races around the editing dialogs:

1. Dialogs spawned from the main window (DNS / Routing / Settings) stay
   children of that window forever after close, one whole editor per cycle.
2. A validation worker whose page was destroyed before it finishes must
   stay silent, not raise against dead widgets.
"""
from __future__ import annotations

import os
import sys
import threading
import traceback

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from xrayui import paths
    from xrayui.ui.main_window import MainWindow

    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    paths.ensure_dirs()

    def no_exec(self, *a, **k):
        return 0

    monkeypatch.setattr("xrayui.ui.main_window.DnsDialog.exec", no_exec)
    monkeypatch.setattr("xrayui.ui.main_window.RoutingDialog.exec", no_exec)
    monkeypatch.setattr(
        "xrayui.ui.settings_window.SettingsWindow.exec", no_exec)

    win = MainWindow(elevated=False)
    try:
        yield win
    finally:
        win.close()
        win.deleteLater()
        _flush()


def _flush() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_dns_dialog_cycles_leave_nothing_behind(window):
    from xrayui.ui.dns_dialog import DnsDialog

    for _ in range(4):
        window._open_dns()
    _flush()
    assert len(window.findChildren(DnsDialog)) == 0


def test_attaching_a_new_popup_menu_discards_the_old_one(qapp):
    from PySide6.QtWidgets import QMenu

    from xrayui.ui.mac import PopupButton

    btn = PopupButton("Routing", "Simple")
    for _ in range(4):
        menu = QMenu(btn)
        btn.set_menu(menu)
    _flush()
    assert len(btn.findChildren(QMenu)) == 1, (
        "every set_menu() parks another dead menu under the button")


@pytest.fixture
def no_editor_exec(monkeypatch):
    import xrayui.ui.dialogs as dialogs_mod
    import xrayui.ui.pages.chains_page as chains_mod
    import xrayui.ui.pages.routing_page as routing_mod

    def no_exec(self, *a, **k):
        return 0

    for cls in (dialogs_mod.ImportDialog, dialogs_mod.ProfileEditDialog,
                dialogs_mod.SubscriptionEditDialog, chains_mod.ChainEditor,
                routing_mod.RuleEditorDialog):
        monkeypatch.setattr(cls, "exec", no_exec, raising=False)


def test_editor_dialog_cycles_do_not_park_dialogs(window, no_editor_exec):
    from PySide6.QtWidgets import QDialog

    from xrayui.core.profiles import Profile

    window.store.save(Profile(name="s", address="a.example.com", port=443, id="u"))

    import xrayui.core.subscription as sub_mod

    sub = sub_mod.Subscription(name="A", url="https://example.com/sub")
    sub = window.subs.save(sub) or sub

    for _ in range(3):
        window._import()
        window._add_sub()
        window._edit(window.store.list()[0].uid)
        window._edit_sub(sub.uid)
        window._edit_chain()
        window._routing_page._add_set("empty")
        window._routing_page._add_rule()
    _flush()
    parked = [d for d in window.findChildren(QDialog)]
    assert parked == [], (
        f"editor cycles parked {len(parked)} dialogs: "
        f"{sorted({type(d).__name__ for d in parked})}")


def test_routing_dialog_cycles_leave_nothing_behind(window):
    from xrayui.ui.routing_dialog import RoutingDialog

    for _ in range(4):
        window._open_routing()
    _flush()
    assert len(window.findChildren(RoutingDialog)) == 0


def test_settings_window_cycles_leave_nothing_behind(window):
    from xrayui.ui.settings_window import SettingsWindow

    for _ in range(4):
        window._open_settings()
    _flush()
    assert len(window.findChildren(SettingsWindow)) == 0


def test_qr_dialog_cycles_leave_nothing_behind(qapp, monkeypatch):
    from xrayui.core.profiles import Profile
    from xrayui.ui.server_table import QrDialog
    from xrayui.ui.widgets import ProfilePanel

    monkeypatch.setattr(QrDialog, "exec", lambda self: 0)

    panel = ProfilePanel()
    p = Profile(name="S1", address="s.example.com", port=443, id="u", uid="u1")
    panel.set_profiles([p], "u1")

    for _ in range(4):
        panel._show_qr("u1")
    _flush()
    try:
        assert len(panel.findChildren(QrDialog)) == 0
    finally:
        panel.close()
        panel.deleteLater()
        _flush()


def test_a_late_validation_result_does_not_touch_a_dead_page(qapp, monkeypatch):
    import gc

    from xrayui.ui.pages import dns_page as dns_mod
    from xrayui.ui.pages.dns_page import DnsPage

    blocker = threading.Event()

    def slow_check(text):
        blocker.wait(10)
        return ""

    monkeypatch.setattr(dns_mod.xraycheck, "check_config", slow_check)

    errors: list[str] = []
    hook = sys.excepthook

    def recording(kind, value, tb):
        if kind is RuntimeError:
            # Where it came from: it may be a window an earlier test left behind.
            errors.append("".join(traceback.format_exception(kind, value, tb)))

    sys.excepthook = recording
    try:
        page = DnsPage({}, {})
        page.apply()
        page.deleteLater()
        _flush()
        blocker.set()
        for _ in range(20):
            qapp.processEvents()
        gc.collect()
    finally:
        sys.excepthook = hook

    bad = [e for e in errors if "already deleted" in e]
    assert not bad, bad[0]


@pytest.mark.parametrize("which", ["check now", "add place"])
def test_a_late_failure_does_not_touch_a_closed_settings_page(qapp, monkeypatch, which):
    from xrayui.ui import settings_window as mod

    blocker = threading.Event()

    def fail():
        blocker.wait(10)
        raise OSError("late")

    monkeypatch.setattr(mod.updates_mod, "latest_release", fail)
    monkeypatch.setattr(mod.places_mod, "current", fail)
    errors: list = []
    monkeypatch.setattr(sys, "excepthook", lambda _kind, value, _tb: errors.append(value))
    window = mod.SettingsWindow({})
    if which == "check now":
        window._pages["general"]._check_now()
    else:
        window._pages["places"]._add_here()
    window.deleteLater()
    _flush()
    blocker.set()
    assert mod.QThreadPool.globalInstance().waitForDone(5000)
    for _ in range(20):
        qapp.processEvents()
    assert not errors, errors


def test_a_retry_timer_that_outlives_its_window_does_nothing(qapp):
    import shiboken6

    from xrayui.ui.main_window import MainWindow

    window = MainWindow(elevated=True)
    window.settings["selfheal"] = {"enabled": True}
    generation = window._retry_generation
    calls = []
    window._auto_reconnect = calls.append
    window._fire_retry(generation)
    assert len(calls) == 1
    window.prepare_quit()
    window.close()
    shiboken6.delete(window)
    window._fire_retry(generation)
    assert len(calls) == 1
