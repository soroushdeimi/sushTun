"""The Security settings page: every control round-trips its real setting,
the firewall group hides on an unsupported platform, the status banner never
claims a protection that is not active, every control carries hover help, and
the Persian keys are complete.

Skipped when PySide6 is missing so a contributor without it still gets a
green suite -- except under CI, where a skip must fail instead.
"""
from __future__ import annotations

import copy
import json
import os
import time
import types

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from xrayui import i18n_fa  # noqa: E402
from xrayui.core import ai_lock as ai_lock_mod  # noqa: E402
from xrayui.core import firewall as firewall_mod  # noqa: E402
from xrayui.core import settings as app_settings  # noqa: E402
from xrayui.i18n import set_language  # noqa: E402
from xrayui.ui import security_page as sp  # noqa: E402
from xrayui.ui.settings_window import SettingsWindow  # noqa: E402


class FakeAiLock:
    """Stand-in for core.ai_lock: records the calls, never touches the OS.

    ``fail_on`` makes the next enable()/disable() raise, the way a real
    firewall or hosts write can fail.
    """

    def __init__(self, *, supported=True, enabled=False, warnings=None):
        self.supported_value = supported
        self.enabled = enabled
        self.warnings = warnings or []
        self.fail_on = None
        self.calls = []

    def supported(self):
        self.calls.append("supported")
        return self.supported_value

    def is_enabled(self):
        self.calls.append("is_enabled")
        return self.enabled

    def enable(self):
        self.calls.append("enable")
        if self.fail_on == "enable":
            raise ai_lock_mod.AiLockError("could not write the hosts file")
        self.enabled = True

    def disable(self):
        self.calls.append("disable")
        if self.fail_on == "disable":
            raise ai_lock_mod.AiLockError("could not remove the firewall rules")
        self.enabled = False
        return list(self.warnings)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def defaults():
    return copy.deepcopy(app_settings.DEFAULTS)


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


@pytest.fixture(autouse=True)
def _fake_ai_lock(monkeypatch):
    """core.ai_lock is still a stub whose functions raise; the real one is
    never called here, so every page gets a fake before it is built."""
    fake = FakeAiLock()
    monkeypatch.setattr(sp, "ai_lock_mod", fake)
    return fake


def _page(settings):
    win = SettingsWindow(settings)
    return win, win._pages["security"]


def _live_state(**kw) -> types.SimpleNamespace:
    """A stand-in for the live connection state the banner reads."""
    base = dict(killswitch_active=False, ipv6_blocked=False,
                firewall_supported=False, firewall_active=False,
                leakcheck_status="")
    base.update(kw)
    return types.SimpleNamespace(**base)


def _pump(condition, timeout=5.0) -> None:
    """Spin the event loop until *condition* holds (the page's work runs on
    the global thread pool, so its result arrives as a queued signal)."""
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)


# -- round-trip: every setting the page owns ---------------------------------

def test_killswitch_round_trips(qapp, defaults):
    win, page = _page(defaults)
    assert page.killswitch.isChecked() is False  # default OFF
    page.killswitch.setChecked(True)
    assert win.values()["killswitch"] == {"enabled": True}
    # Read back from a saved-on setting.
    defaults["killswitch"]["enabled"] = True
    assert _page(defaults)[1].killswitch.isChecked() is True


def test_strict_round_trips(qapp, defaults):
    win, page = _page(defaults)
    assert page.strict_enabled.isChecked() is False
    assert page.strict_ai_protect.isChecked() is True  # default ON
    assert page.strict_no_direct.isChecked() is False
    page.strict_enabled.setChecked(True)
    page.strict_no_direct.setChecked(True)
    page.strict_domains.setPlainText("mybank.example\n  mybank.example  \nbad_domain\n")
    out = win.values()["strict"]
    assert out["enabled"] is True
    assert out["ai_protect"] is True
    assert out["no_direct"] is True
    # sanitize_domains lowercases, trims and de-duplicates.
    assert out["domains"] == ["mybank.example"]
    # Read back from a saved setting.
    defaults["strict"].update({"enabled": True, "no_direct": True,
                               "domains": ["a.example"]})
    page2 = _page(defaults)[1]
    assert page2.strict_enabled.isChecked() is True
    assert page2.strict_no_direct.isChecked() is True
    assert page2.strict_domains.toPlainText() == "a.example"


