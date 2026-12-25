"""The "Why am I slow?" dialog, driven with a fake speed run."""
from __future__ import annotations

import os
import re
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QThreadPool  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from xrayui import i18n  # noqa: E402
from xrayui.core import speedcap  # noqa: E402
from xrayui.ui.speed_dialog import SpeedDialog, fix_count  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=["en", "fa"])
def lang(request):
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language("en")


def steps(*rates):
    return tuple(speedcap.Step(n, int(rate * 625_000), 5.0, rate, 0)
                 for n, rate in zip(speedcap.STEPS, rates, strict=False))


def report(*rates, error=""):
    got = steps(*rates)
    return speedcap.Report(got, speedcap.verdict(got), error)


class Fake:
    """A speed run that returns `result` at once and counts its calls."""

    def __init__(self, result):
        self.result = result
        self.calls = 0

    def __call__(self, on_step, cancel):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        for step in self.result.steps:
            on_step(step)
        return self.result


def make(run, **kwargs):
    args = dict(is_xhttp=True, connections=0, server_name="Berlin",
                connected=True)
    args.update(kwargs)
    dialog = SpeedDialog(None, run=run, **args)
    dialog.seen = []
    dialog.fixRequested.connect(lambda n: dialog.seen.append(("fix", n)))
    dialog.undoRequested.connect(lambda: dialog.seen.append("undo"))
    dialog.testServersRequested.connect(lambda: dialog.seen.append("test"))
    dialog.show()
    return dialog


def settle(qapp):
    assert QThreadPool.globalInstance().waitForDone(2000)
    qapp.processEvents()
    qapp.processEvents()


def answered(qapp, result, **kwargs):
    dialog = make(Fake(result), **kwargs)
    dialog.btn_start.click()
    settle(qapp)
    return dialog


def buttons(dialog):
    return [b for b in dialog.findChildren(QPushButton) if b.isVisible()]


def assert_language(dialog, lang):
    texts = [dialog.windowTitle(), dialog.message.text(),
             *(b.text() for b in buttons(dialog)),
             *(label.text() for label in dialog.names if label.isVisible())]
    for text in texts:
        # Isolated runs (server names, speeds) and units stay Latin.
        bare = re.sub("\u2068.*?\u2069|\u2066.*?\u2069|MB", "", text)
        assert bool(re.search("[A-Za-z]", bare)) == (lang == "en"), text


