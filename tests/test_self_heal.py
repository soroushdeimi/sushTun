"""The window that heals itself: a fake connection, a fake probe, no network.

Every test drives MainWindow's own slots and runs its workers inline, so what
is checked is the behaviour the user sees -- which server an automatic
reconnect goes to, when the next attempt is scheduled, what the status line
says -- and never the shape of the code that produced it.
"""
from __future__ import annotations

import copy
import os
import time
from types import SimpleNamespace

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from xrayui import paths  # noqa: E402
from xrayui.core import (
    health,  # noqa: E402
    serverless,  # noqa: E402
)
from xrayui.core import network as network_mod  # noqa: E402
from xrayui.core import settings as app_settings  # noqa: E402
from xrayui.core._net_common import Interface  # noqa: E402
from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.i18n import set_language, tr  # noqa: E402
from xrayui.ui import main_window as mw  # noqa: E402
from xrayui.ui.security_page import SecurityPage  # noqa: E402
from xrayui.ui.settings_window import SettingsWindow  # noqa: E402


class FakeConn:
    """Stands in for core.connection.Connection.

    `reconnect` records what it was handed and then fails unless a test lets
    it succeed; `remember_addresses` counts its calls. That is the whole
    point of the feature: an automatic reconnect must go to the server that
    was connected, not to whichever row the user selected.
    """

    def __init__(self, *, has_remember=True):
        self.state = SimpleState()
        self.xray = SimpleNamespace(is_running=lambda: True)
        self.guard_held = False
        self.roamed_to = None
        self.connected = False
        self.killswitch_active = False
        self.connect_target = None
        self.reconnect_target = None
        self.disconnects = 0
        self.remembers = []
        self.remember_calls = 0
        self.alive = True
        # Every attempt fails unless a test says otherwise.
        self.reconnect_error = RuntimeError("server is dead")
        if not has_remember:
            # A build without the contract's remember_addresses: the window
            # must fall back quietly instead of raising AttributeError.
            return
        self.remember_addresses = self._remember

    def is_connected(self) -> bool:
        return self.connected

    def connect(self, profile) -> None:
        self.connect_target = profile
        self.state.profile_uid = getattr(profile, "uid", None)
        self.connected = True

    def disconnect(self) -> None:
        self.disconnects += 1
        self.connected = False
        self.state.profile_uid = None
        self.state.chain_uid = None

    def reconnect(self, profile) -> None:
        self.reconnect_target = profile
        if self.reconnect_error is not None:
            raise self.reconnect_error
        self.connect(profile)

    def _remember(self, profiles) -> None:
        self.remember_calls += 1
        self.remembers.append(list(profiles))

    def recover_if_stale(self, dns_retries: int = 8) -> bool:
        return False

    def repair_route_if_needed(self):
        return None

    def repair_dns_if_needed(self):
        return None


class SimpleState:
    """The State attributes the window reads, nothing else."""

    profile_uid: str | None = None
    chain_uid: str | None = None
    alias = "en0"
    gateway = "192.168.1.1"
    ipv4 = "192.168.1.5"
    tun_index = None
    server_ip = None


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


def _profile(name: str, uid: str) -> Profile:
    return Profile(name=name, protocol="vless", address=f"{uid}.example.com",
                   port=443, id="u", uid=uid)


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    paths.ensure_dirs()
    window = mw.MainWindow(elevated=False)
    window.conn = FakeConn()
    window.store.save(_profile("Fast", "u1"))
    window.store.save(_profile("Slow", "u2"))
    window.store.set_active("u1")
    window._reload_profiles()
    window.results.set("u1", delay_ms=90.0, error=None, skipped=False)
    window.results.set("u2", delay_ms=20.0, error=None, skipped=False)
    # No real network, no real message boxes, workers run inline, and every
    # probe answers False so the decision is the code's and not the internet's.
    monkeypatch.setattr(network_mod, "detect_interface",
                        lambda: Interface("en0", "192.168.1.5", "192.168.1.1"))

    def inline(fn, done):
        try:
            result = fn()
        except Exception as exc:  # what the real worker reports
            done(error=exc)
        else:
            done(result=result)

    monkeypatch.setattr(window, "_run_async", inline)
    probes = []
    monkeypatch.setattr(health, "probe",
                        lambda timeout=6.0, opener=None: probes.append(True) or False)
    window.probes = probes
    notes = []
    monkeypatch.setattr(window, "_notify",
                        lambda title, message, icon: notes.append((title, message)))
    popups = []
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: popups.append(a)), raising=False)
    window.notes, window.popups = notes, popups
    yield window
    window.tailer.stop()
    window.close()