def test_strict_reset_button_clears_the_extra_list(qapp, defaults):
    defaults["strict"]["domains"] = ["a.example"]
    win, page = _page(defaults)
    assert page.strict_domains.toPlainText() == "a.example"
    # The Reset button clears the user's extra list (the default AI list is
    # the placeholder, not the text).
    for btn in page.findChildren(type(page.btn_leak_now)):
        if btn.text() == "Reset":
            btn.click()
    assert page.strict_domains.toPlainText() == ""


def test_leakcheck_round_trips(qapp, defaults):
    win, page = _page(defaults)
    assert page.leak_enabled.isChecked() is False  # default OFF
    assert page.leak_notify.isChecked() is True  # default ON
    page.leak_enabled.setChecked(True)
    page.leak_notify.setChecked(False)
    out = win.values()["leakcheck"]
    assert out["enabled"] is True
    assert out["notify"] is False
    # The interval is carried through untouched.
    assert out["interval_s"] == defaults["leakcheck"]["interval_s"]


def test_firewall_round_trips_when_supported(qapp, defaults, monkeypatch):
    monkeypatch.setattr(firewall_mod, "supported", lambda: True)
    defaults["firewall"].update({"enabled": True, "allow_lan": False})
    win, page = _page(defaults)
    assert page.firewall_enabled is not None
    assert page.firewall_enabled.isChecked() is True
    assert page.firewall_allow_lan.isChecked() is False
    page.firewall_enabled.setChecked(False)
    assert win.values()["firewall"] == {
        "enabled": False,
        "allow_lan": False,
        "capture_system": False,
    }


def test_firewall_capture_system_mac_round_trips(qapp, defaults, monkeypatch):
    monkeypatch.setattr(sp.sys, "platform", "darwin")
    monkeypatch.setattr(firewall_mod, "supported", lambda: True)
    defaults["firewall"]["capture_system"] = True
    win, page = _page(defaults)
    assert page.firewall_capture is not None
    assert page.firewall_capture.isChecked() is True
    page.firewall_capture.setChecked(False)
    assert page.collect()["firewall"]["capture_system"] is False
    assert win.values()["firewall"]["capture_system"] is False
    page.firewall_capture.setChecked(True)
    assert page.collect()["firewall"]["capture_system"] is True
    assert win.values()["firewall"]["capture_system"] is True


def test_firewall_capture_system_preserved_on_linux(qapp, defaults, monkeypatch):
    monkeypatch.setattr(sp.sys, "platform", "linux")
    monkeypatch.setattr(firewall_mod, "supported", lambda: True)
    defaults["firewall"]["capture_system"] = True
    win, page = _page(defaults)
    assert page.firewall_capture is None
    assert page.collect()["firewall"]["capture_system"] is True
    assert win.values()["firewall"]["capture_system"] is True


def test_firewall_capture_system_fa_translations():
    keys = [
        "Route system services through the tunnel",
        (
            "Some macOS services (Siri, iCloud, Apple search) connect over Wi-Fi directly and "
            "skip the tunnel, so they see your real location. This sends them through the tunnel too; "
            "Iranian sites still go direct. Takes effect on the next connect."
        ),
        "Turn on if Siri or Apple Intelligence says there is a network issue.",
    ]
    for key in keys:
        assert key in i18n_fa.TRANSLATIONS_FA
        assert i18n_fa.TRANSLATIONS_FA[key].strip() != ""


def test_firewall_group_hidden_when_unsupported(qapp, defaults, monkeypatch):
    monkeypatch.setattr(firewall_mod, "supported", lambda: False)
    win, page = _page(defaults)
    assert page.firewall_enabled is None
    assert page.firewall_allow_lan is None
    assert page.firewall_capture is None
    assert page._firewall_section is None
    # And the key is not emitted at all on an unsupported platform.
    assert "firewall" not in win.values()


# -- status banner: never claims a protection that is not active -------------

def _banner(state) -> dict:
    """security_summary() as {label: (state_text, is_real_state)}."""
    return {label: (text, real)
            for label, text, real in sp.security_summary({}, state)}


