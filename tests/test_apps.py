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
    bundle = root / "Chrome.app"
    found = apps._macos_apps([root], running={f"{bundle.resolve()}/Contents/MacOS/Google Chrome"})
    assert len(found) == 1
    app = found[0]
    assert app.name == "Google Chrome"
    assert app.matchers == (f"{bundle.resolve()}/",)
    assert app.icon == str(bundle / "Contents" / "Resources" / "app.icns")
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


def test_macos_an_unrecognisable_bundle_gets_a_note_and_no_matcher(tmp_path):
    root = tmp_path / "Applications"
    _bundle(root, "Safari", display="Safari", exe="Safari",
            identifier=apps._SAFARI_ID)
    _bundle(root, "Site", display="My Site", exe="My Site",
            identifier=apps._CHROME_WEB_APP_ID + "abc123")
    found = {a.name: a for a in apps._macos_apps([root], running=set())}
    assert found["Safari"].matchers == ()
    assert found["Safari"].note == apps.NOTE_SHARED_PROCESS
    assert found["My Site"].matchers == ()
    assert found["My Site"].note == apps.NOTE_CHROME_WEB_APP


def test_macos_running_is_the_whole_path_not_the_program_name(monkeypatch, tmp_path):
    # Two bundles can ship a program of the same name; only the path says
    # which one is running.
    root = tmp_path / "Applications"
    _bundle(root, "One", display="One", exe="Electron")
    _bundle(root, "Two", display="Two", exe="Electron")
    monkeypatch.setattr(apps.proc, "run", lambda args, **_kw: types.SimpleNamespace(
        returncode=0,
        stdout="  123 " + str((root / "Two.app").resolve())
               + "/Contents/MacOS/Electron\n  456 /sbin/launchd\n",
        stderr=""))
    found = {a.name: a for a in apps._macos_apps([root], running=apps._running_paths())}
    assert found["One"].running is False
    assert found["Two"].running is True


def test_macos_a_failing_ps_leaves_running_false(monkeypatch):
    def fail(args, **_kw):
        return types.SimpleNamespace(returncode=1, stdout="", stderr="boom")

    monkeypatch.setattr(apps.proc, "run", fail)
    assert apps._running_paths() == set()

    def timeout(args, **_kw):
        raise subprocess.TimeoutExpired(args, 10)

    monkeypatch.setattr(apps.proc, "run", timeout)
    assert apps._running_paths() == set()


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
    by_name = {a.name: a for a in found}
    assert set(by_name) == {"Code", "Google Chrome", "Edge"}
    chrome = by_name["Google Chrome"]
    # Forward slashes, the form the docs ask for.
    assert chrome.matchers == (
        "C:/Program Files/Google/Chrome/Application/chrome.exe",)
    assert chrome.icon == r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    assert chrome.running is True
    assert by_name["Code"].running is True  # a running program with no shortcut
    assert by_name["Edge"].running is False


def test_windows_skips_uninstallers_and_the_windows_folder():
    found = apps.parse_windows(_WIN_BLOB)
    names = {a.name for a in found}
    assert "Uninstall Google Chrome" not in names
    assert "Notepad" not in names  # C:\Windows\System32
    # One entry for a program two shortcuts point at.
    assert sum(1 for a in found if a.name == "Google Chrome") == 1


def test_windows_the_matcher_carries_the_disks_own_case(monkeypatch):
    # A shortcut may say c:\tools\tool.exe while Xray sees C:\Tools\Tool.exe,
    # and a matcher is compared case-sensitively -- so the disk's own case
    # goes into the matcher, while `key` stays the shortcut's folded path.
    blob = json.dumps({
        "start": [{"Name": "Tool", "Target": r"c:\tools\tool.exe", "Icon": ""}],
        "running": [{"Name": "Tool", "Path": r"C:\Tools\Tool.exe"}],
    })
    monkeypatch.setattr(apps, "IS_WIN", True)
    # What the disk spells this program, in place of Path.resolve()'s answer.
    disk = {"c:/tools/tool.exe": "C:/Tools/Tool.exe"}
    monkeypatch.setattr(apps, "_disk_case", lambda path: disk.get(path, path))
    found = apps.parse_windows(blob)
    assert found[0].matchers == ("C:/Tools/Tool.exe",)
    assert found[0].key == "c:/tools/tool.exe"  # what the settings save
    assert found[0].running is True


