"""core/apps.py: every parser on fake folders and recorded command output.

The three systems are all faked here, so each parser runs on every CI machine:
a real bundle tree in tmp_path for macOS, one recorded PowerShell JSON blob
for Windows, and real .desktop files in a fake XDG folder for Linux. The one
test at the bottom reads this Mac's own /Applications and the real Xray.
"""
from __future__ import annotations

import dataclasses
import json
import os
import plistlib
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from xrayui.core import apps


# -- the data class and the rule ---------------------------------------------
def test_app_is_frozen_and_keeps_its_fields():
    app = apps.App(key="/Applications/Chrome.app", name="Chrome",
                   matchers=("/Applications/Chrome.app/",), icon="",
                   running=True)
    with pytest.raises(dataclasses.FrozenInstanceError):
        app.running = False  # type: ignore[misc]
    assert (app.key, app.name, app.matchers, app.icon, app.running,
            app.note) == ("/Applications/Chrome.app", "Chrome",
                          ("/Applications/Chrome.app/",), "", True, "")


def test_a_rule_names_every_matcher_of_every_app_in_one_list():
    chrome = apps.App("k1", "Chrome", ("/Applications/Chrome.app/",), "", True)
    firefox = apps.App("k2", "Firefox", ("/usr/bin/firefox",), "", False)
    wrapped = apps.App("k3", "Flatpak App", (), "", False, note="x")
    assert apps.process_rule([chrome, firefox, wrapped], "direct") == {
        "type": "field",
        "process": ["/Applications/Chrome.app/", "/usr/bin/firefox"],
        "outboundTag": "direct",
    }


def test_a_rule_with_nothing_to_name_is_no_rule():
    wrapped = apps.App("k", "Flatpak App", (), "", False, note="x")
    assert apps.process_rule([wrapped], "direct") is None
    assert apps.process_rule([], "direct") is None


def test_a_matcher_shared_by_two_apps_appears_once():
    first = apps.App("k1", "A", ("/usr/bin/tool",), "", True)
    second = apps.App("k2", "B", ("/usr/bin/tool",), "", False)
    assert apps.process_rule([first, second], "direct")["process"] == [
        "/usr/bin/tool"]


# -- the order ---------------------------------------------------------------
def test_running_apps_come_first_then_names_ignoring_case():
    running_b = apps.App("k2", "beta", (), "", True)
    idle_a = apps.App("k1", "Alpha", (), "", False)
    idle_z = apps.App("k3", "zeta", (), "", False)
    idle_a2 = apps.App("k4", "alpha", (), "", False)
    assert [a.key for a in apps._sort([idle_z, running_b, idle_a2, idle_a])] == [
        "k2", "k1", "k4", "k3"]


# -- macOS -------------------------------------------------------------------
def _bundle(root: Path, name: str, *, display: str = "", exe: str = "",
            icon: str | None = "", identifier: str = "") -> Path:
    """A bundle tree. `icon=None` writes no icon key at all; any other value
    is the CFBundleIconFile, and its .icns file is written only when the
    string does not already end in ".missing" (so a broken key can be faked)."""
    bundle = root / f"{name}.app"
    contents = bundle / "Contents"
    (contents / "Resources").mkdir(parents=True, exist_ok=True)
    data: dict = {}
    if display:
        data["CFBundleDisplayName"] = display
    if exe:
        data["CFBundleExecutable"] = exe
    if icon:
        data["CFBundleIconFile"] = icon
        if not icon.endswith(".missing"):
            (contents / "Resources" / f"{icon}.icns").write_bytes(b"icon")
    if identifier:
        data["CFBundleIdentifier"] = identifier
    (contents / "Info.plist").write_bytes(plistlib.dumps(data))
    return bundle


def test_macos_finds_apps_with_name_icon_and_folder_matcher(tmp_path):
    root = tmp_path / "Applications"
    _bundle(root, "Chrome", display="Google Chrome", exe="Google Chrome",
            icon="app")
    found = apps._macos_apps([root], running={"Google Chrome"})
    assert len(found) == 1
    app = found[0]
    assert app.name == "Google Chrome"
    assert app.matchers == (f"{root / 'Chrome.app'}/",)
    assert app.icon == str(root / "Chrome.app" / "Contents" / "Resources" / "app.icns")
    assert app.running is True
    assert app.note == ""


def test_macos_falls_back_to_the_bundle_name_and_a_missing_icon_is_empty(tmp_path):
    root = tmp_path / "Applications"
    _bundle(root, "Tool", exe="tool", icon="nope.missing")  # the key points nowhere
    _bundle(root, "Plain", exe="plain")  # no icon key at all
    found = {a.name: a for a in apps._macos_apps([root], running=set())}
    assert found["Tool"].name == "Tool"
    assert found["Tool"].icon == ""
    assert found["Plain"].icon == ""


