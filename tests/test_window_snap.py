"""The frameless window on Windows keeps the system's snapping."""
from __future__ import annotations

import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ctypes import addressof, wintypes  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from xrayui.ui import main_window as mw  # noqa: E402
from xrayui.ui import titlebar  # noqa: E402

WM_NCCALCSIZE = 0x0083


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_window_asks_windows_for_a_frame_it_can_snap(qapp, monkeypatch):
    # Without WS_THICKFRAME, Win+Left, Win+Right and dragging to a screen
    # edge did nothing.
    asked = []
    monkeypatch.setattr(titlebar, "allow_snap", asked.append)
    monkeypatch.setattr(mw.Connection, "recover_if_stale", lambda self, **kw: False)
    monkeypatch.setattr(mw.sys, "platform", "win32")
    window = mw.MainWindow(elevated=True)
    window.show()
    assert asked == [int(window.winId())]

    # ...and keeps drawing it itself: the whole frame stays client area.
    msg = wintypes.MSG()
    msg.message, msg.wParam = WM_NCCALCSIZE, 1
    assert window.nativeEvent(b"windows_generic_MSG", addressof(msg)) == (True, 0)
    msg.message = 0x0200  # any other message is Qt's business
    assert window.nativeEvent(b"windows_generic_MSG", addressof(msg))[0] is False
    window.close()