def test_banner_never_claims_killswitch_when_inactive(qapp, defaults):
    items = _banner(_live_state(killswitch_active=False))
    assert items["Kill switch"] == ("Off", False)
    # And it only claims "Active" when the blackholes are really in.
    items = _banner(_live_state(killswitch_active=True))
    assert items["Kill switch"] == ("Active", True)


def test_banner_never_claims_firewall_when_inactive(qapp, defaults):
    off = _banner(_live_state(firewall_supported=True, firewall_active=False))
    assert off["OS firewall"] == ("Inactive", False)
    on = _banner(_live_state(firewall_supported=True, firewall_active=True))
    assert on["OS firewall"] == ("Active", True)
    # An unsupported platform never claims the firewall is active.
    unsup = _banner(_live_state(firewall_supported=False, firewall_active=True))
    assert unsup["OS firewall"][1] is False


def test_banner_never_claims_leakcheck_without_a_verdict(qapp, defaults):
    items = _banner(_live_state(leakcheck_status=""))
    assert items["Leak check"][1] is False
    items = _banner(_live_state(leakcheck_status="protected"))
    assert items["Leak check"][1] is True


# -- hover help on every control ---------------------------------------------

def test_every_control_has_help(qapp, defaults, monkeypatch):
    monkeypatch.setattr(firewall_mod, "supported", lambda: True)
    win, page = _page(defaults)
    from xrayui.ui.help import is_help
    controls = [page.killswitch, page.strict_enabled, page.strict_ai_protect,
                page.strict_no_direct, page.strict_domains, page.leak_enabled,
                page.leak_notify, page.btn_leak_now, page.firewall_enabled,
                page.firewall_allow_lan, page._firewall_section.toggle]
    if page.firewall_capture is not None:
        controls.append(page.firewall_capture)
    missing = [type(w).__name__ for w in controls if not is_help(w.toolTip())]
    assert not missing, f"controls without help: {missing}"


def test_not_covered_label_is_visible(qapp, defaults):
    win, page = _page(defaults)
    # Not explicitly hidden (the window itself is not shown in the test).
    assert not page._not_covered.isHidden()
    assert "Serverless-only" in page._not_covered.text()


# -- Persian keys complete ---------------------------------------------------

def test_fa_keys_complete_for_the_security_page(qapp, defaults):
    """Every literal the page passes to tr() has a Persian entry."""
    import ast
    from pathlib import Path
    path = Path(sp.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    literals = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "tr" and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)):
            literals.add(node.args[0].value)
    missing = [t for t in literals if t not in i18n_fa.TRANSLATIONS_FA]
    assert not missing, f"missing fa keys: {missing}"


def test_page_builds_in_persian(qapp, defaults):
    set_language("fa")
    try:
        win, page = _page(defaults)
        assert page._not_covered.text() != ""
        # The title is translated, not the English literal.
        assert win.windowTitle() == "تنظیمات"
    finally:
        set_language("en")


def test_settings_window_hands_the_live_connection_to_the_page(qapp, defaults):
    # The banner reads the live connection. Without it the page could never
    # show an active kill switch, even when the blackholes are installed.
    live = types.SimpleNamespace(killswitch_active=True)
    win = SettingsWindow(copy.deepcopy(defaults), connection=live)
    try:
        items = {label: (text, real) for label, text, real in sp.security_summary(
            defaults, win._pages["security"]._live_state())}
        assert items["Kill switch"] == ("Active", True)
    finally:
        win.close()


def test_banner_follows_the_connection_while_the_page_is_open(qapp, defaults):
    live = types.SimpleNamespace(killswitch_active=False)
    page = sp.SecurityPage(copy.deepcopy(defaults), connection=live)
    page.show()
    try:
        assert page._banner_items[0][1].text() == "Off"
        live.killswitch_active = True
        page._banner_timer.timeout.emit()
        assert page._banner_items[0][1].text() == "Active"
    finally:
        page.close()


def test_default_ai_list_is_not_shown_as_if_the_user_typed_it(qapp, defaults):
    page = sp.SecurityPage(copy.deepcopy(defaults))
    try:
        assert page.strict_domains.toPlainText() == ""
        assert "openai.com" not in page.strict_domains.placeholderText()
    finally:
        page.close()


