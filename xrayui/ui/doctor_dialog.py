"""The one screen that asks "why is nothing working" and answers it.

Three plain questions to start with -- nothing opens, one site does not open,
it is slow -- then a live list of the checks with a mark each, and at the end
one sentence and one button. The check runs off the UI thread; closing the
dialog cancels it and nothing fires afterwards.

`run_fn(site, on_step, cancel)` is core.doctor.run by default, so a test (or
a later caller) can hand it fakes. It returns (Facts, Finding); the dialog
turns the Finding into the sentence and the button.
"""
from __future__ import annotations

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

# What the three starting buttons mean, as the action they emit: the first
# two run the check, the third goes straight to the speed test.
_SOMETHING_OFF = "nothing_opens"
_ONE_SITE = "one_site"
_SLOW = "slow"

# The mark of a finished step, as the list shows it.
_MARKS = {"running": "…", "ok": "✓", "bad": "✗", "unknown": "?"}
_MARK_COLOURS = {"running": MUTED, "ok": OK, "bad": ERR, "unknown": MUTED}


class DoctorDialog(QDialog):
    """Ask, check, answer. `run_fn(site, on_step, cancel)` -> (Facts, Finding).

    Emits `actionRequested(action, site)` when the answer has a button: the
    action is the Finding's action, the site the address that was asked about
    ("" when the question was not about one site).
    """

    actionRequested = Signal(str, str)
    # core.doctor.run reports each step from the worker thread; the dialog
    # owns the labels, so the report is queued onto the UI thread.
    _stepped = Signal(str, str)

    def __init__(self, run_fn=None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Why is nothing working?"))
        self.resize(440, 420)
        self._run_fn = run_fn or doctor.run
        self._cancel = threading.Event()
        self._worker = None
        self._site = ""
        self._closing = False
        self._stepped.connect(self._step_on_ui)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 14)
        outer.setSpacing(10)

        self.question = QLabel(tr("What is wrong?"))
        self.question.setObjectName("H1")
        self.question.setWordWrap(True)
        outer.addWidget(self.question)

        # -- the three starting choices -----------------------------------
        self.choices = QFrame()
        choices_box = QVBoxLayout(self.choices)
        choices_box.setContentsMargins(0, 0, 0, 0)
        choices_box.setSpacing(8)
        self.btn_nothing = self._choice(
            choices_box, tr("Nothing opens"), _SOMETHING_OFF,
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

        # -- the site field, shown only for "one site" --------------------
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
        self.site_label.setVisible(False)
        self.site_edit.setVisible(False)

        # -- the live step list and the answer ----------------------------
        self.steps = QFrame()
        self.steps.setObjectName("Muted")
        self._steps_box = QVBoxLayout(self.steps)
        self._steps_box.setContentsMargins(0, 0, 0, 0)
        self._steps_box.setSpacing(2)
        self._step_rows: list[tuple[QLabel, QLabel]] = []
        outer.addWidget(self.steps)
        self.steps.setVisible(False)

        self.answer = QLabel("")
        self.answer.setObjectName("Muted")
        self.answer.setWordWrap(True)
        outer.addWidget(self.answer)

        # -- the buttons ---------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.btn_cancel = QPushButton(tr("Cancel"))
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self._cancel_run)
        row.addWidget(self.btn_cancel)
        self.btn_action = QPushButton("")
        self.btn_action.setObjectName("Primary")
        self.btn_action.setVisible(False)
        self.btn_action.clicked.connect(self._act)
        row.addWidget(self.btn_action)
        outer.addLayout(row)

        # Only the action button may be default, and it is hidden until
        # there is an answer: Enter must never press Cancel by accident.
        self.btn_action.setDefault(True)
        self._show_choices()

    # -- construction helpers ---------------------------------------------
    def _choice(self, box: QVBoxLayout, text: str, kind: str,
                what: str, example: str) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("kind", kind)
        button.setAccessibleName(text)
        set_help(button, what, example)
        button.clicked.connect(lambda _checked=False, k=kind: self._choose(k))
        box.addWidget(button)
        return button

    # -- the three states ---------------------------------------------------
    def _show_choices(self) -> None:
        self.choices.setVisible(True)
        self.steps.setVisible(False)
        self.answer.setText("")
        self.btn_action.setVisible(False)
        self.btn_cancel.setVisible(False)
        self._clear_steps()

    def _choose(self, kind: str) -> None:
        """A starting choice: run the check, or go straight to the test.

        "It is slow" needs no check: the speed test is the answer, so it is
        emitted at once and the dialog stays as it is for the caller to act
        on. The other two hide the choices and start the run.
        """
        if kind == _SLOW:
            self.actionRequested.emit("speed_test", "")
            return
        if kind == _ONE_SITE and not self.site_edit.isVisible():
            # First press: ask for the address, and read it when it is typed.
            self.choices.setVisible(False)
            self.site_label.setVisible(True)
            self.site_edit.setVisible(True)
            self.site_edit.setFocus()
            return
        self._site = self.site_edit.text().strip() if kind == _ONE_SITE else ""
        self.choices.setVisible(False)
        self.site_label.setVisible(False)
        self.site_edit.setVisible(False)
        self.steps.setVisible(True)
        self.btn_cancel.setVisible(True)
        self._start_run()

    def _start_run(self) -> None:
        self._cancel.clear()
        self.answer.setText(tr("Checking…"))
        cancel = self._cancel
        run_fn = self._run_fn

        def work():
            return run_fn(self._site, self._on_step, cancel)

        worker = Worker(work)
        worker.signals.finished.connect(lambda r: self._done(result=r))
        worker.signals.error.connect(lambda e: self._done(error=e))
        self._worker = worker  # held until the result lands; see workers.py
        QThreadPool.globalInstance().start(worker)

    # -- the step list ------------------------------------------------------
    def _clear_steps(self) -> None:
        while self._steps_box.count():
            item = self._steps_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._step_rows = []

    def _on_step(self, label: str, mark: str) -> None:
        """One step started or finished.

        This runs on the worker thread (core.doctor.run calls it there), and
        the labels it makes must be created on the UI thread -- a QLabel made
        on the pool's thread cannot be reparented into the dialog later. The
        signal is a queued connection, so the work lands on the UI thread.
        """
        self._stepped.emit(label, mark)

    def _step_on_ui(self, label: str, mark: str) -> None:
        row = self._step_rows
        if mark == "running":
            text = QLabel(f"{_MARKS['running']}  {label}")
            text.setStyleSheet(f"color: {MUTED};")
            self._steps_box.addWidget(text)
            row.append((text, None))
            return
        for index in range(len(row) - 1, -1, -1):
            label_widget, _ = row[index]
            if label_widget.text().endswith(label):
                label_widget.setText(f"{_MARKS.get(mark, '?')}  {label}")
                label_widget.setStyleSheet(
                    f"color: {_MARK_COLOURS.get(mark, MUTED)};")
                row[index] = (label_widget, mark)
                break

    # -- the answer ---------------------------------------------------------
    def _done(self, result=None, error=None) -> None:
        if self._closing:
            return
        self._worker = None
        self.btn_cancel.setVisible(False)
        if error is not None or result is None:
            self.answer.setText(tr("Could not check. Try again."))
            self.btn_action.setText(tr("Try again"))
            self.btn_action.setProperty("action", "retry")
            self.btn_action.setVisible(True)
            return
        _facts, finding = result
        self.answer.setText(_finding_text(finding))
        if finding.action == "none":
            self.btn_action.setVisible(False)
            return
        self.btn_action.setText(_action_text(finding.action))
        self.btn_action.setProperty("action", finding.action)
        self.btn_action.setVisible(True)

    def _act(self) -> None:
        action = self.btn_action.property("action") or ""
        self.actionRequested.emit(action, self._site)

    def _cancel_run(self) -> None:
        self._cancel.set()
        self._closing = True
        self.reject()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        # Closing the dialog cancels: nothing fires after this.
        self._cancel.set()
        self._closing = True
        super().closeEvent(event)


def _finding_text(finding: doctor.Finding) -> str:
    """One plain sentence per finding; the dialog's own words, translated."""
    return tr(_SENTENCES.get(finding.code, _FALLBACK), action=finding.action)


def _action_text(action: str) -> str:
    return tr(_ACTION_LABELS.get(action, action))


_SENTENCES = {
    "NO_NETWORK": "This computer has no network route at all.",
    "GUARD_HOLDS": "The kill switch is blocking the internet with no tunnel up.",
    "NOT_CONNECTED": "sushTun is not connected.",
    "CORE_DEAD": "The tunnel process is not running.",
    "SUB_ENDED": "Your subscription has expired or its data is used up.",
    "CLOCK_WRONG": "Your clock is off, so the secure connections fail.",
    "SERVER_DOWN": "Your server does not answer, but the internet does.",
    "NO_INTERNET": "There is no internet on this computer.",
    "SERVER_OR_INTERNET": "Neither your server nor the internet answered.",
    "TUNNEL_DEAD": "Your server answers, but the tunnel carries nothing.",
    "DNS_BAD": "Names are not being looked up: your DNS is the problem.",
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
    "none": "Done",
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