def test_nothing_runs_before_start(qapp, lang):
    run = Fake(report(4, 16, 40))
    dialog = make(run)
    settle(qapp)
    assert run.calls == 0
    assert str(speedcap.MAX_BYTES // 1_000_000) in dialog.message.text()
    assert [b.isDefault() for b in buttons(dialog)] == [False, True]
    assert_language(dialog, lang)
    dialog.btn_later.click()
    settle(qapp)
    assert run.calls == 0 and not dialog.isVisible()


def test_disconnected_intro_says_plain_internet(qapp, lang):
    dialog = make(Fake(report(4)), connected=False)
    assert "150" in dialog.message.text()
    assert "Berlin" not in dialog.message.text()
    assert_language(dialog, lang)


@pytest.mark.parametrize("rates, action", [
    ((4, 16, 40), "Fix it"),
    ((40, 41, 42), "Test my other servers"),
    ((10, 18, 20), "Test my other servers"),  # mixed
    ((4,), "Try again"),             # unknown
])
def test_each_verdict_has_one_button(qapp, lang, rates, action):
    dialog = answered(qapp, report(*rates))
    assert [b.text() for b in buttons(dialog)] == [i18n.tr(action)]
    assert_language(dialog, lang)


@pytest.mark.parametrize("result, says", [
    (RuntimeError("boom"), "I could not tell what is slowing you down."),
    (report(error="no candidate URL answered"),
     "The test file did not open, so nothing could be measured. If pages open "
     "for you, try again in a minute.")])
def test_error_says_what_is_missing(qapp, lang, result, says):
    dialog = answered(qapp, result)
    assert dialog.message.text() == i18n.tr(says)
    assert [r.text() for r in dialog.rates] == ["—"] * 3
    assert all(bar.maximum() == 1000 for bar in dialog.bars)
    assert_language(dialog, lang)


@pytest.mark.parametrize("connected", [True, False])
def test_line_shows_the_best_measured_speed(qapp, lang, connected):
    dialog = answered(qapp, report(40, 41, 42.4), connected=connected)
    assert "42 Mbit/s" in dialog.message.text()
    assert_language(dialog, lang)
    dialog.btn_action.click()
    assert dialog.seen == ["test"]


@pytest.mark.parametrize("kwargs", [
    dict(is_xhttp=False), dict(connected=False), dict(connections=16),
    dict(connections=32)])
def test_no_fix_when_it_cannot_help(qapp, lang, kwargs):
    dialog = answered(qapp, report(4, 16, 40), **kwargs)
    assert dialog.btn_action.text() == i18n.tr("Test my other servers")
    assert_language(dialog, lang)
    dialog.btn_action.click()
    assert dialog.seen == ["test"]


@pytest.mark.parametrize("rates, current, expected", [
    ((4, 32, 40), 0, 4),       # exactly 80% counts
    ((4, 31.9, 40), 0, 16),
    ((4, 40, 30), 0, 4),       # the best is not the last step
    ((4, 40, 30), 8, 8),       # never lower than the setting
])
def test_fix_count(rates, current, expected):
    assert fix_count(steps(*rates), current) == expected


def test_fix_count_ignores_a_mostly_failed_step():
    bad = speedcap.Step(16, 1000, 5.0, 900.0, 5)
    assert fix_count(steps(4, 30) + (bad,), 0) == 4


def test_fix_then_undo(qapp, lang):
    dialog = answered(qapp, report(4, 16, 40), connections=8)
    assert "16" in dialog.message.text()
    dialog.btn_action.click()
    dialog.btn_action.click()  # disabled until the window answers
    assert dialog.seen == [("fix", 16)]
    dialog.fix_result(False)
    assert dialog.btn_action.text() == i18n.tr("Try again")
    assert_language(dialog, lang)
    dialog.btn_action.click()
    dialog.fix_result(True)
    assert dialog.btn_action.text() == i18n.tr("Undo")
    assert_language(dialog, lang)
    dialog.btn_action.click()
    assert dialog.seen == [("fix", 16), ("fix", 16), "undo"]
    assert not dialog.isVisible()


def test_try_again_runs_again(qapp):
    run = Fake(report(4))
    dialog = make(run)
    dialog.btn_start.click()
    settle(qapp)
    dialog.btn_action.click()
    settle(qapp)
    assert run.calls == 2


class Blocking:
    """Reports one step, waits for cancel, then reports and returns more."""

    def __init__(self):
        self.started = threading.Event()

    def __call__(self, on_step, cancel):
        on_step(steps(4)[0])
        self.started.set()
        cancel.wait(2)
        on_step(steps(4, 16)[1])
        return report(4, 16, 40)


def running(qapp):
    run = Blocking()
    dialog = make(run)
    dialog.btn_start.click()
    assert run.started.wait(1)
    qapp.processEvents()
    return dialog


def test_a_step_fills_its_bar_while_running(qapp, lang):
    dialog = running(qapp)
    assert "4.0 Mbit/s" in dialog.rates[0].text()
    assert dialog.bars[0].value() == 1000
    assert dialog.bars[1].maximum() == 0  # busy
    assert [b.text() for b in buttons(dialog)] == [i18n.tr("Cancel")]
    assert_language(dialog, lang)
    dialog.reject()
    settle(qapp)


@pytest.mark.parametrize("leave", [
    lambda d: d.btn_cancel.click(),
    lambda d: d.close(),
    lambda d: QTest.keyClick(d, Qt.Key_Escape),
], ids=["cancel", "close", "escape"])
def test_leaving_cancels_and_shows_no_verdict(qapp, leave):
    dialog = running(qapp)
    began = time.monotonic()
    leave(dialog)
    assert QThreadPool.globalInstance().waitForDone(500)
    assert time.monotonic() - began < 0.5
    settle(qapp)
    assert not dialog.isVisible()
    assert dialog.message.text() == "Measuring…"
    assert dialog.rates[1].text() == ""
    assert dialog.seen == []


def test_nothing_fires_after_closing(qapp):
    dialog = answered(qapp, report(4, 16, 40))
    dialog.btn_action.click()
    dialog.close()
    dialog.fix_result(True)
    assert dialog.btn_action.text() == "Fix it"


def test_keyboard(qapp):
    run = Fake(report(4, 16, 40))
    dialog = make(run)
    QTest.keyClick(dialog, Qt.Key_Return)
    settle(qapp)
    assert run.calls == 1
    QTest.keyClick(dialog.btn_action, Qt.Key_Return)
    assert dialog.seen == [("fix", 16)]


def test_enter_on_not_now_does_not_start(qapp):
    run = Fake(report(4))
    dialog = make(run)
    dialog.btn_later.setFocus()
    qapp.processEvents()
    QTest.keyClick(dialog.btn_later, Qt.Key_Return)
    settle(qapp)
    assert run.calls == 0 and not dialog.isVisible()


def test_a_limit_between_the_two_still_gets_an_answer_with_the_figures(qapp, lang):
    dialog = answered(qapp, report(10, 18, 20))
    assert dialog.message.text() == i18n.tr(
        "One download gets {one}, many together get {many}. More at once helps a "
        "little; the rest is the limit of this server or your internet.",
        one=i18n.ltr("10 Mbit/s"), many=i18n.ltr("20 Mbit/s"))
    assert_language(dialog, lang)


@pytest.mark.parametrize("result, line", [
    (report(4, 16, 40), "Speed check: per_connection; 1x: 4.0 Mbit/s (0 failed), "
                        "4x: 16.0 Mbit/s (0 failed), 16x: 40.0 Mbit/s (0 failed)"),
    (report(error="no candidate URL answered"),
     "Speed check: no candidate URL answered; no figures"),
    (RuntimeError("boom"), "Speed check failed: boom")])
def test_every_run_leaves_its_figures_for_the_log(qapp, result, line):
    dialog = make(Fake(result))
    lines = []
    dialog.measured.connect(lines.append)
    dialog.btn_start.click()
    wait = time.monotonic() + 15
    while not lines and time.monotonic() < wait:
        qapp.processEvents()
    assert lines == [line]
    dialog.reject()


@pytest.mark.parametrize("connected", [True, False])
def test_a_limit_on_each_download_is_explained_with_what_to_do(qapp, lang, connected):
    dialog = answered(qapp, report(4.6, 14, 47), connected=connected, is_xhttp=False)
    text = dialog.message.text()
    assert "4.6 Mbit/s" in text and "47 Mbit/s" in text
    helps = i18n.tr("What helps: another server. For big files, a download "
                    "manager that uses several connections.")
    assert (helps in text) is connected
    assert_language(dialog, lang)