def test_page_fits_the_settings_window_width(qapp, defaults):
    # The built-in AI list is long. It used to set the page's minimum width, so
    # in the 820 px window the page scrolled sideways and clipped its labels.
    from xrayui.ui import theme

    qapp.setStyleSheet(theme.STYLESHEET)
    win = SettingsWindow(copy.deepcopy(defaults), topic="security")
    try:
        win.show()
        qapp.processEvents()
        page = win._pages["security"]
        assert page.minimumSizeHint().width() <= win.width() - 300
    finally:
        win.close()
        qapp.setStyleSheet("")


def _mac_page(monkeypatch, *, plist_present, app_installed):
    monkeypatch.setattr(sp.sys, "platform", "darwin")
    monkeypatch.setattr(sp.macos_helper_mod, "_is_mac", lambda: True)
    monkeypatch.setattr(sp.macos_helper_mod, "installed", lambda: plist_present)
    monkeypatch.setattr(sp.app_paths, "installed", lambda: app_installed)
    return sp.SecurityPage(copy.deepcopy(app_settings.DEFAULTS))


def test_helper_can_be_installed_from_settings_when_not_yet_installed(qapp, monkeypatch):
    # The row used to exist only once the helper was already installed, so
    # anyone who dismissed the one-time offer could never turn it on.
    page = _mac_page(monkeypatch, plist_present=False, app_installed=True)
    try:
        assert page.btn_helper is not None
        assert page.btn_helper.text() == "Install helper"
        assert "password" in page.helper_status.text()
    finally:
        page.close()


def test_helper_row_offers_uninstall_once_installed(qapp, monkeypatch):
    page = _mac_page(monkeypatch, plist_present=True, app_installed=True)
    try:
        assert page.btn_helper.text() == "Uninstall helper"
    finally:
        page.close()


def test_helper_row_is_hidden_on_a_dev_run(qapp, monkeypatch):
    page = _mac_page(monkeypatch, plist_present=False, app_installed=False)
    try:
        assert page.btn_helper is None
    finally:
        page.close()


# -- AI lock -------------------------------------------------------------------

def test_ai_lock_row_is_off_by_default(qapp, defaults, _fake_ai_lock):
    win, page = _page(defaults)
    assert page.ai_lock.isEnabled() is True
    assert page.ai_lock.isChecked() is False
    # Nothing to report yet: the status line stays out of the way.
    assert page.ai_lock_status.text() == ""
    assert page.ai_lock_status.isVisible() is False


def test_ai_lock_reads_its_state_from_the_core(qapp, defaults, monkeypatch):
    # The switch shows what the machine is really doing, not a saved setting.
    fake = FakeAiLock(enabled=True)
    monkeypatch.setattr(sp, "ai_lock_mod", fake)
    win, page = _page(defaults)
    assert page.ai_lock.isChecked() is True
    assert "is_enabled" in fake.calls


def test_ai_lock_applies_immediately_and_not_on_save(qapp, defaults, _fake_ai_lock):
    win, page = _page(defaults)
    page.ai_lock.setChecked(True)
    # The switch is dead while the work runs; it comes back when the core is
    # done, which is also when the status line is written.
    _pump(lambda: page.ai_lock.isEnabled())
    assert _fake_ai_lock.enabled is True
    assert "enable" in _fake_ai_lock.calls
    assert "AI lock is on" in page.ai_lock_status.text()
    # It is not a setting the window's Save button carries.
    assert "ai_lock" not in json.dumps(win.values())
    assert "ai_lock" not in page.collect()


def test_ai_lock_turns_off(qapp, defaults, _fake_ai_lock):
    _fake_ai_lock.enabled = True
    win, page = _page(defaults)
    assert page.ai_lock.isChecked() is True
    page.ai_lock.setChecked(False)
    _pump(lambda: page.ai_lock.isEnabled())
    assert "disable" in _fake_ai_lock.calls
    assert _fake_ai_lock.enabled is False
    assert page.ai_lock.isChecked() is False


