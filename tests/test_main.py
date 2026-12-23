"""Entry point: the --autostart flag reaches ui.app.run()."""
from __future__ import annotations

import builtins
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from xrayui import __main__ as main_mod  # noqa: E402
from xrayui import elevate, paths  # noqa: E402
from xrayui.ui import app as app_mod  # noqa: E402
from xrayui.ui import single_instance  # noqa: E402


def _stub_common(monkeypatch, argv):
    monkeypatch.setattr(main_mod.sys, "argv", argv)
    monkeypatch.setattr(elevate, "apply_session_env", lambda a: a)
    monkeypatch.setattr(elevate, "is_admin", lambda: True)
    monkeypatch.setattr(elevate, "relaunch_as_admin", lambda: False)
    monkeypatch.setattr(paths, "ensure_dirs", lambda: None)
    # Never knock on a real sushTun running on the test machine, and never
    # let the different-build dialog open behind a test run.
    monkeypatch.setattr(single_instance, "hand_over", lambda **kw: False)
    captured = {}
    monkeypatch.setattr(app_mod, "run", lambda argv, **kw: captured.update(argv=argv, **kw)
                        or 0)
    return captured


def test_main_passes_the_autostart_flag_through(monkeypatch):
    captured = _stub_common(monkeypatch, ["sushtun", "--autostart"])
    assert main_mod.main() == 0
    assert captured["autostart"] is True


def test_main_without_the_flag_does_not_set_autostart(monkeypatch):
    captured = _stub_common(monkeypatch, ["sushtun"])
    assert main_mod.main() == 0
    assert captured["autostart"] is False


def test_a_second_launch_hands_over_before_asking_for_the_password(monkeypatch):
    captured = _stub_common(monkeypatch, ["sushtun"])
    knocks, elevations = [], []
    monkeypatch.setattr(elevate, "is_admin", lambda: False)
    monkeypatch.setattr(elevate, "relaunch_as_admin", lambda: elevations.append(1) or True)
    monkeypatch.setattr(single_instance, "hand_over",
                        lambda **kw: knocks.append(kw) or True)
    assert main_mod.main() == 0
    assert knocks == [{"show": True}]
    assert elevations == [] and captured == {}


def test_a_login_launch_leaves_the_running_copy_hidden(monkeypatch):
    _stub_common(monkeypatch, ["sushtun", "--autostart"])
    knocks = []
    monkeypatch.setattr(single_instance, "hand_over",
                        lambda **kw: knocks.append(kw) or True)
    assert main_mod.main() == 0
    assert knocks == [{"show": False}]


# -- the headless AI lock flags --------------------------------------------

def _stub_headless(monkeypatch, argv, tmp_path):
    """The pieces the headless flags share: no elevation round-trip, a tmp log."""
    monkeypatch.setattr(main_mod.sys, "argv", argv)
    monkeypatch.setattr(elevate, "apply_session_env", lambda a: a)
    monkeypatch.setattr(elevate, "is_admin", lambda: True)
    monkeypatch.setattr(elevate, "relaunch_as_admin", lambda: False)
    monkeypatch.setattr(paths, "ensure_dirs", lambda: None)
    log = tmp_path / "xray.log"
    monkeypatch.setattr(paths, "log_file", lambda: log)
    return log


def test_ai_lock_apply_flag_reapplies_the_saved_state(monkeypatch, tmp_path):
    from xrayui.core import ai_lock
    _stub_headless(monkeypatch, ["sushtun", "--ai-lock-apply"], tmp_path)
    applied = []
    monkeypatch.setattr(ai_lock, "apply_saved", lambda: applied.append(1))
    assert main_mod.main() == 0
    assert applied == [1]


def test_ai_lock_off_flag_turns_the_lock_off(monkeypatch, tmp_path):
    from xrayui.core import ai_lock
    _stub_headless(monkeypatch, ["sushtun", "--ai-lock-off"], tmp_path)
    warnings = ["a rule stayed behind", "hosts not writable"]
    monkeypatch.setattr(ai_lock, "disable", lambda: list(warnings))
    assert main_mod.main() == 0


def test_ai_lock_off_logs_each_warning_to_the_log_file(monkeypatch, tmp_path):
    from xrayui.core import ai_lock
    log = _stub_headless(monkeypatch, ["sushtun", "--ai-lock-off"], tmp_path)
    monkeypatch.setattr(ai_lock, "disable", lambda: ["rule stayed behind"])
    main_mod.main()
    text = log.read_text(encoding="utf-8")
    assert "[ai-lock] warning: rule stayed behind" in text


