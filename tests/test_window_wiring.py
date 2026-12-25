"""The doctor, "Why am I slow?" and places in the real window, with real clicks
and fakes only: no network, no routes, no process."""
from __future__ import annotations

import os
import subprocess
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from xrayui import i18n, paths  # noqa: E402
from xrayui.core import connection, doctor, leakcheck, places, speedcap  # noqa: E402
from xrayui.core import settings as app_settings  # noqa: E402
from xrayui.core._net_common import Interface  # noqa: E402
from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.core.state import State  # noqa: E402
from xrayui.core.subscription import Subscription  # noqa: E402
from xrayui.i18n import tr  # noqa: E402
from xrayui.ui import main_window as mw  # noqa: E402
from xrayui.ui.settings_window import SettingsWindow  # noqa: E402

HOME_MAC, CAFE_MAC = "aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class Net:
    """The network the machine is on, and how often the full read ran."""

    def __init__(self):
        self.mac, self.gateway, self.reads, self.cheap = HOME_MAC, "192.0.2.1", 0, 0

    def detect(self):
        self.cheap += 1
        return Interface(alias="en9", ipv4="192.0.2.50", gateway=self.gateway)

    def current(self):
        self.reads += 1
        return places.Network("wifi", "Blue Cup", self.mac, "en9")

    def move(self, mac, gateway):
        self.mac, self.gateway = mac, gateway


@pytest.fixture(params=["en", "fa"])
def win(qapp, tmp_path, monkeypatch, request):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    paths.ensure_dirs()
    i18n.set_language(request.param)
    qapp.setLayoutDirection(Qt.RightToLeft if request.param == "fa" else Qt.LeftToRight)
    net = Net()
    monkeypatch.setattr(mw.network, "detect_interface", net.detect)
    monkeypatch.setattr(mw.places, "current", net.current)
    monkeypatch.setattr(mw.netview, "snapshot", lambda: None)
    monkeypatch.setattr(mw.machine_mod, "lanes_input", lambda: None)
    monkeypatch.setattr(mw, "is_xray_running", lambda: False)
    monkeypatch.setattr(mw.MainWindow, "_refresh_routes", lambda self: None)
    window = mw.MainWindow(elevated=False)

    def run_now(work, done):
        try:
            result = work()
        except Exception as exc:
            done(result=None, error=str(exc))
        else:
            done(result=result)

    monkeypatch.setattr(window, "_run_async", run_now)
    monkeypatch.setattr(window, "_after_connect", lambda: window._apply_place())
    monkeypatch.setattr(window, "_sync_health_timer", lambda: None)
    window.net = net
    window.calls = []
    window.servers = [window.store.save(Profile(
        name=name, address=f"203.0.113.{n}", port=443, id="u", uid=f"s{n}",
        protocol="vless", network="xhttp"))
        for n, name in enumerate(("Frankfurt", "Amsterdam", "Paris"), 1)]
    window.store.set_active("s1")
    window._reload_profiles()
    monkeypatch.setattr(window.conn, "connect",
                        lambda p: window.calls.append(("connect", p.uid)))
    monkeypatch.setattr(window.conn, "reconnect",
                        lambda p: window.calls.append(("reconnect", p.uid)))
    monkeypatch.setattr(window.conn.xray, "is_running", lambda: True)
    window.show()
    qapp.processEvents()
    yield window
    window.prepare_quit()
    window.close()
    window.deleteLater()
    qapp.setLayoutDirection(Qt.LeftToRight)
    i18n.set_language("en")


def connected(win, monkeypatch, uid="s1"):
    monkeypatch.setattr(win.conn, "is_connected", lambda: True)
    monkeypatch.setattr(type(win.conn.state), "profile_uid", property(lambda _s: uid))
    monkeypatch.setattr(type(win.conn.state), "chain_uid", property(lambda _s: ""))
    win._xray_running = True


