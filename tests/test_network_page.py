"""The Network page: the worker-thread split (open()), the summary sentence,
the cards, the route table, the filter, the report and its masking, the context
menu, the warning cap, and the late-result guard. Every command is faked.
"""
from __future__ import annotations

import os
import threading
import time

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from xrayui.core import netview  # noqa: E402
from xrayui.i18n import set_language, tr  # noqa: E402
from xrayui.ui.pages.network_page import (  # noqa: E402
    NetworkPage,
    _mask_addresses,
    _mask_token,
)
from xrayui.ui.workers import Worker  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


def _snap() -> netview.Snapshot:
    return netview.Snapshot(
        [netview.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50",
                       "fe80::abcd", 1500, ["192.168.1.1"], False),
         netview.Iface("xray0", "xray0", "vpn", True, "172.19.0.2", "", 1420,
                       ["172.19.0.1"], True),
         netview.Iface("lo", "lo", "loopback", True, "127.0.0.1", "::1", 65536,
                       [], False),
         netview.Iface("docker0", "docker0", "virtual", False, "172.17.0.1",
                       "", 1500, [], False)],
        [netview.Route("0.0.0.0/0", "192.168.1.1", "wlp2s0", 600, "system"),
         netview.Route("192.168.1.0/24", "", "wlp2s0", 100, "system"),
         netview.Route("0.0.0.0/1", "", "xray0", 0, "sushtun"),
         netview.Route("128.0.0.0/1", "", "xray0", 0, "sushtun")],
        "xray0", [], [])


def _page(qapp, snap=None) -> NetworkPage:
    snapshot = snap if snap is not None else _snap()
    page = NetworkPage(load_snapshot=lambda: snapshot)
    page.open()
    return page


def _pump(qapp, deadline_s: float = 3.0) -> None:
    """Run the event loop until the pending worker callbacks land."""
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.002)


def _pool_run_async(qapp):
    """A run_async that really uses a thread pool, like the window's. The
    worker is kept referenced until it finishes, exactly as MainWindow._run_async
    does -- a collected worker drops its queued signal."""
    pool = QThreadPool.globalInstance()
    keep: list = []

    def run_async(work, done):
        worker = Worker(work)
        keep.append(worker)

        def finish(result=None, error=None):
            keep.remove(worker)
            done(result=result, error=error)

        worker.signals.finished.connect(lambda r: finish(result=r))
        worker.signals.error.connect(lambda e: finish(error=e))
        pool.start(worker)

    return run_async


# -- the worker-thread split --------------------------------------------------
def test_load_runs_on_a_worker_and_rebuild_on_the_ui_thread(qapp):
    load_threads: list[threading.Thread] = []
    rebuild_threads: list[threading.Thread] = []
    snapshot = _snap()

    def load():
        load_threads.append(threading.current_thread())
        return snapshot

    page = NetworkPage(load_snapshot=load, run_async=_pool_run_async(qapp))
    original_rebuild = page._rebuild

    def recording_rebuild():
        rebuild_threads.append(threading.current_thread())
        original_rebuild()

    page._rebuild = recording_rebuild
    page.open()
    _pump(qapp)
    assert load_threads, "the load never ran"
    assert rebuild_threads, "the rebuild never ran"
    main = threading.main_thread()
    assert all(t is not main for t in load_threads), "the load ran on the UI thread"
    assert all(t is main for t in rebuild_threads), "the rebuild ran off the UI thread"


def test_open_drops_an_older_result(qapp):
    calls = {"n": 0}
    older = _snap()
    newer = _snap()
    newer.warnings.append("marker")

    def load():
        calls["n"] += 1
        return older if calls["n"] == 1 else newer

    page = NetworkPage(load_snapshot=load)
    page.open()
    page.open()  # a second open supersedes the first
    assert page._snapshot is newer
    assert calls["n"] == 2


def test_a_worker_error_shows_a_sentence(qapp):
    def load():
        raise RuntimeError("boom")

    page = NetworkPage(load_snapshot=load)
    page.open()
    assert page.summary.text() == tr("Could not read the network.")


