"""Fields fill their row whatever the platform style asks for."""
from __future__ import annotations

import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFormLayout, QProxyStyle, QStyle  # noqa: E402

from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.ui.dialogs import ProfileEditDialog  # noqa: E402
from xrayui.ui.masque_dialog import MasquePanel  # noqa: E402


class _MacForms(QProxyStyle):
    """What the macOS style answers: fields stay at their size hint."""

    def styleHint(self, hint, option=None, widget=None, data=None):  # noqa: N802
        if hint == QStyle.SH_FormLayoutFieldGrowthPolicy:
            return QFormLayout.FieldsStayAtSizeHint.value
        return super().styleHint(hint, option, widget, data)


@pytest.fixture
def mac_style():
    app = QApplication.instance() or QApplication([])
    before = app.style().objectName()
    app.setStyle(_MacForms("fusion"))
    yield app
    app.setStyle(before or "fusion")


@pytest.mark.parametrize("build", [
    lambda: ProfileEditDialog(Profile(name="a", address="203.0.113.10", port=443,
                                      id="0" * 36)),
    lambda: MasquePanel(),
], ids=["server", "masque"])
def test_every_form_lets_its_fields_grow(mac_style, build):
    widget = build()
    forms = widget.findChildren(QFormLayout)
    assert forms
    assert {f.fieldGrowthPolicy() for f in forms} == {QFormLayout.AllNonFixedFieldsGrow}
    widget.deleteLater()