def wait_for(check, timeout=15.0):
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        QApplication.processEvents()
        time.sleep(0.01)


def press(box, text):
    next(b for b in box.buttons() if b.text() == text).click()
    QApplication.processEvents()


# -- a fresh install -----------------------------------------------------------

def test_a_fresh_install_asks_nothing_and_starts_nothing(win, monkeypatch):
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a))
    win._check_route_health()
    win._look_for_place()
    QApplication.processEvents()
    assert (win.net.cheap, win.net.reads, started) == (0, 0, [])
    assert win._doctor_dialog is None and win._speed_dialog is None
    assert win._place_dialog is None
    assert not State().place_id() and win.status_card.place_line.isHidden()
    assert connection._protected_settings() == app_settings.load()


# -- the doctor ----------------------------------------------------------------

def ask_doctor(win, monkeypatch, action, site=""):
    """Open it from the header button, run a faked check, press its one button."""
    runs = []

    def check(_context, asked, _on_step=None, _cancel=None):
        runs.append(asked)
        return doctor.Facts(), doctor.Finding("CANNOT_TELL", action)

    monkeypatch.setattr(doctor, "check", check)
    win.status_card.btn_fix.click()
    dialog = win._doctor_dialog
    if site:
        dialog.btn_one_site.click()
        dialog.site_edit.setText(site)
        dialog.btn_check.click()
    else:
        dialog.btn_nothing.click()
    wait_for(lambda: not dialog.btn_action.isHidden())
    dialog.btn_action.click()
    QApplication.processEvents()
    return dialog, runs


def fake_delays(monkeypatch, delays):
    def real_delay_all(profiles, report, _cancel, **_kw):
        for p in profiles:
            report(p.uid, delays.get(p.uid), None if p.uid in delays else "timeout")

    monkeypatch.setattr(mw.speedtest, "real_delay_all", real_delay_all)


def test_every_action_of_the_doctor_has_a_handler(win):
    actions = {finding.action for _rule, finding in doctor._RULES}
    actions.add(doctor._CANNOT_TELL.action)
    # "retry" is the dialog's own, "none" has no button
    assert actions - {"retry", "none"} == set(win._doctor_actions())


def test_connect(win, monkeypatch):
    ask_doctor(win, monkeypatch, "connect")
    assert win.calls == [("connect", "s1")] and win._doctor_dialog is None


def test_reconnect_keeps_the_same_server(win, monkeypatch):
    connected(win, monkeypatch)
    win.store.set_active("s2")  # another row picked meanwhile
    ask_doctor(win, monkeypatch, "reconnect")
    assert win.calls == [("reconnect", "s1")]


def test_retry_checks_again(win, monkeypatch):
    dialog, runs = ask_doctor(win, monkeypatch, "retry")
    wait_for(lambda: len(runs) == 2)
    dialog.reject()


@pytest.mark.parametrize("action", ["switch_server", "try_other_server"])
def test_another_server_is_offered_and_never_taken_silently(win, monkeypatch, action):
    fake_delays(monkeypatch, {"s1": 1.0, "s2": 300.0, "s3": 90.0})
    ask_doctor(win, monkeypatch, action)
    wait_for(lambda: win._offer_box is not None)
    assert "Paris" in win._offer_box.text()
    assert win.calls == [] and win.store.active_uid() == "s1"
    press(win._offer_box, tr("Switch to {name}", name="Paris"))
    assert win.calls == [("connect", "s3")] and win.store.active_uid() == "s3"


def test_no_other_server_answers(win, monkeypatch):
    fake_delays(monkeypatch, {})
    ask_doctor(win, monkeypatch, "switch_server")
    assert win._offer_box.text() == tr("None of your other servers answered.")
    assert win.calls == []
    win._offer_box.close()