def _connect_to(window, profile) -> None:
    """The tunnel is up on *profile*, with the connection's state to say so."""
    window.conn.state.profile_uid = profile.uid
    window.conn.state.chain_uid = None
    window.conn.connected = True


def _pump(window, condition, timeout=5.0) -> None:
    """Let the window's queued worker callbacks land."""
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.005)


# -- the probe and the automatic reconnect -----------------------------------

def test_xray_death_reconnects_to_the_connected_server(win):
    # Another row is selected on purpose: the reconnect used to follow the
    # selection and quietly move the user to a different server.
    a, b = win.store.get("u1"), win.store.get("u2")
    _connect_to(win, a)
    win._set_active(b.uid)
    win.conn.xray = SimpleNamespace(is_running=lambda: False)

    win._check_health()

    assert win.conn.reconnect_target.uid == a.uid
    assert win.conn.reconnect_target.uid != b.uid
    assert win.store.active_uid() == b.uid  # the selection is untouched


def test_the_first_two_failed_probes_do_not_reconnect(win):
    _connect_to(win, win.store.get("u1"))
    win._check_health()
    win._check_health()
    assert win.conn.reconnect_target is None  # still "suspect", not dead
    assert win._policy.next_attempt_at is None
    win._check_health()  # the third: now it is a reconnect
    assert win.conn.reconnect_target is not None


def test_a_good_probe_ends_the_incident(win):
    _connect_to(win, win.store.get("u1"))
    win._check_health()
    win._check_health()
    assert win.conn.reconnect_target is None
    win.probes.clear()
    win.probes.append(False)  # from here on every probe answers True
    win._check_health()
    assert win._health_timer.isActive()


def test_a_failure_schedules_a_retry_and_opens_no_message_box(win, monkeypatch):
    _connect_to(win, win.store.get("u1"))
    scheduled = []
    monkeypatch.setattr(mw.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: scheduled.append((ms, fn))),
                        raising=False)
    win._auto_reconnect("no answer")

    assert win.popups == []  # an automatic attempt never opens a dialog
    assert win._busy is False
    assert win._auto_pending is True
    assert win._health_timer.isActive()
    assert len(scheduled) == 1
    ms, fn = scheduled[0]
    # Policy's first backoff is 5 s; the window converts it to milliseconds.
    assert ms == 5000
    win.probes.clear()
    fn()
    # The retry ran, failed again, and scheduled the next one.
    assert len(scheduled) == 2


def test_the_retry_is_notified_once_per_incident(win):
    _connect_to(win, win.store.get("u1"))
    for _ in range(3):
        win._auto_reconnect("no answer")
    assert len(win.notes) == 1
    assert win.notes[0][1] == tr("Reconnecting to {name}…", name="Fast")


def test_the_second_failure_of_the_incident_says_nothing_new(win):
    _connect_to(win, win.store.get("u1"))
    win._auto_reconnect("no answer")
    win._auto_reconnect("no answer")
    assert len(win.notes) == 1


def test_disconnect_cancels_a_pending_retry(win, monkeypatch):
    _connect_to(win, win.store.get("u1"))
    scheduled = []
    monkeypatch.setattr(mw.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: scheduled.append(fn)),
                        raising=False)
    win._auto_reconnect("no answer")
    assert scheduled and win._auto_pending

    win._disconnect()
    _pump(win, lambda: not win._busy)

    assert win._auto_pending is False
    assert win.conn.disconnects == 1
    before = win.conn.reconnect_target
    scheduled[0]()  # the attempt lands after the cancel: it must not run
    assert win.conn.reconnect_target == before