def test_windows_the_disk_case_comes_from_the_resolved_path(monkeypatch, tmp_path):
    # Path.resolve() gives the disk's own case on Windows, which is what a
    # case-sensitive matcher needs; the shortcut's own text has none.
    real = tmp_path / "Tools" / "Tool.exe"
    real.parent.mkdir()
    real.write_bytes(b"MZ")
    monkeypatch.setattr(apps, "IS_WIN", True)
    assert apps._disk_case(str(real)) == str(real)
    # resolve() drops the trailing slash of a folder; the matcher needs it back.
    assert apps._disk_case(str(real.parent) + "\\") == str(real.parent) + "/"
    monkeypatch.setattr(apps, "IS_WIN", False)
    # Off Windows nothing is resolved: the path only gets the docs' slashes.
    assert apps._disk_case(str(real)) == str(real).replace(os.sep, "/")


def test_windows_reads_a_launcher_shortcut_as_the_folder_it_runs(monkeypatch):
    # Discord and Slack point at Update.exe --processStart Discord.exe; the
    # app lives in a versioned folder under it.
    blob = json.dumps({
        "start": [{"Name": "Discord",
                   "Target": r"C:\Users\ada\AppData\Local\Discord\Update.exe",
                   "Arguments": "--processStart Discord.exe", "Icon": ""}],
    })
    monkeypatch.setattr(apps, "IS_WIN", False)  # the fake paths resolve nowhere
    found = apps.parse_windows(blob)
    assert len(found) == 1
    app = found[0]
    assert app.name == "Discord"
    assert app.matchers == ("C:/Users/ada/AppData/Local/Discord/",)
    assert app.running is False


def test_windows_a_launcher_app_is_named_by_its_folder_running_or_not(monkeypatch):
    # FIX2 2: the version folder under the launcher changes with every update,
    # so the matcher is always the launcher's folder -- whether it runs now or
    # not, and no matter which version folder the running program is in.
    launcher = {"Name": "Discord",
                "Target": r"C:\Users\ada\AppData\Local\Discord\Update.exe",
                "Arguments": "--processStart Discord.exe", "Icon": ""}
    monkeypatch.setattr(apps, "IS_WIN", False)
    folder = "C:/Users/ada/AppData/Local/Discord/"
    for version in ("app-1.2.3", "app-9.9.9"):
        stopped = apps.parse_windows(json.dumps({"start": [launcher]}))[0]
        running = apps.parse_windows(json.dumps({
            "start": [launcher],
            "running": [{"Name": "Discord",
                         "Path": rf"C:\Users\ada\AppData\Local\Discord\{version}\Discord.exe"}],
        }))[0]
        assert stopped.matchers == (folder,)
        assert running.matchers == (folder,)
        assert stopped.running is False and running.running is True


def test_windows_a_launcher_app_has_the_same_key_running_or_not(monkeypatch):
    # The key is what the user's settings save, so it must not change when
    # the app starts: the version folder under the launcher is not the key.
    launcher = {"Name": "Discord",
                "Target": r"C:\Users\ada\AppData\Local\Discord\Update.exe",
                "Arguments": "--processStart Discord.exe", "Icon": ""}
    monkeypatch.setattr(apps, "IS_WIN", False)
    stopped = apps.parse_windows(json.dumps({"start": [launcher]}))[0]
    running = apps.parse_windows(json.dumps({
        "start": [launcher],
        "running": [{"Name": "Discord",
                     "Path": r"C:\Users\ada\AppData\Local\Discord\app-1.2.3\Discord.exe"}],
    }))[0]
    assert (stopped.key, stopped.matchers, stopped.name) == \
           (running.key, running.matchers, running.name)
    assert running.running is True and stopped.running is False


def test_windows_every_running_program_of_a_launcher_is_that_app(monkeypatch):
    # Update.exe and a helper under the folder are parts of Discord, not two
    # more apps.
    blob = json.dumps({
        "start": [{"Name": "Discord",
                   "Target": r"C:\Users\ada\AppData\Local\Discord\Update.exe",
                   "Arguments": "--processStart Discord.exe", "Icon": ""}],
        "running": [
            {"Name": "Discord",
             "Path": r"C:\Users\ada\AppData\Local\Discord\app-1.2.3\Discord.exe"},
            {"Name": "Update",
             "Path": r"C:\Users\ada\AppData\Local\Discord\Update.exe"},
            {"Name": "helper",
             "Path": r"C:\Users\ada\AppData\Local\Discord\app-1.2.3\helper.exe"},
            {"Name": "Elsewhere",
             "Path": r"C:\Users\ada\AppData\Local\Other\other.exe"},
        ],
    })
    monkeypatch.setattr(apps, "IS_WIN", False)
    found = apps.parse_windows(blob)
    assert [a.name for a in found] == ["Discord", "Elsewhere"]
    assert found[0].running is True