def test_open_subscription_selects_its_row(win, monkeypatch):
    win.subs.save(Subscription(name="other", url="https://example.invalid/a", uid="a"))
    win.subs.save(Subscription(name="mine", url="https://example.invalid/b", uid="b",
                               profile_uids=["s1"]))
    win._reload_subs()
    ask_doctor(win, monkeypatch, "open_subscription")
    assert win._stack.currentIndex() == mw.PAGE_SUBS
    rows = win.subs_panel._rows
    chosen = [rows.itemAt(i).widget().uid for i in range(rows.count())
              if rows.itemAt(i).widget().property("selected")]
    assert chosen == ["b"]


def test_open_routes(win, monkeypatch):
    win._show_page(mw.PAGE_SERVERS)
    ask_doctor(win, monkeypatch, "open_routes")
    assert win._stack.currentIndex() == mw.PAGE_ROUTES


def test_send_through_tunnel_has_the_receipt_and_undo_of_a_drop(win, monkeypatch):
    before = [{"profile_uid": "", "domains": ["domain:example.org"],
               "enabled": True, "target": "direct"}]
    win.settings["site_routes"] = before
    ask_doctor(win, monkeypatch, "send_through_tunnel", site="example.org")
    assert win.settings["site_routes"] == [
        {"profile_uid": "s1", "domains": ["domain:example.org"],
         "enabled": True, "target": "server"}]
    assert not win.routes_page.receipt.isHidden()
    win.routes_page.btn_undo.click()
    assert win.settings["site_routes"] == before


def test_speed_from_the_doctor(win, monkeypatch):
    ask_doctor(win, monkeypatch, "speed_test")
    assert win._speed_dialog is not None
    win._speed_dialog.reject()


def test_the_fix_button_hides_only_while_traffic_flows(win, monkeypatch):
    assert not win.status_card.btn_fix.isHidden()
    connected(win, monkeypatch)
    win._last_counters = (10, 10)
    win._sync_fix_button(True)
    assert win.status_card.btn_fix.isHidden()
    win._last_counters = (10, 0)
    win._sync_fix_button(True)
    assert not win.status_card.btn_fix.isHidden()


def test_a_failed_connect_offers_the_doctor(win):
    win._on_conn_done(error="boom")
    press(win._failed_box, tr("Fix it for me"))
    assert win._doctor_dialog is not None
    win._doctor_dialog.reject()


# -- why am I slow -------------------------------------------------------------

def slow_report(on_step, _cancel):
    steps = tuple(speedcap.Step(n, 10_000_000, 5.0, mbps, 0)
                  for n, mbps in ((1, 4.0), (4, 16.0), (16, 40.0)))
    for step in steps:
        on_step(step)
    return speedcap.Report(steps, speedcap.PER_CONNECTION)


def test_fix_it_saves_the_number_reconnects_and_undo_restores(win, monkeypatch):
    connected(win, monkeypatch)
    win.tools.btn_slow.click()
    dialog = win._speed_dialog
    dialog._run = slow_report
    dialog.btn_start.click()
    wait_for(lambda: dialog.btn_action.text() == tr("Fix it")
             and not dialog.btn_action.isHidden())
    dialog.btn_action.click()
    assert win.store.get("s1").xhttp_connections == 16
    assert win.calls == [("reconnect", "s1")]
    assert dialog.btn_action.text() == tr("Undo")
    dialog.btn_action.click()
    assert win.store.get("s1").xhttp_connections == 0
    assert win.calls == [("reconnect", "s1")] * 2


def test_nothing_of_ours_runs_under_a_measurement(win, monkeypatch):
    connected(win, monkeypatch)
    release = threading.Event()

    def stuck(_on_step, _cancel):
        release.wait(2)
        return speedcap.Report((), speedcap.UNKNOWN)

    win._open_speed()
    dialog = win._speed_dialog
    dialog._run = stuck
    dialog.btn_start.click()
    try:
        fake_delays(monkeypatch, {"s2": 1.0})
        win._start_test(["s2"], True)
        assert win._test_delays == {}
        win.settings["selfheal"] = {"enabled": True}
        probed = []
        monkeypatch.setattr(mw.health, "probe", lambda: probed.append(1) or False)
        win._check_health()
        win._fire_retry(win._retry_generation)
        assert probed == [] and win.calls == []
        win._open_speed()
        assert win._speed_dialog is dialog
    finally:
        release.set()
        dialog.reject()