def test_connect_cancels_a_pending_retry(win, monkeypatch):
    _connect_to(win, win.store.get("u1"))
    scheduled = []
    monkeypatch.setattr(mw.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: scheduled.append(fn)),
                        raising=False)
    win._auto_reconnect("no answer")
    win._connect()
    _pump(win, lambda: not win._busy)
    assert win._auto_pending is False
    assert win.conn.connect_target.uid == "u1"
    before = win.conn.reconnect_target
    scheduled[0]()
    assert win.conn.reconnect_target == before


def test_disconnect_during_an_attempt_is_not_ignored(win, monkeypatch):
    # The attempt is running (busy), so _disconnect() must not queue behind
    # it and must not drop the click: it is remembered and runs when the
    # attempt lands. The attempt is held here until the click has landed.
    _connect_to(win, win.store.get("u1"))
    held = []
    queued = []

    def parked(fn, done):
        held.append((fn, done))

    def run(fn, done):
        queued.append((fn, done))

    monkeypatch.setattr(win, "_run_async", parked)
    win._auto_reconnect("no answer")
    assert win._busy and win._auto_pending
    win._disconnect()
    assert win._auto_stop_requested is True
    assert win.step_label.text() == tr("Disconnecting...")

    # The attempt lands: its own handler must run the teardown the user
    # asked for, not another retry.
    monkeypatch.setattr(win, "_run_async", run)
    fn, done = held.pop()
    try:
        fn()
    except Exception as exc:  # the attempt fails, as it does in the app
        done(error=exc)
    else:
        done(result=None)
    _pump(win, lambda: not win._busy)
    assert len(queued) == 1
    queued[0][0]()  # the teardown the user asked for
    assert win.conn.disconnects == 1
    assert win._auto_pending is False
    assert win._auto_stop_requested is False


def test_the_button_stays_enabled_during_an_attempt(win, monkeypatch):
    _connect_to(win, win.store.get("u1"))
    monkeypatch.setattr(win, "_run_async", lambda fn, done: None)
    win._auto_reconnect("no answer")
    assert win._busy
    assert win.btn_disconnect.isEnabled()


def test_quit_lifts_the_guard_and_stops_the_retry(win, monkeypatch):
    _connect_to(win, win.store.get("u1"))
    win.conn.guard_held = True
    win._auto_pending = True
    win._sync_health_timer()
    assert win._health_timer.isActive()
    scheduled = []
    monkeypatch.setattr(mw.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: scheduled.append(fn)),
                        raising=False)
    win._auto_reconnect("no answer")
    assert scheduled

    win.prepare_quit()
    win.close()

    assert win.conn.disconnects >= 1  # the guard went down with the app
    assert not win._health_timer.isActive()
    assert win._auto_pending is False


# -- failover ----------------------------------------------------------------

def test_failover_off_never_changes_server(win):
    a = win.store.get("u1")
    _connect_to(win, a)
    for _ in range(4):
        win._auto_reconnect("no answer")
    # Every attempt went to the connected server, never to another row.
    assert win.conn.reconnect_target.uid == a.uid
    assert win.store.active_uid() == "u1"
    # The one message of the incident names the connected server.
    assert len(win.notes) == 1
    assert win.notes[0][1] == tr("Reconnecting to {name}…", name="Fast")


def test_failover_on_switches_after_two_failures(win):
    a, b = win.store.get("u1"), win.store.get("u2")
    _connect_to(win, a)
    win.settings["selfheal"]["failover"] = True
    win._auto_reconnect("no answer")  # failure 1
    assert win.conn.reconnect_target.uid == a.uid
    win._auto_reconnect("no answer")  # failure 2: this server is dead
    # The other server is now the target, and the attempt is scheduled with
    # the normal first backoff delay -- not run on the spot: a list of dead
    # servers must not be walked through in one go. Nothing is announced
    # while the tunnel is still unproven.
    assert win._auto_pending is True
    assert win._live_target.uid == b.uid
    assert not any("Switched to" in title for title, _ in win.notes)
    # The switch succeeds; only the probe that answers announces it.
    win.conn.reconnect_error = None
    win._auto_reconnect("failover")
    win._policy.on_probe(True, True, 0.0)
    win._after_good_probe()
    assert win.store.active_uid() == "u2"
    assert any("Switched to" in title for title, _ in win.notes)