def test_ai_lock_shows_the_error_and_goes_back(qapp, defaults, _fake_ai_lock):
    _fake_ai_lock.fail_on = "enable"
    win, page = _page(defaults)
    page.ai_lock.setChecked(True)
    _pump(lambda: page.ai_lock.isEnabled())
    # The machine refused: the switch is back where it was and says why.
    assert page.ai_lock.isChecked() is False
    assert page.ai_lock.isEnabled() is True
    assert "hosts file" in page.ai_lock_status.text()
    # And the failed attempt left the machine untouched.
    assert _fake_ai_lock.enabled is False


def test_ai_lock_says_it_is_working_while_it_runs(qapp, defaults, _fake_ai_lock):
    win, page = _page(defaults)
    page.ai_lock.setChecked(True)
    # The switch is dead and the status says what is happening, before the
    # core has finished.
    assert page.ai_lock.isEnabled() is False
    assert "Turning the AI lock on" in page.ai_lock_status.text()
    _pump(lambda: page.ai_lock.isEnabled())


def test_ai_lock_turning_off_failure_goes_back_on(qapp, defaults, _fake_ai_lock):
    _fake_ai_lock.enabled = True
    _fake_ai_lock.fail_on = "disable"
    win, page = _page(defaults)
    page.ai_lock.setChecked(False)
    _pump(lambda: page.ai_lock.isEnabled())
    # The lock is still on the machine, so the switch goes back on and says so.
    assert page.ai_lock.isChecked() is True
    assert _fake_ai_lock.enabled is True
    assert "firewall rules" in page.ai_lock_status.text()


def test_ai_lock_shows_the_warnings_disable_returns(qapp, defaults, _fake_ai_lock):
    _fake_ai_lock.enabled = True
    _fake_ai_lock.warnings = ["one rule was already gone"]
    win, page = _page(defaults)
    page.ai_lock.setChecked(False)
    _pump(lambda: page.ai_lock.isEnabled())
    assert "already gone" in page.ai_lock_status.text()
    assert _fake_ai_lock.enabled is False


def test_ai_lock_row_disabled_when_unsupported(qapp, defaults, monkeypatch):
    fake = FakeAiLock(supported=False)
    monkeypatch.setattr(sp, "ai_lock_mod", fake)
    win, page = _page(defaults)
    assert page.ai_lock.isEnabled() is False
    assert page.ai_lock.isChecked() is False
    assert "Not available on this platform yet." in page.ai_lock_status.text()
    # Flipping a disabled switch must never reach the core.
    page.ai_lock.setChecked(True)
    QApplication.processEvents()
    assert "enable" not in fake.calls


def test_ai_lock_page_builds_when_supported_raises(qapp, defaults, _fake_ai_lock):
    def boom():
        raise OSError("no firewall tool here")

    _fake_ai_lock.supported = boom
    win, page = _page(defaults)
    assert page.ai_lock.isEnabled() is False
    assert "Not available on this platform yet." in page.ai_lock_status.text()


def test_ai_lock_explanation_is_wrapped_and_complete(qapp, defaults):
    text = sp._ai_lock_help()
    lines = text.split("\n")
    # 48 characters is the wrapped column the row's tooltip is built for.
    assert max(len(ln) for ln in lines) <= 48
    # Every part of the explanation the row has to carry is there.
    flat = " ".join(text.split())  # the wrapping broke lines mid-phrase
    for fragment in ("ChatGPT/OpenAI", "Claude/Anthropic", "Gemini", "Perplexity",
                     "Grok", "Mistral", "DeepSeek", "Strict mode",
                     "whether the VPN is connected or not", "after a reboot",
                     "hosts file", "OS firewall", "except the tunnel",
                     "connect once", "secure DNS", "before you remove sushTun"):
        assert fragment in flat, fragment


def test_ai_lock_explanation_is_translated(qapp, defaults):
    from xrayui.ui.help import is_help
    set_language("fa")
    try:
        page = sp.SecurityPage(copy.deepcopy(app_settings.DEFAULTS))
        try:
            tip = page.ai_lock.toolTip()
            assert is_help(tip)
            assert 'dir="rtl"' in tip
            assert i18n_fa.TRANSLATIONS_FA[
                "Reach AI services only through the tunnel (AI lock)"] != ""
        finally:
            page.close()
    finally:
        set_language("en")