def test_test_my_other_servers_runs_the_delay_test(win, monkeypatch):
    fake_delays(monkeypatch, {"s1": 5.0, "s2": 6.0})
    win._open_speed()
    win._speed_dialog.testServersRequested.emit()
    assert win._stack.currentIndex() == mw.PAGE_SERVERS
    assert win._test_delays == {"s1": 5.0, "s2": 6.0}
    win._speed_dialog.reject()


# -- places --------------------------------------------------------------------

def places_on(win, items=()):
    win.settings["places_enabled"] = True
    win.settings["places"] = list(items)
    app_settings.save(win.settings)


def a_place(mac, pid, name, kind="public", **extra):
    fp = places.fingerprint(places.Network("wifi", "", mac, "en9"))
    return {"id": pid, "name": name, "kind": kind, "networks": [fp],
            **places.defaults(kind), **extra}


def test_a_new_network_is_asked_about_once_and_not_now_is_remembered(win):
    places_on(win)
    win._check_route_health()
    dialog = win._place_dialog
    assert dialog is not None and dialog.isVisible() and not dialog.isModal()
    win._check_route_health()
    assert win._place_dialog is dialog and win.net.reads == 1
    dialog.not_now.click()
    assert State().skipped_places()
    win._place_key = win._place_fp = None
    win._check_route_health()
    assert win._place_dialog is None


def test_choosing_a_cafe_connects_and_says_what_is_on(win):
    places_on(win)
    win._check_route_health()
    win._place_dialog.choices["public"].click()
    QApplication.processEvents()
    assert win.calls == [("connect", "s1")]
    assert State().place_id() == "1"
    assert win.status_card.place_line.text() == tr(
        "{place}: the kill switch is on here", place="Blue Cup")
    assert connection._protected_settings()["killswitch"]["enabled"] is True
    assert app_settings.load()["killswitch"]["enabled"] is False


def test_from_the_tray_the_question_waits_for_the_window(win, monkeypatch):
    places_on(win)
    said = []
    monkeypatch.setattr(win, "_notify", lambda *a: said.append(a[0]))
    win.hide()
    win._check_route_health()
    win._check_route_health()
    assert win._place_dialog is None and said == [tr("New network")]
    win.show()
    wait_for(lambda: win._place_dialog is not None)
    win._place_dialog.reject()


def test_a_known_place_moves_the_tunnel_to_its_server(win, monkeypatch):
    places_on(win, [a_place(HOME_MAC, "1", "Cafe", profile_uid="s2")])
    connected(win, monkeypatch)
    win._check_route_health()
    assert ("reconnect", "s2") in win.calls and win.store.active_uid() == "s2"
    assert "Cafe" in win.step_label.text()


def test_leaving_a_public_place_while_blocked_keeps_its_protection(win, monkeypatch):
    places_on(win, [a_place(CAFE_MAC, "1", "Cafe"),
                    a_place(HOME_MAC, "2", "Home", kind="home")])
    win.net.move(CAFE_MAC, "198.51.100.1")
    win._check_route_health()
    assert State().place_id() == "1"
    held = [True]
    monkeypatch.setattr(win, "_guard_held", lambda: held[0])
    win.net.move(HOME_MAC, "192.0.2.1")
    win._check_route_health()
    assert State().place_id() == "1"
    assert connection._protected_settings()["killswitch"]["enabled"] is True
    held[0] = False
    win._check_route_health()
    assert State().place_id() == "2"
    assert win.status_card.place_line.isHidden()