def test_macos_reads_a_symlinked_bundle_as_its_real_folder(tmp_path):
    root = tmp_path / "Applications"
    real = _bundle(root, "Real", display="Real", exe="real")
    link = root / "Link.app"
    link.symlink_to(real)
    found = apps._macos_apps([root], running=set())
    assert [a.key for a in found] == [str(real.resolve())]  # one entry, resolved


def test_macos_reads_a_bundle_one_folder_below(tmp_path):
    root = tmp_path / "Applications"
    _bundle(root / "Studio", "Tizen", display="Tizen Studio", exe="tizen")
    found = apps._macos_apps([root], running=set())
    assert [a.name for a in found] == ["Tizen Studio"]


def test_macos_skips_a_broken_bundle_and_its_own_programs(tmp_path):
    root = tmp_path / "Applications"
    (root / "Broken.app" / "Contents").mkdir(parents=True)  # no Info.plist
    _bundle(root, "Good", display="Good", exe="good")
    _bundle(root, "sushTun", display="sushTun", exe="sushtun")
    found = apps._macos_apps([root], running=set())
    assert [a.name for a in found] == ["Good"]


def test_macos_safari_says_why_its_folder_cannot_recognise_it(tmp_path):
    root = tmp_path / "Applications"
    _bundle(root, "Safari", display="Safari", exe="Safari",
            identifier=apps._SAFARI_ID)
    app = apps._macos_apps([root], running=set())[0]
    assert app.note == apps.tr(apps.NOTE_SHARED_PROCESS)
    assert app.matchers  # the folder is still named; only the note says why


def test_macos_running_apps_are_matched_by_their_program_name(monkeypatch, tmp_path):
    # ps prints "pid <path to the program>"; only the last part is the name
    # an app's CFBundleExecutable holds.
    root = tmp_path / "Applications"
    _bundle(root, "Chrome", display="Google Chrome", exe="Google Chrome")
    monkeypatch.setattr(apps.proc, "run", lambda args, **_kw: types.SimpleNamespace(
        returncode=0,
        stdout="  123 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n"
               "  456 /sbin/launchd\n",
        stderr=""))
    found = apps._macos_apps([root], running=apps._running_basenames())
    assert [a.running for a in found] == [True]


def test_macos_a_failing_ps_leaves_running_false(monkeypatch):
    def fail(args, **_kw):
        return types.SimpleNamespace(returncode=1, stdout="", stderr="boom")

    monkeypatch.setattr(apps.proc, "run", fail)
    assert apps._running_basenames() == set()

    def timeout(args, **_kw):
        raise subprocess.TimeoutExpired(args, 10)

    monkeypatch.setattr(apps.proc, "run", timeout)
    assert apps._running_basenames() == set()


def test_macos_a_missing_folder_is_skipped_not_fatal(tmp_path):
    assert apps._macos_apps([tmp_path / "nowhere"], running=set()) == []


# -- Windows -----------------------------------------------------------------
_WIN_BLOB = json.dumps({
    "start": [
        {"Name": "Google Chrome",
         "Target": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
         "Icon": r"C:\Program Files\Google\Chrome\Application\chrome.exe,0"},
        {"Name": "Uninstall Google Chrome",
         "Target": r"C:\Program Files\Google\Chrome\Application\Uninstall\chrome.exe"},
        {"Name": "Notepad", "Target": r"C:\Windows\System32\notepad.exe"},
        {"Name": "Broken", "Target": ""},
        {"Name": "Edge",
         "Target": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
         "Icon": r"C:\icons\edge.ico,0"},
        {"Name": "Second Shortcut",
         "Target": r"C:\Program Files\Google\Chrome\Application\chrome.exe"},
    ],
    "running": [
        {"Name": "chrome",
         "Path": r"C:\Program Files\Google\Chrome\Application\chrome.exe"},
        {"Name": "Code",
         "Path": r"C:\Users\ada\AppData\Local\Programs\Microsoft VS Code\Code.exe"},
        {"Name": "NoPath", "Path": ""},
    ],
})


def test_windows_reads_shortcuts_and_running_processes():
    found = apps.parse_windows(_WIN_BLOB)
    assert [a.name for a in found] == ["Code", "Google Chrome", "Edge"]
    chrome = found[1]
    assert chrome.matchers == (
        "C:/Program Files/Google/Chrome/Application/chrome.exe",)  # forward slashes
    assert chrome.icon == r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    assert chrome.running is True
    assert found[0].running is True  # a running program with no shortcut
    assert found[2].running is False