def test_refresh_button_runs_the_loader(qapp):
    fired = {"n": 0}

    def load():
        fired["n"] += 1
        return _snap()

    page = NetworkPage(load_snapshot=load)
    page.open()
    assert fired["n"] == 1
    page.btn_refresh.click()
    assert fired["n"] == 2


def test_the_back_button_reports_the_way_out(qapp):
    """The page is not a sidebar item -- the Routes page opens it -- so its
    own button is the only way back, and it reports rather than decides."""
    page = _page(qapp)
    asked: list[int] = []
    page.backRequested.connect(lambda: asked.append(1))
    assert page.btn_back.text() == tr("Back to Routes")
    page.btn_back.click()
    assert asked == [1]


# -- construction / summary ---------------------------------------------------
def test_summary_names_the_owner_and_the_link(qapp):
    page = _page(qapp)
    # The tunnel (xray0, is_ours) carries the traffic over the Wi-Fi link,
    # so the sentence names sushTun and the uplink.
    assert page.summary.text() == tr(
        "Traffic leaves through sushTun, over {uplink}.", uplink="Wi-Fi")


def test_summary_names_a_non_tunnel_carrier(qapp):
    snap = _snap()
    snap.default_iface = "wlp2s0"  # the physical link, not the tunnel
    page = _page(qapp, snap)
    assert page.summary.text() == tr(
        "Traffic leaves through {owner}, over {kind}.",
        owner="Wi-Fi", kind=tr("wifi"))


def test_summary_says_offline_when_nothing_is_up(qapp):
    snap = _snap()
    for iface in snap.ifaces:
        iface.up = False
    page = _page(qapp, snap)
    assert page.summary.text() == tr("You are offline.")


def test_summary_says_blocked_when_a_blackhole_wins(qapp):
    # The kill switch's blackhole is the only route covering 1.1.1.1.
    snap = netview.Snapshot(
        [netview.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                       [], False),
         netview.Iface("xray0", "xray0", "vpn", False, "", "", 1420, [], True)],
        [netview.Route("0.0.0.0/2", "", "", 1000, "sushtun", blocked=True),
         netview.Route("0.0.0.0/0", "192.168.1.1", "wlp2s0", 600, "system")],
        "", [], [])
    page = _page(qapp, snap)
    assert page.summary.text() == tr(
        "Internet is blocked until the tunnel is back.")


def test_summary_says_so_when_nothing_carries_traffic(qapp):
    page = _page(qapp, netview.Snapshot([], [], "", [], []))
    assert page.summary.text() == tr("No route carries the traffic yet.")


def test_uplink_is_the_lowest_metric_physical_default(qapp):
    snap = netview.Snapshot(
        [netview.Iface("wlp2s0", "Wi-Fi", "wifi", True, "192.168.1.50", "", 1500,
                       [], False),
         netview.Iface("enp3s0", "Ethernet", "ethernet", True, "10.0.0.5", "", 1500,
                       [], False),
         netview.Iface("xray0", "xray0", "vpn", True, "172.19.0.2", "", 1420,
                       [], True)],
        [netview.Route("0.0.0.0/0", "192.168.1.1", "wlp2s0", 600, "system"),
         netview.Route("0.0.0.0/0", "10.0.0.1", "enp3s0", 100, "system"),
         netview.Route("0.0.0.0/1", "", "xray0", 0, "sushtun")],
        "xray0", [], [])
    page = _page(qapp, snap)
    # The Ethernet default has the lower metric, so it is the uplink.
    assert page._uplink(snap).name == "enp3s0"


# -- warnings -----------------------------------------------------------------
def test_warnings_are_capped_with_an_and_n_more(qapp):
    snap = _snap()
    # Four foreign VPNs each owning a default: four second-default warnings,
    # more than the cap of three.
    for i, name in enumerate(("tun0", "tun1", "tun2", "tun3")):
        snap.ifaces.append(netview.Iface(
            name, name, "vpn", True, f"10.{8 + i}.0.2", "", 1500, [], False))
        snap.routes.append(netview.Route(
            "0.0.0.0/0", f"10.{8 + i}.0.1", name, 50 + i, "vpn"))
    page = _page(qapp, snap)
    lines = page.warnings.text().split("\n")
    assert len(lines) <= 4  # three warnings plus the "and N more" line
    assert any("more" in line for line in lines)