def test_turning_places_off_forgets_the_place(win):
    places_on(win, [a_place(HOME_MAC, "1", "Cafe")])
    win._check_route_health()
    win.settings["places_enabled"] = False
    app_settings.save(win.settings)
    win._reset_places()
    assert not State().place_id() and win.status_card.place_line.isHidden()


def test_a_place_can_only_add_protection(tmp_path, monkeypatch):
    saved = dict(app_settings.load(), places_enabled=True,
                 killswitch={"enabled": True},
                 places=[a_place(HOME_MAC, "1", "Home", kind="home")])
    app_settings.save(saved)
    for place_id in ("1", "missing", ""):
        State().set_place(place_id)
        assert connection._protected_settings()["killswitch"]["enabled"] is True
    (paths.state_dir() / "place.txt").write_bytes(b"\xff\xfe")
    assert connection._protected_settings()["killswitch"]["enabled"] is True


def test_the_kill_switch_of_a_place_is_installed_by_the_connect_path(monkeypatch):
    added = []
    monkeypatch.setattr(connection.network, "add_killswitch_routes",
                        lambda: added.append(1))
    app_settings.save(dict(app_settings.load(), places_enabled=True,
                           places=[a_place(CAFE_MAC, "1", "Cafe")]))
    conn = connection.Connection()
    conn._install_killswitch()
    assert added == []
    conn.state.set_place("1")
    conn._install_killswitch()
    assert added == [1]


def test_the_settings_page_adds_this_network(qapp, win, monkeypatch):
    settings = SettingsWindow(win.settings, win, topic="places")
    page = settings._pages["places"]
    assert page.enabled.isChecked() is False
    monkeypatch.setattr("xrayui.ui.settings_window.NewPlaceDialog.exec",
                        lambda dialog: (dialog.choices["work"].click(), 1)[1])
    page.btn_add.click()
    wait_for(lambda: page.places())
    page.enabled.click()
    values = settings.values()
    assert values["places_enabled"] is True
    assert [p["kind"] for p in values["places"]] == ["work"]
    page.btn_add.click()
    wait_for(lambda: page.btn_add.isEnabled())
    assert page.note.text() == tr("This network is already in your list.")
    settings.reject()


# -- the direct probe of the leak check ----------------------------------------

class Child:
    def __init__(self, *_a, **_k):
        self.dead = threading.Event()

    def poll(self):
        return 0 if self.dead.is_set() else None

    def terminate(self):
        self.dead.set()

    kill = terminate

    def wait(self, timeout=None):
        return 0


def test_two_probes_never_overlap_and_quitting_kills_the_child(monkeypatch):
    children = []

    real_popen = leakcheck.subprocess.Popen

    def popen(args, *a, **k):
        # The patch is process-wide: only the probe's own core counts.
        if not str(args[-1]).endswith("leakcheck-probe.json"):
            return real_popen(args, *a, **k)
        children.append(Child())
        return children[-1]

    monkeypatch.setattr(leakcheck.subprocess, "Popen", popen)
    monkeypatch.setattr(leakcheck.proc, "xray_launch_kwargs", lambda: {})
    monkeypatch.setattr(leakcheck, "_port_open", lambda _port: False)
    result = []
    first = threading.Thread(
        target=lambda: result.append(leakcheck._run_real_ip_probe("en9", timeout=2)))
    first.start()
    wait_for(lambda: children)
    assert leakcheck._run_real_ip_probe("en9", timeout=0.1) is None
    assert len(children) == 1
    leakcheck.stop_probe()
    first.join(1)
    assert not first.is_alive() and result == [None] and children[0].dead.is_set()


def test_a_message_box_is_never_left_blocking(win):
    """The connect-failed box is opened, not exec'd."""
    win._show_connect_failed("x")
    assert isinstance(win._failed_box, QMessageBox) and win._failed_box.isVisible()
    win._failed_box.close()
