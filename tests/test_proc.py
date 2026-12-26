"""The subprocess helpers."""
from __future__ import annotations

import sys

import pytest

from xrayui.core import proc


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell")
def test_powershell_output_keeps_names_outside_the_ansi_code_page():
    # Adapter, Wi-Fi and program names, and a user's own folder, are read this
    # way. They came back as "??" or as other characters.
    name = "شبکه café™"
    assert proc.ps_lines("$env:NAME", env={"NAME": name}) == [name]
