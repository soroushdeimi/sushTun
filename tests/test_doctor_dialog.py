"""The doctor's dialog: the three choices, the running list and the answer."""
from __future__ import annotations

import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xrayui import i18n
from xrayui.core import doctor
from xrayui.core.doctor import Facts, Finding
from xrayui.ui import doctor_dialog as mod

_FINDINGS = [finding for _applies, finding in doctor._RULES] + [doctor._CANNOT_TELL]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _english():
    i18n.set_language("en")
    yield
    i18n.set_language("en")


def _settle(app, until, seconds=2.0):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert until()


def _dialog(app, run_fn=None):
    calls, actions = [], []

    def default(site, on_step, cancel):
        calls.append(site)
        return Facts(), Finding("ALL_OK", "speed_test")

    dialog = mod.DoctorDialog(run_fn or default)
    dialog.actionRequested.connect(lambda a, s: actions.append((a, s)))
    dialog.show()
    dialog.calls, dialog.actions = calls, actions
    return dialog


def test_nothing_opens_runs_the_check_with_no_site(app):
    dialog = _dialog(app)
    dialog.btn_nothing.click()
    _settle(app, dialog.btn_action.isVisible)
    assert dialog.calls == [""]
    assert not dialog.choices.isVisible() and not dialog.btn_cancel.isVisible()
    dialog.close()


def test_it_is_slow_gives_the_speed_test_at_once(app):
    dialog = _dialog(app)
    dialog.btn_slow.click()
    assert dialog.actions == [("speed_test", "")] and dialog.calls == []
    dialog.close()


@pytest.mark.parametrize("press_enter", [False, True])
def test_a_pasted_link_is_checked_as_its_host(app, press_enter):
    dialog = _dialog(app)
    dialog.btn_one_site.click()
    assert dialog.site_edit.isVisible() and dialog.btn_check.isVisible()
    dialog.site_edit.setText("https://news.example.com/a?b=1")
    if press_enter:
        QTest.keyClick(dialog.site_edit, Qt.Key_Return)
    else:
        dialog.btn_check.click()
    _settle(app, dialog.btn_action.isVisible)
    assert dialog.calls == ["news.example.com"]
    dialog.btn_action.click()
    assert dialog.actions == [("speed_test", "news.example.com")]
    dialog.close()


@pytest.mark.parametrize("text", ["exa mple.com", "https://", "# note"])
def test_nonsense_is_said_and_nothing_runs(app, text):
    dialog = _dialog(app)
    dialog.btn_one_site.click()
    dialog.site_edit.setText(text)
    dialog.btn_check.click()
    assert dialog.answer.text() == "That is not a site address."
    assert dialog.calls == [] and dialog.site_edit.isVisible()
    dialog.close()


def test_the_list_shows_each_step_as_it_runs(app):
    release = threading.Event()

    def run_fn(site, on_step, cancel):
        on_step("Your network", "running")
        on_step("Your server", "running")
        on_step("Your server", "bad")
        release.wait(2)
        on_step("Your network", "ok")
        return Facts(), Finding("NO_INTERNET", "none")

    dialog = _dialog(app, run_fn)
    dialog.btn_nothing.click()
    rows = lambda: [row.text() for row in dialog._rows.values()]  # noqa: E731
    _settle(app, lambda: rows() == ["…  Your network", "✗  Your server"])
    assert dialog.btn_cancel.isVisible()
    release.set()
    _settle(app, lambda: rows()[0] == "✓  Your network")
    dialog.close()


@pytest.mark.parametrize("leave", ["cancel", "escape", "close", "destroy"])
def test_leaving_while_running_cancels_and_nothing_fires_later(app, leave):
    seen = {}
    started, finished = threading.Event(), threading.Event()

    def run_fn(site, on_step, cancel):
        started.set()
        seen["cancelled"] = cancel.wait(2)
        on_step("Your network", "ok")
        finished.set()
        return Facts(), Finding("NOT_CONNECTED", "connect")

    dialog = _dialog(app, run_fn)
    dialog.btn_nothing.click()
    assert started.wait(2)
    if leave == "cancel":
        dialog.btn_cancel.click()
    elif leave == "escape":
        QTest.keyClick(dialog, Qt.Key_Escape)
    else:
        dialog.close()
    if leave == "destroy":
        dialog.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
    assert finished.wait(2) and seen["cancelled"]
    assert QThreadPool.globalInstance().waitForDone(2000)
    app.processEvents()
    if leave != "destroy":
        assert not dialog.isVisible() and not dialog.btn_action.isVisible()
        assert dialog._rows == {}
    assert dialog.actions == []


@pytest.mark.parametrize("finding", _FINDINGS, ids=lambda f: f.code)
def test_every_finding_has_a_sentence_and_its_button(app, finding):
    runs = []

    def run_fn(site, on_step, cancel):
        runs.append(site)
        return Facts(), finding

    dialog = _dialog(app, run_fn)
    dialog.btn_nothing.click()
    _settle(app, lambda: not dialog.btn_cancel.isVisible())
    assert finding.code in mod._SENTENCES
    assert dialog.answer.text() == mod._SENTENCES[finding.code]
    assert dialog.btn_action.isVisible() is (finding.action != "none")
    if finding.action == "none":
        return
    assert dialog.btn_action.text() == mod._ACTION_LABELS[finding.action]
    dialog.btn_action.click()
    if finding.action == "retry":
        _settle(app, lambda: len(runs) == 2)
        assert dialog.actions == []
    else:
        assert dialog.actions == [(finding.action, "")]
    dialog.close()


def test_a_check_that_crashes_offers_to_try_again(app):
    def run_fn(site, on_step, cancel):
        raise OSError("boom")

    dialog = _dialog(app, run_fn)
    dialog.btn_nothing.click()
    _settle(app, dialog.btn_action.isVisible)
    assert dialog.btn_action.text() == "Try again"
    dialog.close()


@pytest.mark.parametrize("language", ["en", "fa"])
def test_every_word_is_said_in_both_languages(app, language):
    i18n.set_language(language)
    words = [mod._finding_text(f) for f in _FINDINGS]
    words += [mod._action_text(f.action) for f in _FINDINGS if f.action != "none"]
    words += [i18n.tr(label) for label in doctor.STEP_LABELS if label != "sushTun"]
    for word in words:
        assert word
        persian = any("\u0600" <= char <= "\u06ff" for char in word)
        assert persian is (language == "fa"), word


def test_persian_lines_that_start_in_latin_still_read_right_to_left(app):
    i18n.set_language("fa")
    dialog = _dialog(app)
    dialog.setLayoutDirection(Qt.RightToLeft)
    dialog._step_on_ui("sushTun", "ok")
    assert dialog._rows["sushTun"].text().startswith("\u200f")
    dialog.close()


def test_the_default_check_is_the_real_one(app, monkeypatch):
    seen = []

    def check(context, site, on_step, cancel):
        seen.append((context, site))
        return Facts(), Finding("ALL_OK", "speed_test")

    monkeypatch.setattr(doctor, "check", check)
    context = doctor.Context()
    dialog = mod.DoctorDialog(context=context)
    dialog.show()
    dialog.btn_nothing.click()
    _settle(app, dialog.btn_action.isVisible)
    assert seen == [(context, "")]
    dialog.close()