def test_windows_skips_uninstallers_and_the_windows_folder():
    found = apps.parse_windows(_WIN_BLOB)
    names = {a.name for a in found}
    assert "Uninstall Google Chrome" not in names
    assert "Notepad" not in names  # C:\Windows\System32
    # One entry for a program two shortcuts point at.
    assert sum(1 for a in found if a.name == "Google Chrome") == 1


def test_windows_accepts_a_one_item_object_instead_of_a_list():
    blob = json.dumps({"start": {"Name": "X", "Target": r"C:\x.exe"}})
    found = apps.parse_windows(blob)
    assert [a.name for a in found] == ["X"]


def test_windows_bad_output_yields_nothing():
    assert apps.parse_windows("not json") == []
    assert apps.parse_windows("") == []
    assert apps.parse_windows("[]") == []
    assert apps.parse_windows("null") == []


def test_windows_a_failing_command_yields_nothing(monkeypatch):
    def fail(script, **_kw):
        return types.SimpleNamespace(returncode=1, stdout="", stderr="boom")

    monkeypatch.setattr(apps.proc, "powershell", fail)
    assert apps._read_windows_json() == ""

    def timeout(script, **_kw):
        raise subprocess.TimeoutExpired(script, 10)

    monkeypatch.setattr(apps.proc, "powershell", timeout)
    assert apps._read_windows_json() == ""


# -- Linux -------------------------------------------------------------------
def test_desktop_keys_keep_their_case_and_ignore_other_sections():
    text = ("# a comment\n"
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Firefox\n"
            "X-GNOME-FullName=Firefox Web\n"
            "[Desktop Action new-window]\n"
            "Name=New Window\n")
    assert apps.parse_desktop(text) == {"Type": "Application", "Name": "Firefox",
                                        "X-GNOME-FullName": "Firefox Web"}


def test_exec_program_drops_arguments_and_keeps_a_quoted_path():
    assert apps._exec_program("firefox %u") == "firefox"
    assert apps._exec_program("firefox --new-window %U") == "firefox"
    assert apps._exec_program('"/opt/My Apps/tool" --flag') == "/opt/My Apps/tool"
    assert apps._exec_program("") == ""


def test_linux_entries_become_apps_with_a_real_path(tmp_path, monkeypatch):
    xdg = tmp_path / "applications"
    xdg.mkdir()
    program = tmp_path / "tool"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    (xdg / "tool.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Real Tool\nExec=tool --x\n"
        f"Icon={program}\n", encoding="utf-8")
    found = apps._linux_apps([xdg], running={str(program.resolve())})
    assert len(found) == 1
    app = found[0]
    assert app.name == "Real Tool"
    assert app.matchers == (str(program.resolve()),)
    assert app.icon == str(program)
    assert app.running is True
    assert app.note == ""


def test_linux_skips_hidden_and_broken_entries(tmp_path, monkeypatch):
    xdg = tmp_path / "applications"
    xdg.mkdir()
    (xdg / "hidden.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Hidden\nExec=/bin/true\n"
        "NoDisplay=true\n", encoding="utf-8")
    (xdg / "case.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Case\nExec=/bin/true\n"
        "NoDisplay=True\nHidden=false\n", encoding="utf-8")
    (xdg / "missing.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Missing\n"
        "Exec=no-such-program-xyz\n", encoding="utf-8")
    (xdg / "noexec.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=No Exec\n", encoding="utf-8")
    (xdg / "notapp.desktop").write_text(
        "[Desktop Entry]\nType=Link\nName=A Link\nExec=/bin/true\n",
        encoding="utf-8")
    assert apps._linux_apps([xdg], running=set()) == []


def test_linux_a_wrapped_app_gets_a_note_instead_of_a_guess(tmp_path):
    xdg = tmp_path / "applications"
    xdg.mkdir()
    (xdg / "flatpak.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Flatpak App\n"
        "Exec=flatpak run org.example.App\n", encoding="utf-8")
    (xdg / "snap.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Snap App\n"
        "Exec=/snap/bin/hello\n", encoding="utf-8")
    found = apps._linux_apps([xdg], running=set())
    by_name = {a.name: a for a in found}
    assert by_name["Flatpak App"].matchers == ()
    assert "Flatpak" in by_name["Flatpak App"].note
    assert by_name["Snap App"].matchers == ()
    assert "Snap" in by_name["Snap App"].note


def test_linux_two_entries_of_one_program_are_listed_once(tmp_path, monkeypatch):
    xdg = tmp_path / "applications"
    xdg.mkdir()
    program = tmp_path / "tool"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    (xdg / "a.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=A\nExec=tool\n", encoding="utf-8")
    (xdg / "b.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=B\nExec={program}\n",
        encoding="utf-8")
    assert [a.name for a in apps._linux_apps([xdg], running=set())] == ["A"]