def test_ai_lock_flags_run_without_the_ui(monkeypatch, tmp_path):
    """The installer and package scripts run these with no display available."""
    from xrayui.core import ai_lock
    _stub_headless(monkeypatch, ["sushtun", "--ai-lock-off"], tmp_path)
    started = []
    monkeypatch.setattr(single_instance, "hand_over",
                        lambda **kw: started.append(kw) or False)
    monkeypatch.setattr(app_mod, "run", lambda argv, **kw: started.append("ui") or 0)
    monkeypatch.setattr(ai_lock, "disable", lambda: [])
    assert main_mod.main() == 0
    assert started == []


def test_ai_lock_off_still_exits_zero_when_disable_fails(monkeypatch, tmp_path):
    """A failed removal must not abort the uninstaller mid-way."""
    from xrayui.core import ai_lock
    log = _stub_headless(monkeypatch, ["sushtun", "--ai-lock-off"], tmp_path)

    def boom():
        raise RuntimeError("rules could not be removed")

    monkeypatch.setattr(ai_lock, "disable", boom)
    assert main_mod.main() == 0
    assert "off failed" in log.read_text(encoding="utf-8")


# -- the headless --self-check flag ------------------------------------------

def _stub_self_check(monkeypatch, tmp_path):
    monkeypatch.setattr(main_mod.sys, "argv", ["sushtun", "--self-check"])
    monkeypatch.setattr(elevate, "apply_session_env", lambda a: a)
    monkeypatch.setattr(elevate, "is_admin", lambda: True)
    monkeypatch.setattr(elevate, "relaunch_as_admin", lambda: False)
    # If the flag ever stops being handled first, the test must fail here
    # instead of opening a real window.
    monkeypatch.setattr(single_instance, "hand_over", lambda **kw: False)
    monkeypatch.setattr(app_mod, "run", lambda argv, **kw: 0)
    monkeypatch.setattr(paths, "ensure_dirs", lambda: None)
    # CI has no Xray binaries: small executables stand in for the two cores.
    for name in ("xray_exe", "legacy_xray_exe"):
        core = _fake_core(tmp_path / name)
        monkeypatch.setattr(paths, name, lambda core=core: core)


def _fake_core(path, code=0):
    path.write_text(f'#!/bin/sh\n[ "$1" = version ] || exit 9\necho "broken core" >&2\nexit {code}\n',
                    encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.mark.parametrize("name", ["xray_exe", "legacy_xray_exe"])
def test_self_check_fails_when_a_core_does_not_run(monkeypatch, tmp_path, capsys, name):
    _stub_self_check(monkeypatch, tmp_path)
    core = _fake_core(tmp_path / "broken", code=3)
    monkeypatch.setattr(paths, name, lambda: core)
    assert main_mod.main() == 1
    err = capsys.readouterr().err
    assert "exited 3" in err
    assert "broken core" in err


def test_self_check_passes_with_both_cores(monkeypatch, tmp_path, capsys):
    _stub_self_check(monkeypatch, tmp_path)
    assert main_mod.main() == 0
    out = capsys.readouterr().out
    assert "sushTun" in out
    assert "OK" in out


def test_self_check_fails_when_a_core_is_missing(monkeypatch, tmp_path, capsys):
    _stub_self_check(monkeypatch, tmp_path)
    monkeypatch.setattr(paths, "xray_exe", lambda: tmp_path / "gone")
    assert main_mod.main() == 1
    err = capsys.readouterr().err
    assert "not found" in err


def test_self_check_runs_before_the_ui(monkeypatch, tmp_path):
    """No elevation round-trip and no UI for a headless check."""
    _stub_self_check(monkeypatch, tmp_path)
    started = []
    monkeypatch.setattr(single_instance, "hand_over",
                        lambda **kw: started.append(kw) or False)
    monkeypatch.setattr(app_mod, "run", lambda argv, **kw: started.append("ui") or 0)
    monkeypatch.setattr(paths, "ensure_dirs",
                        lambda: started.append("ensure") or None)
    assert main_mod.main() == 0
    assert started == []


def test_self_check_reports_any_qt_import_failure(monkeypatch, tmp_path, capsys):
    """A missing shared library raises something other than ImportError; the
    check must still print a reason and exit 1, never raise a traceback."""
    _stub_self_check(monkeypatch, tmp_path)
    real_import = builtins.__import__

    def raiser(name, *args, **kwargs):
        if name == "PySide6.QtWidgets":
            raise OSError("libQt6Core.so.6: cannot open shared object file")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", raiser)
    assert main_mod.main() == 1
    err = capsys.readouterr().err
    assert "PySide6 did not load" in err
    assert "libQt6Core" in err