def test_windows_a_running_only_app_is_matched_by_the_path_it_was_given(monkeypatch):
    # FIX3 2: with no shortcut there is nothing to key on but the path the
    # process list gave, and the matcher is that path as the disk spells it --
    # the folded text would never match.
    blob = json.dumps({"running": [
        {"Name": "Code", "Path": r"c:\users\ada\AppData\Local\Programs\Code\Code.exe"}]})
    monkeypatch.setattr(apps, "IS_WIN", True)
    disk = {r"c:\users\ada\appdata\local\programs\code\code.exe":
            r"C:\Users\ada\AppData\Local\Programs\Code\Code.exe"}
    monkeypatch.setattr(apps, "_disk_case",
                        lambda path: disk.get(path.lower(), path))
    found = apps.parse_windows(blob)
    assert found[0].matchers == ("C:\\Users\\ada\\AppData\\Local\\Programs\\"
                                 "Code\\Code.exe",)
    assert found[0].running is True


def test_windows_a_running_only_app_is_keyed_by_the_folded_path(monkeypatch):
    # FIX3 3: the key is the case-folded path, like every other app's, because
    # the user's settings save it and the disk's case may change under it.
    blob = json.dumps({"running": [
        {"Name": "Code", "Path": r"C:\Users\ada\AppData\Local\Programs\Code\Code.exe"}]})
    monkeypatch.setattr(apps, "IS_WIN", True)
    found = apps.parse_windows(blob)
    assert found[0].key == "c:/users/ada/appdata/local/programs/code/code.exe"


def test_windows_a_shortcut_with_other_arguments_is_left_alone():
    # --processStart names the program a launcher runs; another flag does not.
    assert apps._process_start(r"C:\Tools\tool.exe", "--verbose") == ""
    blob = json.dumps({"start": [
        {"Name": "Plain", "Target": r"C:\Tools\tool.exe",
         "Arguments": "--verbose", "Icon": ""}]})
    assert apps.parse_windows(blob)[0].matchers == ("C:/Tools/tool.exe",)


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


def test_linux_entries_become_apps_with_their_own_folder(tmp_path, monkeypatch):
    # A program outside the shared folders is named by its own folder, so a
    # helper it starts is recognised too.
    xdg = tmp_path / "applications"
    xdg.mkdir()
    folder = tmp_path / "myapp"
    folder.mkdir()
    program = folder / "tool"
    program.write_bytes(b"\x7fELF")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    (xdg / "tool.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Real Tool\nExec=tool --x\n"
        f"Icon={program}\n", encoding="utf-8")
    found = apps._linux_apps([xdg], running={str(program)})
    assert len(found) == 1
    app = found[0]
    assert app.name == "Real Tool"
    assert app.matchers == (f"{folder.resolve()}/",)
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


def test_linux_two_entries_of_one_program_are_listed_once(tmp_path, monkeypatch):
    xdg = tmp_path / "applications"
    xdg.mkdir()
    folder = tmp_path / "myapp"
    folder.mkdir()
    program = folder / "tool"
    program.write_bytes(b"\x7fELF")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    (xdg / "a.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=A\nExec=tool\n", encoding="utf-8")
    (xdg / "b.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=B\nExec={program}\n",
        encoding="utf-8")
    assert [a.name for a in apps._linux_apps([xdg], running=set())] == ["A"]


def test_linux_a_shared_program_is_named_by_its_path(tmp_path, monkeypatch):
    # /usr/bin/tool is a real program in a folder every program shares: its
    # own path is the only thing that names it.
    xdg = tmp_path / "applications"
    xdg.mkdir()
    shared = tmp_path / "usr" / "bin"
    shared.mkdir(parents=True)
    tool = shared / "tool"
    tool.write_bytes(b"\x7fELF")
    tool.chmod(0o755)
    monkeypatch.setattr(apps, "_SHARED_DIRS", {str(tool.parent)})
    (xdg / "tool.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=Shared\nExec={tool}\n",
        encoding="utf-8")
    found = apps._linux_apps([xdg], running=set())
    assert [a.matchers for a in found] == [(str(tool.resolve()),)]
    assert found[0].note == ""