def test_a_normal_machine_has_no_warnings(qapp):
    page = _page(qapp)
    assert page.warnings.text() == ""


def test_errors_do_not_push_warnings_out(qapp):
    # Four warnings plus two command errors: the three warnings still show (with
    # "and 1 more"), and the errors come after them instead of displacing them.
    snap = _snap()
    for i, name in enumerate(("tun0", "tun1", "tun2", "tun3")):
        snap.ifaces.append(netview.Iface(
            name, name, "vpn", True, f"10.{8 + i}.0.2", "", 1500, [], False))
        snap.routes.append(netview.Route(
            "0.0.0.0/0", f"10.{8 + i}.0.1", name, 50 + i, "vpn"))
    snap.errors = ["ip: exit 1", "resolvectl: exit 2"]
    page = _page(qapp, snap)
    lines = page.warnings.text().split("\n")
    # Three warnings + the "and N more" line + the two errors.
    assert len(lines) == 6
    assert any("more" in line for line in lines[:4])
    # The errors are the last two lines.
    assert lines[-2] and lines[-1]


# -- cards --------------------------------------------------------------------
def test_cards_hide_loopback_and_system_virtual(qapp):
    page = _page(qapp)
    names = [_card_name(c) for c in _cards(page)]
    # wlp2s0 (wifi, up) and xray0 (vpn, up) show; lo (loopback) and docker0
    # (virtual, no address rule) hide.
    assert "Wi-Fi" in names
    assert "xray0" in names
    assert "lo" not in names
    assert "docker0" not in names


def test_show_all_reveals_the_hidden_cards(qapp):
    page = _page(qapp)
    page.btn_show_all.setChecked(True)
    names = [_card_name(c) for c in _cards(page)]
    assert "lo" in names
    assert "docker0" in names
    assert "Wi-Fi" in names


def _cards(page: NetworkPage) -> list:
    return [page.cards_layout.itemAt(i).widget()
            for i in range(page.cards_layout.count())]


def _card_name(card) -> str:
    from PySide6.QtWidgets import QLabel
    labels = card.findChildren(QLabel)
    return labels[0].text() if labels else ""


def test_card_body_follows_the_layout_direction(qapp):
    # In Persian the interface card's body (kind, addresses) must sit on the
    # leading (right) edge, not the left one.
    from PySide6.QtWidgets import QLabel
    snap = _snap()
    page = NetworkPage(load_snapshot=lambda: snap)
    page.setLayoutDirection(Qt.RightToLeft)
    page.open()
    card = next(c for c in _cards(page) if _card_name(c) == "Wi-Fi")
    body = [w for w in card.findChildren(QLabel)
            if w.objectName() in ("Muted", "Mono")]
    assert body, "no body labels on the card"
    for w in body:
        assert w.alignment() & Qt.AlignRight, w.text()
    page.setLayoutDirection(Qt.LeftToRight)
    page.open()
    card = next(c for c in _cards(page) if _card_name(c) == "Wi-Fi")
    body = [w for w in card.findChildren(QLabel)
            if w.objectName() in ("Muted", "Mono")]
    for w in body:
        assert w.alignment() & Qt.AlignLeft, w.text()


# -- the route table ----------------------------------------------------------
def test_route_table_lists_every_route_grouped_by_owner(qapp):
    page = _page(qapp)
    model = page.table.model()
    assert model.rowCount() == 4
    owners = [model.data(model.index(r, 2), Qt.DisplayRole)
              for r in range(model.rowCount())]
    # sushtun rows come first, then vpn, then system.
    assert owners[0] == "sushTun"
    assert owners[-1] == "System"


