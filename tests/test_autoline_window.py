"""The automatic line in the real window: the running config names the
candidates, the telemetry read steers, and a disconnect forgets."""
from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from xrayui import i18n, paths  # noqa: E402
from xrayui.core import autoroute, siteroutes, telemetry  # noqa: E402
from xrayui.core.network import DnsState, Interface  # noqa: E402
from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.ui import main_window  # noqa: E402

NAMES = ("Frankfurt", "Amsterdam", "Paris")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class Listener:
    """The metrics reader: every read is one new probe round."""

    def __init__(self):
        self.delays, self.round = {}, 0

    def read(self):
        self.round += 1
        return telemetry.Sample((0, 0), {}, {
            tag: (delay is not None, delay or 0, self.round, self.round)
            for tag, delay in self.delays.items()})


@pytest.fixture(params=["en", "fa"])
def window(qapp, tmp_path, monkeypatch, request):
    monkeypatch.setattr(paths, "base_dir", lambda: tmp_path)
    monkeypatch.setattr(paths, "state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(paths, "profiles_dir", lambda: tmp_path / "profiles")
    paths.ensure_dirs()
    i18n.set_language(request.param)
    qapp.setLayoutDirection(Qt.RightToLeft if request.param == "fa" else Qt.LeftToRight)
    monkeypatch.setattr(main_window.netview, "snapshot", lambda: None)
    monkeypatch.setattr(autoroute.Steering, "_force", lambda self, tag: True)
    win = main_window.MainWindow(elevated=False)
    monkeypatch.setattr(main_window.machine_mod, "lanes_input", lambda: win._machine)
    monkeypatch.setattr(win, "_run_async", lambda work, done: done(result=work()))
    monkeypatch.setattr(win, "_after_connect", lambda: None)
    monkeypatch.setattr(win, "_sync_health_timer", lambda: None)
    win.servers = [win.store.save(Profile(name=name, address=f"203.0.113.{n}", port=443,
                                          id="u", uid=f"s{n}", protocol="vless"))
                   for n, name in enumerate(NAMES, 1)]
    for n, server in enumerate(win.servers):
        win.results.set(server.uid, delay_ms=100 + n, error=None)
    win.store.set_active(win.servers[0].uid)
    win.settings["site_routes"] = [{"profile_uid": "", "domains": ["domain:example.com"],
                                    "enabled": True, "target": "auto"}]
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    qapp.setLayoutDirection(Qt.LeftToRight)
    i18n.set_language("en")


def tags(window) -> list[str]:
    return ["proxy", *(siteroutes.outbound_tag(p) for p in window.servers[1:])]


def connect(window, monkeypatch, auto=True, probed=True) -> Listener:
    config = {"routing": {"balancers": [
        {"tag": "auto", "selector": tags(window)}]}} if auto else {}
    paths.runtime_config().write_text(json.dumps(config), encoding="utf-8")
    window.conn.state.save(Interface("eth0", "192.0.2.2", "192.0.2.1"), "203.0.113.1", 7,
                           DnsState(), profile_uid=window.servers[0].uid)
    monkeypatch.setattr(window.conn, "is_connected", lambda: True)
    listener = window.conn.telemetry = Listener()
    if probed:
        listener.delays = dict(zip(tags(window), (300, 40, 200), strict=True))
    window._on_conn_done()
    return listener


def disconnect(window, monkeypatch) -> None:
    monkeypatch.setattr(window.conn, "is_connected", lambda: False)
    window.conn.telemetry = None
    window._on_conn_done()


def auto_line(window):
    return window.routes_page.line_for("auto")


def test_the_line_and_one_quiet_line_say_where_it_went(window, monkeypatch):
    told = []
    # No Xray runs here: the "tunnel dropped" alert is not what this is about.
    monkeypatch.setattr(window, "_check_security_alerts", lambda: None)
    monkeypatch.setattr(window, "_notify", lambda *a: told.append(a))
    connect(window, monkeypatch)
    window._sample_live()
    page = window.routes_page
    assert auto_line(window).detail == i18n.tr("Now on {server}", server="Amsterdam")
    assert i18n.tr("Picked a server for you.") in page.receipt_label.text()
    assert "Amsterdam" in page.receipt_label.text()
    assert not page.receipt.isHidden() and page.btn_receipt_test.isHidden()
    assert page.btn_undo.isHidden() and told == []


def test_a_disconnect_forgets_the_choice(window, monkeypatch):
    connect(window, monkeypatch)
    window._sample_live()
    first = window._steering
    disconnect(window, monkeypatch)
    assert window._steering is None
    assert auto_line(window).detail == i18n.tr("Picks when you connect")
    assert window.routes_page.receipt.isHidden()
    connect(window, monkeypatch, probed=False)
    assert window._auto_steering() is not first
    assert window._steering.chooser.current is None
    assert auto_line(window).detail == ""


def test_the_running_config_is_read_once_per_connection(window, monkeypatch):
    reads = []
    real = main_window._running_candidates
    monkeypatch.setattr(main_window, "_running_candidates",
                        lambda: reads.append(1) or real())
    connect(window, monkeypatch)
    for _ in range(4):
        window._sample_live()
        window._draw_routes()
    assert reads == [1]


def test_without_an_automatic_route_tick_is_never_called(window, monkeypatch):
    calls = []
    monkeypatch.setattr(autoroute.Steering, "tick", lambda *a: calls.append(a))
    connect(window, monkeypatch, auto=False)
    for _ in range(3):
        window._sample_live()
    assert calls == [] and window._steering is None


def test_when_none_answers_the_one_button_tests_the_servers(window, monkeypatch):
    listener = connect(window, monkeypatch)
    listener.delays = dict.fromkeys(tags(window))
    window._sample_live()
    window._sample_live()
    page = window.routes_page
    assert page.receipt_label.text() == i18n.tr(
        "None of your servers is answering. sushTun stays put and keeps trying.")
    asked = []
    monkeypatch.setattr(window, "_start_test", lambda uids, real: asked.append((uids, real)))
    QTest.mouseClick(page.btn_receipt_test, Qt.LeftButton)
    assert [sorted(uids) for uids, _real in asked] == [["s1", "s2", "s3"]]
    assert asked[0][1] is True and page.btn_receipt_test.isHidden()


def test_a_saved_change_takes_the_news_bar_back(window, monkeypatch):
    connect(window, monkeypatch)
    window._sample_live()
    page = window.routes_page
    page.show_receipt("Saved.", connected=True)
    assert not page.btn_undo.isHidden() and page.btn_receipt_test.isHidden()
    page.clear_news()
    assert not page.receipt.isHidden()


def test_hidden_it_keeps_reading_at_most_every_30_seconds(window, monkeypatch):
    connect(window, monkeypatch)
    window.hide()
    window._idle_reads = 50
    window._sync_telemetry(True)
    assert window._telemetry_timer.isActive()
    assert window._telemetry_timer.interval() <= 30_000
    ticked = window.conn.telemetry.round
    window._telemetry_tick()
    assert window.conn.telemetry.round == ticked + 1
    assert window._steering.chooser.current is not None


def test_a_move_leaves_the_users_undo_alone(window, monkeypatch):
    connect(window, monkeypatch)
    page = window.routes_page
    page.show_receipt("Saved.", connected=True, undo=True)
    window._announce_auto(autoroute.Decision(tags(window)[1], "Picked a server for you.", "better"))
    assert page.can_undo() and page.receipt_label.text().startswith("Saved.")
    window._announce_auto(autoroute.Decision(None, autoroute.REASONS["all_down"], "all_down"))
    assert not page.can_undo() and not page.btn_receipt_test.isHidden()