def test_a_chain_never_fails_over(win):
    from xrayui.core import chains

    _connect_to(win, win.store.get("u1"))
    win.settings["selfheal"]["failover"] = True
    plan = chains.ResolvedChain(uid="c1", name="Chain", _profile_data=())
    win.conn.state.chain_uid = "c1"
    win._connected_chain = plan
    for _ in range(4):
        win._auto_reconnect("no answer")
    # A failed attempt clears conn.state, so the target's own type is what
    # keeps the chain from ever being switched.
    assert win.conn.reconnect_target is plan
    assert win.store.active_uid() == "u1"


def test_every_candidate_failed_spaces_the_retries_by_the_minute(win, monkeypatch):
    # A, B and C all raise. The first round walks the list on the 5 s
    # backoff; once every candidate has failed, each rebuild is a minute
    # apart instead of every 5 s forever.
    win.store.save(_profile("Third", "u3"))
    win._reload_profiles()
    win.results.set("u3", delay_ms=5.0, error=None, skipped=False)
    _connect_to(win, win.store.get("u1"))
    win.settings["selfheal"]["failover"] = True
    scheduled = []
    monkeypatch.setattr(mw.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: scheduled.append(ms)),
                        raising=False)
    for _ in range(6):
        win._auto_reconnect("no answer")
    assert win._auto_exhausted is True
    # The switch away from a failed server keeps the 5 s first delay...
    assert scheduled[0] == 5000
    # ...and once the whole list is exhausted the delay is the minute.
    assert scheduled[-1] == 60_000


def test_the_teardown_of_a_stopped_attempt_keeps_the_window_busy(win, monkeypatch):
    # The user pressed Disconnect while an attempt ran. The teardown that
    # follows must hold the window busy, or Connect would start a second
    # tunnel while the first is still coming down.
    _connect_to(win, win.store.get("u1"))
    held = []

    def parked(fn, done):
        held.append((fn, done))

    monkeypatch.setattr(win, "_run_async", parked)
    win._auto_reconnect("no answer")
    win._disconnect()
    assert win._auto_stop_requested is True

    fn, done = held.pop()
    try:
        fn()
    except Exception as exc:
        done(error=exc)
    else:
        done(result=None)

    assert win._busy is True
    assert win._auto_pending is False
    assert win.btn_connect.isEnabled() is False
    # The teardown itself is queued behind the same handler; run it.
    teardown, teardown_done = held.pop()
    teardown()
    teardown_done()
    assert win.conn.disconnects == 1
    assert win._busy is False


def test_a_dead_server_is_not_torn_down_every_minute(win):
    # Failover off: the tunnel keeps coming up on a dead server, so the
    # rebuilds are spaced out (60 s, then 120, then 300 s) instead of
    # repeating every tick forever. The 20 s tick's probes are what count.
    _connect_to(win, win.store.get("u1"))
    win.settings["selfheal"]["failover"] = False
    policy = win._policy

    def bad(at):
        return policy.on_probe(False, True, at, False)

    # A tunnel that came up at t=0 and answers nothing: the first two bad
    # probes only watch, and the third, past the 60 s wait, rebuilds.
    policy.on_reconnect_ok(0.0)
    assert [bad(t) for t in (20.0, 40.0)] == [health.SUSPECT, health.SUSPECT]
    assert bad(60.0) == health.RECONNECT
    # The next rebuild waits 120 s, then 300 s -- measured on the tick.
    policy.on_reconnect_ok(60.0)
    assert [bad(t) for t in (80.0, 100.0, 120.0, 140.0, 160.0)] == \
        [health.SUSPECT] * 5
    assert bad(180.0) == health.RECONNECT
    policy.on_reconnect_ok(180.0)
    assert [bad(t) for t in (200.0, 220.0, 240.0, 260.0)] == \
        [health.SUSPECT] * 4
    assert bad(480.0) == health.RECONNECT


