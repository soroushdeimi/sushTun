"""The widget style the app runs with."""
from __future__ import annotations

import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

from xrayui.ui import app as app_mod  # noqa: E402


class _App:
    style = ""

    def setStyle(self, name):
        self.style = name


@pytest.mark.parametrize("platform,style", [("win32", "Fusion"), ("linux", ""), ("darwin", "")])
def test_windows_does_not_keep_its_native_widget_style(monkeypatch, platform, style):
    # Qt's "windows11" style draws over the app's theme: a selected table row
    # came out in separate pieces with its text cut off.
    monkeypatch.setattr(app_mod.sys, "platform", platform)
    app = _App()
    app_mod.set_widget_style(app)
    assert app.style == style
