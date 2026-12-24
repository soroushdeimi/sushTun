"""Run Python's cyclic garbage collector on the GUI thread only.

A closed dialog is often kept alive by a reference cycle until the collector
finds it. By default the collector runs on whichever thread happens to
allocate, so a worker thread could destroy the dialog's widgets: Qt then locks
its own mutexes against a GUI thread that is waiting for Python, and the app
freezes for good. A timer on the GUI thread does the collecting instead.
"""
from __future__ import annotations

import gc

from PySide6.QtCore import QObject, QTimer

INTERVAL_MS = 2000


def collect_due() -> None:
    """What the automatic collector would do now: the oldest generation that
    is over its threshold, together with the younger ones."""
    counts, limits = gc.get_count(), gc.get_threshold()
    for generation in (2, 1, 0):
        if limits[generation] and counts[generation] > limits[generation]:
            gc.collect(generation)
            return


class GuiCollector(QObject):
    """Takes the collector over for as long as this object lives. Make it on
    the GUI thread, before anything starts a worker."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        gc.disable()
        self._timer = QTimer(self)
        self._timer.setInterval(INTERVAL_MS)
        self._timer.timeout.connect(collect_due)
        self._timer.start()