# -- what the timer watches ---------------------------------------------------

def test_no_probing_when_offline(win):
    _connect_to(win, win.store.get("u1"))
    network_mod.detect_interface = lambda: None
    win._check_health()
    # The probe is what answers first; the interface is only asked about
    # when nothing came back, and an offline machine changes nothing.
    assert win.probes == [True]
    assert win.conn.reconnect_target is None


def test_no_probing_while_busy(win):
    _connect_to(win, win.store.get("u1"))
    win._busy = True
    win._check_health()
    assert win.probes == []


def test_no_two_probes_at_once(win):
    _connect_to(win, win.store.get("u1"))
    win._health_probing = True
    win._check_health()
    assert win.probes == []


def test_serverless_only_is_not_probed(win):
    _connect_to(win, serverless.only_profile())
    win._check_health()
    assert win.probes == []


def test_the_health_timer_runs_only_while_connected_or_pending(win):
    assert not win._health_timer.isActive()
    _connect_to(win, win.store.get("u1"))
    win._sync_health_timer()
    assert win._health_timer.isActive()
    assert win._health_timer.interval() == mw._HEALTH_MS == 20_000
    win.conn.connected = False
    win._sync_health_timer()
    assert not win._health_timer.isActive()
    win._auto_pending = True
    win._sync_health_timer()
    assert win._health_timer.isActive()


def test_selfheal_off_stops_the_timer(win):
    _connect_to(win, win.store.get("u1"))
    win._sync_health_timer()
    assert win._health_timer.isActive()
    win.settings["selfheal"]["enabled"] = False
    win._sync_health_timer()
    assert not win._health_timer.isActive()


def test_a_hidden_window_still_probes(win):
    # The health tick is not part of the polling policy: a dead tunnel is
    # found from the tray too.
    _connect_to(win, win.store.get("u1"))
    win._sync_health_timer()
    win.hide()
    qapp = QApplication.instance()
    qapp.processEvents()
    assert win._health_timer.isActive()


# -- the status line ----------------------------------------------------------

def test_the_subtitle_says_reconnecting_while_a_retry_is_pending(win):
    _connect_to(win, win.store.get("u1"))
    win._auto_pending = True
    win._refresh_status_subtitle()
    assert win.toolbar.subtitle.text() == tr("Connection lost. Reconnecting…")
    win.conn.guard_held = True
    win._refresh_status_subtitle()
    assert win.toolbar.subtitle.text() == tr(
        "Reconnecting… internet is blocked until the VPN is back.")
    # ... and the guard's line is the red one.
    assert mw.ERR in win.toolbar.subtitle.styleSheet()


def test_disconnect_stays_enabled_while_reconnecting(win):
    _connect_to(win, win.store.get("u1"))
    win._auto_pending = True
    win._refresh_status()
    assert win.btn_disconnect.isEnabled()


# -- the settings round-trip --------------------------------------------------

def test_settings_round_trip(win):
    saved = copy.deepcopy(app_settings.DEFAULTS)
    saved["selfheal"]["failover"] = True
    saved["selfheal"]["enabled"] = False
    saved["ipv6"]["block"] = False
    dlg = SettingsWindow(saved)
    page = dlg._pages["security"]
    assert page.selfheal_enabled.isChecked() is False
    assert page.selfheal_failover.isChecked() is True
    assert page.ipv6_block.isChecked() is False
    # The failover row is dead while the automatic reconnect is off.
    assert page.selfheal_failover.isEnabled() is False
    page.selfheal_enabled.setChecked(True)
    assert page.selfheal_failover.isEnabled() is True
    page.selfheal_failover.setChecked(False)
    page.ipv6_block.setChecked(True)
    out = dlg.values()
    assert out["selfheal"] == {"enabled": True, "failover": False}
    assert out["ipv6"] == {"block": True}
    dlg.close()