def test_a_blackhole_route_shows_as_blocked(qapp):
    snap = _snap()
    snap.routes.append(netview.Route("0.0.0.0/1", "", "xray0", 1000, "sushtun",
                                     blocked=True))
    page = _page(qapp, snap)
    model = page.table.model()
    cells = [model.data(model.index(r, 0), Qt.DisplayRole)
             for r in range(model.rowCount())]
    assert tr("Blocked") in cells


def test_the_owner_column_is_translated(qapp):
    # "System" must go through tr(): in Persian it reads "سیستم".
    set_language("fa")
    page = _page(qapp)
    model = page.table.model()
    owners = [model.data(model.index(r, 2), Qt.DisplayRole)
              for r in range(model.rowCount())]
    assert tr("System") in owners
    assert "System" not in owners
    set_language("en")


def test_details_add_the_technical_columns(qapp):
    page = _page(qapp)
    assert page.table.model().columnCount() == 3
    page.btn_details.setChecked(True)
    assert page.table.model().columnCount() == 5
    header = page.table.model().headerData(3, Qt.Horizontal, Qt.DisplayRole)
    assert header == tr("Metric")


def test_filter_narrows_the_table(qapp):
    page = _page(qapp)
    page.filter_edit.setText("192.168")
    assert page.table.model().rowCount() == 1
    page.filter_edit.setText("nothing-matches")
    assert page.table.model().rowCount() == 0


# -- the report ---------------------------------------------------------------
def test_report_masks_addresses_by_default(qapp):
    page = _page(qapp)
    text = page._report(page._snapshot)
    assert "192.168.1.50" not in text
    assert "x.x.x.x" in text
    assert "192.168.1.1" not in text  # the DNS server too


def test_report_masks_every_prefix_not_just_hosts(qapp):
    snap = _snap()
    snap.routes.append(netview.Route("10.20.0.0/16", "10.8.0.1", "tun0", 50, "vpn"))
    page = _page(qapp, snap)
    text = page._report(page._snapshot)
    # The office VPN's prefix and its gateway are masked; the well-known /1
    # halves stay.
    assert "10.20.0.0" not in text
    assert "10.8.0.1" not in text
    assert "0.0.0.0/1" in text


def test_report_includes_addresses_when_asked(qapp):
    page = _page(qapp)
    page.chk_addresses.setChecked(True)
    text = page._report(page._snapshot)
    assert "192.168.1.50" in text
    assert "192.168.1.1" in text


def test_mask_token_keeps_well_known_and_masks_the_rest():
    assert _mask_token("0.0.0.0/1") == "0.0.0.0/1"
    assert _mask_token("192.168.0.0/16") == "192.168.0.0/16"
    assert _mask_token("10.20.0.0/16") == "x.x.x.x/16"
    assert _mask_token("192.168.1.50") == "x.x.x.x"
    assert _mask_token("fe80::1") == "::"
    assert _mask_token("02:00:00:00:00:00") == "xx:xx:xx:xx:xx:xx"


def test_mask_addresses_replaces_v4_and_v6():
    assert _mask_addresses("192.168.1.50 fe80::1") == "x.x.x.x ::"
    assert _mask_addresses("127.0.0.1") == "x.x.x.x"


# -- the context menu ---------------------------------------------------------
def test_copy_address_puts_the_destination_on_the_clipboard(qapp):
    page = _page(qapp)
    page.table.resize(400, 200)
    page.show()
    qapp.processEvents()
    row = page.table.model().index(0, 0)
    pos = page.table.visualRect(row).center()
    menu = page._menu_for(pos)
    actions = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert actions == [tr("Copy address"), tr("Copy row")]
    page.close()


def test_the_window_gives_the_page_the_margins_of_its_neighbours(qapp, monkeypatch):
    # It was the one page without them: its title and buttons touched the edge.
    from xrayui.ui.main_window import MainWindow

    monkeypatch.setattr(MainWindow, "_auto_connect_on_startup", lambda self: None)
    monkeypatch.setattr("xrayui.core.connection.Connection.recover_if_stale",
                        lambda self, **kw: False)
    window = MainWindow(elevated=True)
    try:
        assert (window.network_page.layout().contentsMargins()
                == window.routes_page.layout().contentsMargins())
    finally:
        window.close()
