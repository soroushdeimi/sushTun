"""The screen that answers "why am I slow?".

It asks first, then measures with 1, 4 and 16 connections off the UI thread,
and ends with one sentence and one button. It never says who limits the speed
and shows only numbers that were measured.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from ..core import speedcap
from ..i18n import ltr, tr
from .theme import ACCENT, SUNKEN
from .workers import Worker

# A measured count this close to the best speed is good enough.
_NEAR_BEST = 0.8


def fix_count(steps, current: int) -> int:
    """The smallest measured count within 80% of the best speed, never below
    `current`. O(steps)."""
    usable = [s for s in steps if speedcap._usable(s)]
    best = max(s.mbps for s in usable)
    return max(current, min(s.connections for s in usable
                            if s.mbps >= _NEAR_BEST * best))


class SpeedDialog(QDialog):
    """Ask, measure, answer. `run(on_step, cancel)` -> speedcap.Report.

    The window answers `fixRequested` and `undoRequested`; it reports a fix
    back through `fix_result(ok)`.
    """

    fixRequested = Signal(int)
    undoRequested = Signal()
    testServersRequested = Signal()
    measured = Signal(str)  # one line for the log: the verdict and the figures
    # A step lands on the worker thread; the bars are filled on the UI thread.
    _stepped = Signal(object)

    def __init__(self, parent=None, *, is_xhttp: bool, connections: int,
                 server_name: str, connected: bool, run=speedcap.run) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Why am I slow?"))
        self.setFixedWidth(460)
        self._is_xhttp = is_xhttp
        self._connections = connections
        self._connected = connected
        self._run = run
        self._cancel = threading.Event()
        self._worker = None
        self.measuring = False
        self._wanted = 0  # the count "Fix it" asks for
        self._action = ""
        self._stepped.connect(self._fill_step)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 16)
        outer.setSpacing(14)

        title = QLabel(tr("Why am I slow?"))
        title.setObjectName("H1")
        outer.addWidget(title)

        mb = speedcap.MAX_BYTES // 1_000_000
        if connected:
            # The isolate keeps a name in the other script from reordering.
            intro = tr("Measuring your speed through {server} takes about "
                       "20 seconds and uses up to {mb} MB.",
                       server=f"\u2068{server_name}\u2069", mb=mb)
        else:
            intro = tr("You are not connected, so this measures your plain "
                       "internet without the tunnel; it takes about 20 seconds "
                       "and uses up to {mb} MB.", mb=mb)
        self.message = QLabel(intro)
        self.message.setWordWrap(True)
        outer.addWidget(self.message)

        self.bars_frame = QFrame()
        grid = QGridLayout(self.bars_frame)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.names: list[QLabel] = []
        self.bars: list[QProgressBar] = []
        self.rates: list[QLabel] = []
        for row, count in enumerate(speedcap.STEPS):
            name = QLabel(tr("One download alone") if count == 1
                          else tr("{n} downloads at once", n=count))
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setStyleSheet(
                f"QProgressBar {{ background: {SUNKEN}; border: none; "
                f"border-radius: 4px; }}"
                f"QProgressBar::chunk {{ background: {ACCENT}; "
                f"border-radius: 4px; }}")
            rate = QLabel()
            rate.setMinimumWidth(90)
            grid.addWidget(name, row, 0)
            grid.addWidget(bar, row, 1)
            grid.addWidget(rate, row, 2)
            self.names.append(name)
            self.bars.append(bar)
            self.rates.append(rate)
        grid.setColumnStretch(1, 1)
        self.bars_frame.hide()
        outer.addWidget(self.bars_frame)
        self._mbps: dict[int, float] = {}

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.btn_later = self._button(row, tr("Not now"), self.reject)
        self.btn_start = self._button(row, tr("Start"), self._start)
        self.btn_cancel = self._button(row, tr("Cancel"), self.reject)
        # Enter must not cancel a run by accident.
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.hide()
        self.btn_action = self._button(row, "", self._act)
        self.btn_action.hide()
        self.btn_start.setObjectName("Primary")
        self.btn_action.setObjectName("Primary")
        self.btn_start.setDefault(True)
        outer.addLayout(row)
        self._fit()

    def _fit(self) -> None:
        """Size to the wrapped text, which changes with each state."""
        self.resize(460, self.layout().totalHeightForWidth(460))

    def _button(self, row: QHBoxLayout, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.clicked.connect(lambda _checked=False: slot())
        row.addWidget(button)
        return button

    # -- the run ----------------------------------------------------------
    def _start(self) -> None:
        cancel = self._cancel = threading.Event()
        run = self._run

        def on_step(step) -> None:
            if not cancel.is_set():
                try:
                    self._stepped.emit(step)
                except RuntimeError:
                    pass  # the dialog is already destroyed

        self.measuring = True
        self.message.setText(tr("Measuring…"))
        for button in (self.btn_start, self.btn_later, self.btn_action):
            button.hide()
        self.btn_cancel.show()
        self.bars_frame.show()
        self._mbps.clear()
        for bar, rate in zip(self.bars, self.rates, strict=True):
            bar.setRange(0, 1000)
            bar.setValue(0)
            rate.setText("")
        self.bars[0].setRange(0, 0)  # busy
        self._fit()

        self._worker = Worker(run, on_step, cancel)
        self._worker.signals.finished.connect(self._done)
        self._worker.signals.error.connect(self._failed)
        QThreadPool.globalInstance().start(self._worker)

    @Slot(object)
    def _fill_step(self, step) -> None:
        if self._cancel.is_set():
            return
        index = speedcap.STEPS.index(step.connections)
        self.bars[index].setRange(0, 1000)
        if step.bytes:
            self._mbps[index] = step.mbps
            self.rates[index].setText(_rate(step.mbps))
        else:
            self.rates[index].setText("—")
        best = max(self._mbps.values(), default=0)
        for i, mbps in self._mbps.items():
            self.bars[i].setValue(round(1000 * mbps / best) if best else 0)
        if index + 1 < len(self.bars):
            self.bars[index + 1].setRange(0, 0)

    # -- the answer -------------------------------------------------------
    @Slot(object)
    def _done(self, report) -> None:
        if self._cancel.is_set():
            return
        self._settle()
        self.measured.emit(_log_line(report))
        if report.error or not any(s.bytes for s in report.steps):
            self._answer(tr("The test file did not open, so nothing could be "
                            "measured. If pages open for you, try again in a "
                            "minute."), tr("Try again"), "retry")
        elif report.verdict == speedcap.MIXED:
            usable = [s for s in report.steps if speedcap._usable(s)]
            self._answer(
                tr("One download gets {one}, many together get {many}. More at "
                   "once helps a little; the rest is the limit of this server "
                   "or your internet.", one=_rate(usable[0].mbps),
                   many=_rate(max(s.mbps for s in usable))),
                tr("Test my other servers"), "test")
        elif report.verdict == speedcap.UNKNOWN:
            self._unclear()
        elif report.verdict == speedcap.LINE:
            best = max(s.mbps for s in report.steps if speedcap._usable(s))
            if self._connected:
                text = tr("This server or your internet gives no more than "
                          "{speed} right now.", speed=_rate(best))
            else:
                text = tr("Your internet gives no more than {speed} right now, "
                          "measured without the tunnel.", speed=_rate(best))
            self._answer(text, tr("Test my other servers"), "test")
        else:
            self._per_connection(report.steps)

    @Slot(str)
    def _failed(self, error: str) -> None:
        if self._cancel.is_set():
            return
        self._settle()
        self.measured.emit(f"Speed check failed: {error}")
        self._unclear()

    def _per_connection(self, steps) -> None:
        usable = [s for s in steps if speedcap._usable(s)]
        one = _rate(usable[0].mbps)
        best = _rate(max(s.mbps for s in usable))
        if self._connected:
            # Where the limit sits is not known, only that it is per connection.
            text = tr("Your internet is fine: it reaches {best}. But something "
                      "between you and this server holds every single download "
                      "to about {one}.", best=best, one=one)
        else:
            text = tr("Your internet reaches {best}, but every single download "
                      "is held to about {one}.", best=best, one=one)
        if self._connected and self._is_xhttp:
            self._wanted = fix_count(steps, self._connections)
            if self._wanted > self._connections:
                text += "\n\n" + tr(
                    "“Fix it” lets this server use {n} connections at once. "
                    "sushTun reconnects by itself.", n=self._wanted)
                self._answer(text, tr("Fix it"), "fix")
                return
        if self._connected:
            text += "\n\n" + tr("What helps: another server. For big files, a "
                                "download manager that uses several connections.")
        else:
            text += "\n\n" + tr("This was your plain internet, without the "
                                "tunnel.")
        self._answer(text, tr("Test my other servers"), "test")

    def _unclear(self) -> None:
        self._answer(tr("I could not tell what is slowing you down."),
                     tr("Try again"), "retry")

    def _settle(self) -> None:
        """The run is over: stop the busy bars and mark the steps not run."""
        self.measuring = False
        self.btn_cancel.hide()
        for bar, rate in zip(self.bars, self.rates, strict=True):
            bar.setRange(0, 1000)
            if not rate.text():
                rate.setText("—")

    def _answer(self, text: str, button: str, action: str) -> None:
        self._action = action
        self.message.setText(text)
        self.btn_action.setText(button)
        self.btn_action.setEnabled(True)
        self.btn_action.show()
        self.btn_action.setDefault(True)
        self.btn_action.setFocus(Qt.OtherFocusReason)
        self._fit()

    def _act(self) -> None:
        if self._action == "retry":
            self._start()
        elif self._action == "fix":
            self.btn_action.setEnabled(False)  # until fix_result
            self.fixRequested.emit(self._wanted)
        elif self._action == "undo":
            self.undoRequested.emit()
            self.accept()
        else:
            self.testServersRequested.emit()
            self.accept()

    @Slot(bool)
    def fix_result(self, ok: bool) -> None:
        """The window's report on `fixRequested`."""
        if self._cancel.is_set() or self._action != "fix":
            return
        if ok:
            self._answer(tr("Changed. Reconnecting so it takes effect."),
                         tr("Undo"), "undo")
        else:
            self._answer(tr("The setting could not be changed."),
                         tr("Try again"), "fix")

    def done(self, result: int) -> None:
        # Cancel, Esc and the close button all end here.
        self._cancel.set()
        self.measuring = False
        super().done(result)


def _log_line(report) -> str:
    figures = ", ".join(f"{s.connections}x: {s.mbps:.1f} Mbit/s ({s.failed} failed)"
                        for s in report.steps)
    return f"Speed check: {report.error or report.verdict}; {figures or 'no figures'}"


def _rate(mbps: float) -> str:
    return ltr(f"{mbps:.0f} Mbit/s" if mbps >= 10 else f"{mbps:.1f} Mbit/s")