def test_a_saved_on_setting_is_read_back(win):
    saved = copy.deepcopy(app_settings.DEFAULTS)
    saved["selfheal"]["failover"] = True
    saved["ipv6"]["block"] = False
    dlg = SettingsWindow(saved)
    page = dlg._pages["security"]
    assert page.selfheal_failover.isChecked() is True
    assert page.ipv6_block.isChecked() is False
    dlg.close()


def test_the_security_page_carries_the_new_keys(win):
    security = SecurityPage(app_settings.load())
    assert security.collect()["selfheal"] == {"enabled": True, "failover": False}
    assert security.collect()["ipv6"] == {"block": True}
    security.selfheal_enabled.setChecked(False)
    assert security.collect()["selfheal"]["enabled"] is False
    security.close()


def test_a_connect_remembers_the_candidate_addresses(win):
    _connect_to(win, win.store.get("u1"))
    win.settings["selfheal"]["failover"] = True
    win.conn.reconnect_error = None
    win._auto_reconnect("no answer")
    assert win.conn.remember_calls == 1
    assert win.conn.remembers[0][0].uid == "u2"


def test_remembering_needs_no_connection_support(win):
    _connect_to(win, win.store.get("u1"))
    win.conn = FakeConn(has_remember=False)
    win._remember_candidates()  # a build without it must not fail


def test_remembering_is_skipped_without_failover(win):
    _connect_to(win, win.store.get("u1"))
    win.settings["selfheal"]["failover"] = False
    win.conn.reconnect_error = None
    win._auto_reconnect("no answer")
    assert win.conn.remember_calls == 0


# -- a way back while the kill switch blocks the internet (issue 22) ----------

def _show(win):
    win.show()
    QApplication.processEvents()


def test_reconnect_is_offered_while_the_guard_blocks_the_internet(win):
    _show(win)
    win.conn.guard_held = True
    win._refresh_status()
    assert not win.btn_reconnect.isHidden()
    assert win.btn_reconnect.isEnabled()
    win.conn.guard_held = False
    win._refresh_status()
    assert win.btn_reconnect.isHidden()


def test_reconnect_is_offered_when_xray_died_under_the_kill_switch(win):
    _show(win)
    _connect_to(win, win.store.get("u1"))
    win.conn.killswitch_active = True
    win.conn.xray = SimpleNamespace(is_running=lambda: False)
    win._xray_running = win._orphan_running = False
    win._orphan_check_pending = True  # no process query in this test
    win._refresh_status()
    assert not win.btn_reconnect.isHidden()
    win.conn.xray = SimpleNamespace(is_running=lambda: True)
    win._refresh_status()
    assert win.btn_reconnect.isHidden()


def test_a_settings_notice_survives_the_status_tick(win):
    _show(win)
    _connect_to(win, win.store.get("u1"))
    win._needs_reconnect("DNS changed")
    win._refresh_status()
    assert not win.btn_reconnect.isHidden()


def test_reconnect_under_the_guard_goes_to_the_server_that_dropped(win):
    win._live_target = win.store.get("u1")
    win.store.set_active("u2")
    win.conn.guard_held = True
    win.conn.reconnect_error = None
    win._reconnect_now()
    assert win.conn.reconnect_target.uid == "u1"


def test_a_failed_manual_reconnect_under_the_guard_keeps_retrying(win, monkeypatch):
    waits = []
    monkeypatch.setattr(mw.QTimer, "singleShot",
                        staticmethod(lambda ms, fn: waits.append((ms, fn))), raising=False)
    win._live_target = win.store.get("u1")
    win.conn.guard_held = True
    win._reconnect_now()
    assert win._auto_pending
    win.conn.reconnect_error, win.conn.reconnect_target = None, None
    waits[-1][1]()
    assert win.conn.reconnect_target.uid == "u1"


def test_a_failed_manual_reconnect_does_not_retry_with_healing_off(win):
    win.settings["selfheal"]["enabled"] = False
    win._live_target = win.store.get("u1")
    win.conn.guard_held = True
    win._reconnect_now()
    assert not win._auto_pending
    # Nothing is retrying, so the line must not claim that something is.
    win._refresh_status_subtitle()
    assert "VPN dropped" in win.toolbar.subtitle.text()
