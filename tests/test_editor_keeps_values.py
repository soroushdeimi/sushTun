"""Opening a server and pressing Save changes nothing."""
from __future__ import annotations

import json
import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.ui.dialogs import ProfileEditDialog  # noqa: E402

_ID = "11111111-2222-4333-8444-555555555555"


@pytest.mark.parametrize("fields", [
    # Names Xray accepts that the drop-downs do not list.
    {"protocol": "shadowsocks", "ss_method": "chacha20-poly1305"},
    {"protocol": "vmess", "vmess_security": "Auto"},
    {"protocol": "vless", "network": "raw"},
    {"protocol": "vless"},
], ids=["ss-method", "vmess-security", "network", "no-ss-method"])
def test_save_without_a_change_keeps_every_field(fields):
    QApplication.instance() or QApplication([])
    before = Profile(name="a", address="203.0.113.9", port=443, id=_ID, **fields)
    expected = before.to_dict()
    dlg = ProfileEditDialog(before)
    dlg._save()
    assert dlg.result_profile().to_dict() == expected
    dlg.deleteLater()


@pytest.mark.parametrize("raw", [
    {"port": 70000}, {"port": 0}, {"protocol": "xyz"},
    {"address": "https://a.example.com/"}, {"address": "a b.example.com"},
], ids=["port-high", "port-zero", "protocol", "url", "space"])
def test_a_server_that_can_never_be_reached_is_not_saved(raw, monkeypatch):
    QApplication.instance() or QApplication([])
    said: list = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[2]))
    good = Profile(name="a", address="203.0.113.9", port=443, id=_ID)
    dlg = ProfileEditDialog(good)
    dlg.tabs.setCurrentIndex(1)
    dlg.raw.setPlainText(json.dumps({**good.to_dict(), **raw}))
    dlg._save()
    assert said and dlg.result() != dlg.DialogCode.Accepted
    dlg.deleteLater()
