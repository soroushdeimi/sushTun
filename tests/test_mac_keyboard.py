"""macOS: the window that runs as root types in the user's languages."""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("pwd")

from xrayui import __main__ as main_mod  # noqa: E402
from xrayui.core import mac_keyboard as kb  # noqa: E402

US = {"InputSourceKind": "Keyboard Layout", "KeyboardLayout Name": "US", "KeyboardLayout ID": 0}
FA = {"InputSourceKind": "Keyboard Layout", "KeyboardLayout Name": "Persian-ISIRI 2901",
      "KeyboardLayout ID": -2901}
METHOD = {"InputSourceKind": "Keyboard Input Method", "Bundle ID": "com.example.evil"}


@pytest.fixture
def mac(monkeypatch, tmp_path):
    ran = []
    user, root = tmp_path / "user", tmp_path / "root"
    (user / "Library/Preferences").mkdir(parents=True)
    monkeypatch.setattr(kb.sys, "platform", "darwin")
    monkeypatch.setattr(kb.os, "geteuid", lambda: 0)
    monkeypatch.setenv("SUDO_UID", "501")
    monkeypatch.setattr(kb.pwd, "getpwuid",
                        lambda uid: SimpleNamespace(pw_dir=str(user if uid else root)))
    monkeypatch.setattr(kb.proc, "run",
                        lambda args, **kw: ran.append((args, kw)) or SimpleNamespace(returncode=0))
    file = user / "Library/Preferences/com.apple.HIToolbox.plist"

    def save(**keys):
        file.write_bytes(plistlib.dumps(keys))
    return SimpleNamespace(ran=ran, save=save, file=file, root=root)


def written(mac):
    return {args[3]: [plistlib.loads(f"<plist>{x}</plist>".encode()) for x in args[5:]]
            for args, _kw in mac.ran}


def test_the_users_layouts_go_to_root(mac):
    mac.save(AppleEnabledInputSources=[METHOD, US, FA], AppleSelectedInputSources=[FA])
    assert kb.adopt_users_layouts() is True
    # Layouts only: an input method is a program, and root runs none for a user.
    assert written(mac) == {"AppleEnabledInputSources": [US, FA],
                            "AppleSelectedInputSources": [FA]}
    assert all(kw["env"]["HOME"] == str(mac.root) for _args, kw in mac.ran)


@pytest.mark.parametrize("keys", [
    {}, {"AppleEnabledInputSources": "no"}, {"AppleEnabledInputSources": [METHOD, 3, {}]},
    {"AppleEnabledInputSources": [{**US, "KeyboardLayout ID": "0"}]},
    {"AppleEnabledInputSources": [{**US, "KeyboardLayout Name": "x" * 101}]}])
def test_nothing_usable_changes_nothing(mac, keys):
    mac.save(**keys)
    assert kb.adopt_users_layouts() is False
    assert mac.ran == []


def test_a_name_cannot_break_out_of_its_xml(mac):
    odd = {**US, "KeyboardLayout Name": "</string><evil/>&"}
    mac.save(AppleEnabledInputSources=[odd])
    kb.adopt_users_layouts()
    assert written(mac)["AppleEnabledInputSources"] == [odd]


def test_a_link_or_a_broken_file_is_refused_without_a_crash(mac, tmp_path):
    other = tmp_path / "other.plist"
    other.write_bytes(plistlib.dumps({"AppleEnabledInputSources": [US]}))
    mac.file.symlink_to(other)
    assert kb.adopt_users_layouts() is False
    mac.file.unlink()
    mac.file.write_bytes(b"not a plist")
    assert kb.adopt_users_layouts() is False
    mac.file.unlink()
    os.mkfifo(mac.file)
    assert kb.adopt_users_layouts() is False
    assert mac.ran == []


def test_not_root_or_no_user_does_nothing(mac, monkeypatch):
    mac.save(AppleEnabledInputSources=[US])
    monkeypatch.setenv("SUDO_UID", "0")
    assert kb.adopt_users_layouts() is False
    monkeypatch.delenv("SUDO_UID")
    assert kb.adopt_users_layouts() is False
    monkeypatch.setenv("SUDO_UID", "501")
    monkeypatch.setattr(kb.os, "geteuid", lambda: 501)
    assert kb.adopt_users_layouts() is False
    assert mac.ran == []


def test_it_runs_before_the_window_starts(monkeypatch):
    from tests.test_main import _stub_common
    from xrayui.ui import app

    _stub_common(monkeypatch, ["sushtun"])
    order = []
    monkeypatch.setattr(main_mod.sys, "platform", "darwin")
    monkeypatch.setattr(kb, "adopt_users_layouts", lambda: order.append("keyboard"))
    monkeypatch.setattr(app, "run", lambda *a, **k: order.append("window") or 0)
    assert main_mod.main() == 0
    assert order == ["keyboard", "window"]


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS defaults")
def test_defaults_reads_the_fragments_as_dictionaries(tmp_path):
    domain = str(tmp_path / "probe")
    subprocess.run(["/usr/bin/defaults", "write", domain, "List", "-array",
                    kb._xml("Persian-ISIRI 2901", -2901), kb._xml("US", 0)], check=True)
    saved = plistlib.loads((tmp_path / "probe.plist").read_bytes())
    assert saved["List"] == [FA, US]
