"""The one screen that asks "why is nothing working" and answers it.

Three choices, a live list of the checks, then one sentence and one button.
The check runs off the UI thread; closing the dialog cancels it.
"""
from __future__ import annotations

import functools
import threading

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..core import doctor
from ..i18n import tr
from .help import set_help
from .theme import ERR, MUTED, OK
from .workers import Worker

_NOTHING = "nothing_opens"
_ONE_SITE = "one_site"
_SLOW = "slow"

_MARKS = {"running": "…", "ok": "✓", "bad": "✗", "unknown": "?", "": "•"}
_MARK_COLOURS = {"ok": OK, "bad": ERR}

_RLM = "\u200f"


class DoctorDialog(QDialog):
    """Ask, check, answer. `run_fn(site, on_step, cancel)` -> (Facts, Finding).

    Emits `actionRequested(action, site)` for the answer's button; site is ""
    when the question was not about one site.
    """

    actionRequested = Signal(str, str)
    _stepped = Signal(str, str)  # queues a step from the worker to the UI thread

    def __init__(self, run_fn=None, parent=None,
                 context: doctor.Context | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Why is nothing working?"))
        self.setMinimumWidth(440)
        self._run_fn = run_fn or functools.partial(doctor.check,
                                                   context or doctor.Context())
        self._cancel = threading.Event()
        self._worker = None
        self._site = ""
        self._rows: dict[str, QLabel] = {}
        self._stepped.connect(self._step_on_ui)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 14)
        outer.setSpacing(10)

        self.question = QLabel(tr("What is wrong?"))
        self.question.setObjectName("H1")
        self.question.setWordWrap(True)
        outer.addWidget(self.question)

        self.choices = QFrame()
        choices_box = QVBoxLayout(self.choices)
        choices_box.setContentsMargins(0, 0, 0, 0)
        choices_box.setSpacing(8)
        self.btn_nothing = self._choice(
            choices_box, tr("Nothing opens"), _NOTHING,
            tr("Checks the network, the tunnel and your server, one by one, "
               "and says where it stops."),
            tr("Open this when a page you know works stays empty."))
        self.btn_one_site = self._choice(
            choices_box, tr("One site does not open"), _ONE_SITE,
            tr("Checks that one site, and whether your routing sends it "
               "somewhere it should not."),
            tr("Name the site that stays empty; the rest are not asked about."))
        self.btn_slow = self._choice(
            choices_box, tr("It is slow"), _SLOW,
            tr("Runs the speed test on your servers, so you can see which "
               "one is quick right now."),
            tr("Use this when pages open but take their time."))
        outer.addWidget(self.choices)

        self.site_label = QLabel(tr("Which site?"))
        self.site_label.setWordWrap(True)
        set_help(self.site_label,
                 tr("The address of the site that does not open. A pasted "
                    "link keeps its address."),
                 tr("Paste the whole link; the rest of it is dropped."))
        outer.addWidget(self.site_label)
        self.site_edit = QLineEdit()
        self.site_edit.setLayoutDirection(Qt.LeftToRight)
        self.site_edit.setPlaceholderText("example.com")
        set_help(self.site_edit,
                 tr("The site to check. Leave it empty to check the whole "
                    "connection instead."),
                 tr("Type the address exactly as you type it in the browser."))
        outer.addWidget(self.site_edit)

        self.steps = QFrame()
        self.steps.setObjectName("Muted")
        self._steps_box = QVBoxLayout(self.steps)
        self._steps_box.setContentsMargins(0, 0, 0, 0)
        self._steps_box.setSpacing(2)
        outer.addWidget(self.steps)

        self.answer = QLabel("")
        self.answer.setWordWrap(True)
        outer.addWidget(self.answer)
        outer.addStretch(1)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.btn_cancel = QPushButton(tr("Cancel"))
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)
        row.addWidget(self.btn_cancel)
        # Enter in the site field presses this one: it is the default button.
        self.btn_check = QPushButton(tr("Check this site"))
        self.btn_check.setObjectName("Primary")
        self.btn_check.clicked.connect(self._check_site)
        row.addWidget(self.btn_check)
        self.btn_action = QPushButton("")
        self.btn_action.setObjectName("Primary")
        self.btn_action.clicked.connect(self._act)
        row.addWidget(self.btn_action)
        outer.addLayout(row)

        for widget in (self.site_label, self.site_edit, self.btn_check, self.steps,
                       self.answer, self.btn_action, self.btn_cancel):
            widget.setVisible(False)

    def _choice(self, box: QVBoxLayout, text: str, kind: str,
                what: str, example: str) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.setAccessibleName(text)
        set_help(button, what, example)
        button.clicked.connect(lambda _checked=False: self._choose(kind))
        box.addWidget(button)
        return button

    def _choose(self, kind: str) -> None:
        """A starting choice; "slow" needs no check, only the speed test."""
        if kind == _SLOW:
            self.actionRequested.emit("speed_test", "")
        elif kind == _ONE_SITE:
            self.choices.setVisible(False)
            for widget in (self.site_label, self.site_edit, self.btn_check):
                widget.setVisible(True)
            self.btn_check.setDefault(True)
            self.site_edit.setFocus()
        else:
            self._start_run("")

    def _check_site(self) -> None:
        text = self.site_edit.text().strip()
        host = doctor.site_host(text)
        if text and not host:
            self._say(tr("That is not a site address."))
            return
        self._start_run(host)

    def _start_run(self, site: str) -> None:
        self._site = site
        self._cancel = cancel = threading.Event()
        self._clear_steps()
        for widget in (self.choices, self.site_label, self.site_edit,
                       self.btn_check, self.btn_action):
            widget.setVisible(False)
        self.steps.setVisible(True)
        self.btn_cancel.setVisible(True)
        self._say(tr("Checking…"))
        run_fn = self._run_fn

        def work():
            return run_fn(site, self._on_step, cancel)

        worker = Worker(work)
        worker.signals.finished.connect(lambda r: self._done(cancel, r))
        worker.signals.error.connect(lambda _e: self._done(cancel, None))
        self._worker = worker  # held until the result lands; see workers.py
        QThreadPool.globalInstance().start(worker)

    def _say(self, text: str) -> None:
        self.answer.setText(self._directed(text))
        self.answer.setVisible(True)

    def _directed(self, text: str) -> str:
        """A line that starts with a Latin word must still read right to left."""
        return _RLM + text if self.layoutDirection() == Qt.RightToLeft else text

    def _clear_steps(self) -> None:
        for row in self._rows.values():
            self._steps_box.removeWidget(row)
            row.hide()
            row.deleteLater()
        self._rows = {}

    def _on_step(self, label: str, mark: str) -> None:
        """Called on the worker thread; widgets are only touched by the signal."""
        try:
            self._stepped.emit(label, mark)
        except RuntimeError:
            pass  # the dialog was destroyed while the check was running

    def _step_on_ui(self, label: str, mark: str) -> None:
        if self._cancel.is_set():
            return
        row = self._rows.get(label)
        if row is None:
            row = self._rows[label] = QLabel()
            self._steps_box.addWidget(row)
        row.setText(self._directed(f"{_MARKS[mark]}  {tr(label)}"))
        row.setStyleSheet(f"color: {_MARK_COLOURS.get(mark, MUTED)};")

    def _done(self, cancel: threading.Event, result) -> None:
        if cancel.is_set():
            return
        self._worker = None
        self.btn_cancel.setVisible(False)
        if result is None:
            self._say(tr("Could not check. Try again."))
            self._offer("retry")
            return
        _facts, finding = result
        self._say(_finding_text(finding))
        if finding.action != "none":
            self._offer(finding.action)

    def _offer(self, action: str) -> None:
        self.btn_action.setText(_action_text(action))
        self.btn_action.setProperty("action", action)
        self.btn_action.setVisible(True)
        self.btn_action.setDefault(True)

    def _act(self) -> None:
        action = self.btn_action.property("action")
        if action == "retry":
            self._start_run(self._site)
        else:
            self.actionRequested.emit(action, self._site)

    def done(self, result: int) -> None:
        # Cancel, Escape and the close button all end here: nothing fires after.
        self._cancel.set()
        super().done(result)


