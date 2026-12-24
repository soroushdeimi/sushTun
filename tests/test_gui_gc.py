"""The garbage collector runs on the GUI thread, never on a worker."""
from __future__ import annotations

import gc
import os
import threading
import time

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from xrayui.ui import gui_gc  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class _Cycle:
    """Stands in for a closed dialog: only the collector can free it."""

    def __init__(self, freed: list[int]) -> None:
        self.me = self
        self._freed = freed

    def __del__(self) -> None:
        self._freed.append(threading.get_ident())


def _allocate_on_a_worker() -> None:
    def work() -> None:
        kept = [[i] for i in range(50_000)]
        del kept

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()


def test_a_worker_never_frees_a_cycle_and_the_timer_does(qapp, monkeypatch):
    monkeypatch.setattr(gui_gc, "INTERVAL_MS", 10)
    was_on = gc.isenabled()
    freed: list[int] = []
    collector = None
    try:
        gc.enable()
        gc.collect()
        _Cycle(freed)
        _allocate_on_a_worker()
        assert freed and freed[0] != threading.get_ident()  # the hazard itself

        freed.clear()
        collector = gui_gc.GuiCollector()
        _Cycle(freed)
        _allocate_on_a_worker()
        assert freed == []
        deadline = time.monotonic() + 5
        while not freed and time.monotonic() < deadline:
            kept = [[i] for i in range(5_000)]  # the app at work
            qapp.processEvents()
        del kept
        assert freed == [threading.get_ident()]
    finally:
        if collector is not None:
            collector.deleteLater()
        (gc.enable if was_on else gc.disable)()
        gc.collect()


def test_the_app_takes_the_collector_over_before_its_window():
    import inspect

    from xrayui.ui import app

    source = inspect.getsource(app.run)
    assert source.index("GuiCollector(app)") < source.index("MainWindow(")
