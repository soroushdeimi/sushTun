"""Suite-wide guards."""
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _settings_go_to_a_tmp_dir(tmp_path, monkeypatch):
    """No test writes settings.json, profiles/ or state/ into the repo.

    Only the *data* paths are redirected: config_template(), xray_exe(),
    geo_dir(), asset_dir() and font_file() keep pointing at the checkout, so a
    window built by a test still renders the real template. A test that patches
    base_dir() itself gets its own directories too: every path here is
    base_dir() / <name>, and the one exception -- an untouched base_dir(), the
    repo root -- goes to this test's tmp dir instead."""
    from xrayui import paths
    from xrayui.core import settings

    repo = Path(paths.__file__).resolve().parent.parent
    monkeypatch.setattr(settings, "_path", _deferring(repo, tmp_path, "settings.json"))
    for name, child in (("profiles_dir", "profiles"), ("state_dir", "state"),
                        ("runtime_config", "config.runtime.json"),
                        ("log_file", "xray.log")):
        monkeypatch.setattr(paths, name, _deferring(repo, tmp_path, child))


def _deferring(repo: Path, tmp_path, child: str):
    """`paths.<name>` for a data path: base_dir() / child, except when
    base_dir() is the untouched repo root -- then this test's tmp dir, so no
    test ever writes settings.json, profiles/ or state/ into the checkout."""

    def resolve():
        from xrayui import paths

        base = paths.base_dir()
        return (tmp_path if base == repo else base) / child

    return resolve


@pytest.fixture(autouse=True)
def _no_real_network_teardown_at_exit(monkeypatch):
    # Connection() registers an atexit hook that undoes a connection this
    # process made. A test that fakes a successful connect leaves that flag
    # set, and at interpreter exit -- long after its monkeypatches are gone --
    # the hook ran the real teardown on the developer's machine: `ip route del`
    # for the fake server and `resolvectl revert xray0` on a live tunnel.
    from xrayui.core import connection

    monkeypatch.setattr(connection.atexit, "register", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _stop_leaked_log_tailers():
    # Closing a window hides it to the tray (or Dock on macOS) while the app
    # keeps running, so MainWindow.close() in a fixture teardown does not stop
    # its LogTailer thread -- and tests that build a window as a bare local
    # never even close it. A thread still running when its window is garbage
    # collected -- or when the interpreter shuts down -- segfaults
    # intermittently inside QThread teardown. Join stragglers after each test.
    yield
    try:
        from xrayui.ui.log_tailer import LogTailer
    except ImportError:
        return
    LogTailer.stop_all()


@pytest.fixture(autouse=True)
def _collect_garbage_on_the_main_thread():
    # The app does the same (ui/gui_gc.py): a collection that starts on a
    # worker thread can destroy a leftover dialog there and hang the suite.
    import gc

    gc.disable()
    yield
    try:
        from xrayui.ui.gui_gc import collect_due
    except ImportError:
        gc.enable()
        return
    collect_due()


@pytest.fixture(autouse=True)
def _no_real_health_probes(monkeypatch, request):
    # The health tick probes the internet every 20 s. Offscreen tests build
    # windows whose timers outlive them, and a real probe there would reach
    # for the network on a machine that may have none. Answer True instead.
    # A test that cares patches `health.probe` itself; a file marked
    # `real_probe` (test_health.py) is about the probe and keeps the real one.
    from xrayui.core import health

    if request.node.get_closest_marker("real_probe") is not None:
        return
    monkeypatch.setattr(health, "probe", lambda timeout=6.0, opener=None: True)


@pytest.fixture(autouse=True)
def _no_real_update_checks(monkeypatch, request):
    # MainWindow starts a background GitHub update check during UI tests.
    # On Linux CI, late replies reached already-destroyed windows and caused
    # segfaults inside processEvents. Disable real fetches unless explicitly marked.
    from xrayui.core import updates

    if request.node.get_closest_marker("real_update_fetch") is not None:
        return

    def disabled_fetch():
        raise OSError("real update checks are disabled in tests")

    monkeypatch.setattr(updates, "_default_fetch", disabled_fetch)


@pytest.fixture(autouse=True)
def _no_lane_thread_left():
    # A runner nobody stopped goes on working inside the next tests, with
    # their fakes instead of its own.
    import threading

    yield
    left = [t for t in threading.enumerate() if t.name == "lanes" and t.is_alive()]
    assert not left, "this test left a lane runner behind"


@pytest.fixture(autouse=True)
def _no_real_network_reads(monkeypatch, request):
    # The Routes page reads this computer's cards and routes on a worker
    # thread. A read that outlives its test ran `ip` in the middle of the next
    # one, inside that test's fake subprocess.
    from xrayui.core import netview

    if request.module.__name__.rpartition(".")[2] in ("test_netview", "test_lanes_machine"):
        return  # these are about the read itself, and fake its commands
    monkeypatch.setattr(netview, "snapshot", lambda *a, **k: netview.Snapshot(
        ifaces=[], routes=[], default_iface="", warnings=[], errors=[]))


def _flush_qt_widgets() -> None:
    """Destroy every leftover top-level widget now.

    Changing the application's stylesheet re-polishes every widget that still
    exists. A widget an earlier test left to the garbage collector can be half
    destroyed at that moment, and polishing it crashed the interpreter with a
    segfault: rarely, and only in some environments (CI once, locally twice).
    """
    import gc

    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    gc.collect()
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


@pytest.fixture(scope="session")
def flush_widgets():
    """Call before any app-wide setStyleSheet (see _flush_qt_widgets)."""
    return _flush_qt_widgets



# The Windows backend is a platform-flavoured module: importing it as
# xrayui.core._windows_test under a faked sys.platform exercises the real
# netsh/PowerShell orchestration on any CI machine.
@pytest.fixture
def win_net(monkeypatch):
    import importlib.util
    import sys

    from xrayui.core import network

    spec = importlib.util.spec_from_file_location("xrayui.core._windows_test", network.__file__)
    module = importlib.util.module_from_spec(spec)
    with monkeypatch.context() as patch:
        patch.setattr(sys, "platform", "win32")
        spec.loader.exec_module(module)

    def unexpected(*args, **kwargs):
        pytest.fail(f"unmocked Windows command: {args}")

    monkeypatch.setattr(module.proc, "run", unexpected)
    monkeypatch.setattr(module.proc, "powershell", unexpected)
    monkeypatch.setattr(module.proc, "ps_lines", unexpected)
    return module


@pytest.fixture(autouse=True)
def _no_first_minute_checks(monkeypatch):
    # A window an earlier test left behind ran them a minute later, inside
    # another test, and saved its own old settings over that test's file. Only
    # a machine slow enough to take a minute ever saw it.
    try:
        from xrayui.ui import main_window
    except ImportError:
        return
    monkeypatch.setattr(main_window, "FIRST_CHECK_MS", 24 * 60 * 60 * 1000)


def pytest_sessionfinish():
    # Windows the tests left behind are otherwise destroyed by PySide at
    # interpreter exit in no particular order, a child before its parent,
    # which sometimes crashed the run after every test had passed.
    try:
        import shiboken6
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    if not isinstance(QApplication.instance(), QApplication):
        return
    for widget in QApplication.topLevelWidgets():
        if shiboken6.isValid(widget) and widget.parent() is None:
            shiboken6.delete(widget)