def _finding_text(finding: doctor.Finding) -> str:
    return tr(_SENTENCES.get(finding.code, _FALLBACK))


def _action_text(action: str) -> str:
    return tr(_ACTION_LABELS.get(action, action))


_SENTENCES = {
    "NO_NETWORK": "This computer is not connected to any network. "
                  "Check the Wi-Fi or the cable.",
    "GUARD_HOLDS": "The kill switch is blocking the internet with no tunnel up.",
    "NOT_CONNECTED": "sushTun is not connected.",
    "CORE_DEAD": "The tunnel stopped running.",
    "SUB_ENDED": "Your subscription has expired or its data is used up.",
    "CLOCK_WRONG": "Your clock is wrong, so secure connections fail. "
                   "Set the date and time, then try again.",
    "SERVER_DOWN": "Your server does not answer, but the internet does.",
    "NO_INTERNET": "Your network has no internet right now. "
                   "Check your router or your internet provider.",
    "SERVER_OR_INTERNET": "Neither your server nor the internet answered.",
    "TUNNEL_DEAD": "Your server answers, but the tunnel carries nothing.",
    "DNS_BAD": "Site names cannot be looked up right now.",
    "SITE_BLOCKED": "Your own routing rules block that site.",
    "SITE_DIRECT": "That site is set to go direct, without the tunnel.",
    "SITE_REFUSES": "That site refuses this server; another one may open it.",
    "SITE_OK": "That site opens and everything else is fine.",
    "ALL_OK": "Everything measured is fine.",
    "CANNOT_TELL": "I could not check everything, so I can't say what is wrong. "
                   "Try again in a moment.",
}
_FALLBACK = "Something is wrong; here is what to do about it."

_ACTION_LABELS = {
    "connect": "Connect",
    "reconnect": "Reconnect",
    "switch_server": "Try another server",
    "try_other_server": "Try another server",
    "open_subscription": "Open subscriptions",
    "open_routes": "Open routes",
    "send_through_tunnel": "Send it through the tunnel",
    "speed_test": "Run the speed test",
    "retry": "Try again",
}