def test_linux_a_missing_folder_is_skipped_not_fatal(tmp_path):
    assert apps._linux_apps([tmp_path / "nowhere"], running=set()) == []


def test_linux_dirs_follow_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("XDG_DATA_DIRS", "/opt/extra:/usr/share")
    assert apps._linux_dirs()[0] == tmp_path / "xdg" / "applications"
    assert tmp_path / "xdg" / "applications" in apps._linux_dirs()
    assert Path("/opt/extra/applications") in apps._linux_dirs()
    assert Path("/usr/share/applications") in apps._linux_dirs()


# -- the user's own home, and list_apps itself -------------------------------
def test_the_home_is_the_elevated_users_not_root(monkeypatch, tmp_path):
    monkeypatch.setenv("PKEXEC_UID", "1000")
    monkeypatch.setitem(sys.modules, "pwd", types.SimpleNamespace(
        getpwuid=lambda uid: types.SimpleNamespace(pw_dir=str(tmp_path))
        if uid == 1000 else (_ for _ in ()).throw(KeyError(uid))))
    assert apps._user_home() == tmp_path
    monkeypatch.delenv("PKEXEC_UID")
    monkeypatch.setenv("SUDO_UID", "0")  # root elevated for itself: no session
    assert apps._user_home() == Path.home()


def test_list_apps_never_raises(monkeypatch):
    def explode():
        raise RuntimeError("no apps here")

    monkeypatch.setattr(apps, "_macos_apps", explode)
    monkeypatch.setattr(apps, "IS_MAC", True)
    monkeypatch.setattr(apps, "IS_WIN", False)
    monkeypatch.setattr(apps, "_macos_roots", lambda: [])
    assert apps.list_apps() == []


# -- this machine -------------------------------------------------------------
@pytest.mark.skipif(sys.platform != "darwin", reason="needs real /Applications")
def test_real_apps_are_found_and_every_matcher_is_an_existing_folder():
    started = time.perf_counter()
    found = apps.list_apps()
    elapsed = time.perf_counter() - started
    print(f"list_apps: {len(found)} apps in {elapsed:.3f} s")
    assert elapsed < 3.0, "the app list must come back in under 3 seconds"
    assert found, "this Mac has apps in /Applications"

    # Running first, then by name, case ignored.
    states = [a.running for a in found]
    assert states == sorted(states, reverse=True), "a stopped app comes before a running one"
    names = [a.name.casefold() for a in found if not a.running]
    assert names == sorted(names)

    seen: set[str] = set()
    for app in found:
        assert app.key not in seen, f"{app.name} is listed twice"
        seen.add(app.key)
        assert app.key and app.name
        assert app.icon == "" or Path(app.icon).is_file()
        if not app.note:
            assert app.matchers, f"{app.name} has neither a matcher nor a note"
            for matcher in app.matchers:
                assert matcher.endswith("/"), matcher
                assert Path(matcher).is_dir(), f"{matcher} is not a folder"


@pytest.mark.skipif(sys.platform != "darwin", reason="needs real /Applications")
def test_the_rule_of_the_real_apps_passes_the_real_xray(tmp_path, monkeypatch):
    if not apps.list_apps():
        pytest.skip("no apps to name")
    from xrayui.core import xraycheck

    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    rule = apps.process_rule(apps.list_apps(), "direct")
    assert rule is not None
    assert xraycheck.check_rules([rule]) is None


@pytest.mark.skipif(sys.platform != "darwin", reason="needs the real xray binary")
def test_the_rule_of_the_real_apps_passes_the_real_xray_twice_over(tmp_path,
                                                                    monkeypatch):
    # The rule must not depend on the order list_apps() happened to return:
    # reversing the apps must give the same rule with the names reversed.
    from xrayui.core import xraycheck

    monkeypatch.setattr(xraycheck.paths, "state_dir", lambda: tmp_path)
    found = apps.list_apps()
    rule = apps.process_rule(found, "direct")
    assert rule is not None
    again = apps.process_rule(list(reversed(found)), "direct")
    assert again is not None
    assert again["process"] == list(reversed(rule["process"]))
    assert xraycheck.check_rules([again]) is None


@pytest.mark.skipif(sys.platform != "darwin", reason="needs real /Applications")
def test_our_own_programs_are_never_listed():
    names = {a.name.casefold() for a in apps.list_apps()}
    exes = {Path(m).name.casefold() for a in apps.list_apps() for m in a.matchers}
    assert not (names & {name.casefold() for name in apps._OWN_EXES})
    assert not (exes & set(apps._OWN_EXES))