def test_linux_a_script_in_a_shared_folder_gets_a_note(tmp_path, monkeypatch):
    # google-chrome-stable and many others are shell scripts that start
    # another program, so their own path never matches.
    xdg = tmp_path / "applications"
    xdg.mkdir()
    shared = tmp_path / "usr" / "bin"
    shared.mkdir(parents=True)
    script = shared / "google-chrome-stable"
    script.write_text("#!/bin/sh\nexec /opt/google/chrome/chrome \"$@\"\n",
                      encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setattr(apps, "_SHARED_DIRS", {str(script.parent)})
    (xdg / "chrome.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=Chrome\n"
        f"Exec={script} %U\n", encoding="utf-8")
    found = apps._linux_apps([xdg], running=set())
    assert len(found) == 1
    assert found[0].matchers == ()
    assert found[0].note == apps.NOTE_SCRIPT


def test_linux_env_and_field_codes_are_stepped_over(tmp_path):
    # "env BAMF_DESKTOP_FILE_HINT=... /snap/bin/firefox %u" starts firefox,
    # not env; and flatpak run <id> is a wrapper either way.
    assert apps._exec_program("env BAMF_DESKTOP_FILE_HINT=/x /snap/bin/firefox %u") \
        == "/snap/bin/firefox"
    assert apps._exec_program("firefox %u") == "firefox"
    assert apps._exec_program('"/opt/My Apps/tool" --flag') == "/opt/My Apps/tool"
    assert apps._exec_program("flatpak run org.example.App") == "flatpak"
    assert apps._exec_program("") == ""
    assert apps._store_kind("/usr/bin/flatpak") == "Flatpak"
    assert apps._store_kind("flatpak") == "Flatpak"
    assert apps._store_kind("/var/lib/flatpak/exports/bin/x") == "Flatpak"
    assert apps._store_kind("/snap/bin/firefox") == "Snap"
    assert apps._store_kind("snap") == "Snap"
    assert apps._store_kind("/usr/bin/firefox") == ""


def test_linux_a_wrapper_gets_its_own_note(tmp_path):
    xdg = tmp_path / "applications"
    xdg.mkdir()
    (xdg / "flatpak.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Flatpak App\n"
        "Exec=/usr/bin/flatpak run org.example.App\n", encoding="utf-8")
    (xdg / "env.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Env Snap\n"
        "Exec=env BAMF_DESKTOP_FILE_HINT=/x /snap/bin/firefox %u\n",
        encoding="utf-8")
    by_name = {a.name: a for a in apps._linux_apps([xdg], running=set())}
    assert by_name["Flatpak App"].note == apps.NOTE_FLATPAK
    assert by_name["Env Snap"].note == apps.NOTE_SNAP
    assert by_name["Flatpak App"].matchers == ()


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


def test_the_windows_script_skips_one_shortcut_not_all_of_them():
    """Inside ForEach-Object `continue` ends the whole script without a word,
    so one shortcut with no target left the list empty."""
    piped = apps._WINDOWS_PS.split("$start = ", 1)[1]
    code = "\n".join(line.split("#")[0] for line in piped.splitlines())
    assert "if (-not $link.TargetPath) { return }" in code
    assert "continue" not in code


def test_windows_documents_are_no_apps_and_a_plain_icon_is_the_programs_own():
    def link(name, target, icon):
        return {"Name": name, "Target": target, "Arguments": "", "Icon": icon}

    found = apps._windows_apps_from({
        "start": [link("Manual", "C:\\App\\help.chm", ",0"),
                  link("Site", "C:\\App\\site.url", ",0"),
                  link("App", "C:\\App\\App.exe", ",0"),
                  link("Var", "C:\\Var\\Var.exe", "%ProgramFiles%\\Var\\v.ico,0"),
                  link("Own", "C:\\Own\\Own.exe", "C:\\Own\\own.ico,0")],
        "running": [{"Name": "setup", "Path": "C:\\Tmp\\setup.tmp"},
                    {"Name": "bare", "Path": "C:\\Bare\\bare.exe"}]})
    assert {a.name: a.icon for a in found} == {
        "App": "C:\\App\\App.exe", "Var": "C:\\Var\\Var.exe",
        "Own": "C:\\Own\\own.ico", "bare": "C:\\Bare\\bare.exe"}
