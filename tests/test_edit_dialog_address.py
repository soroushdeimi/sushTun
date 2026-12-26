"""The address box holds a name or an IP, and nothing that can never resolve."""
from __future__ import annotations

import os

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from xrayui.core.profiles import Profile  # noqa: E402
from xrayui.ui.dialogs import _endpoint_error  # noqa: E402


def _server(address: str) -> Profile:
    return Profile(uid="a", protocol="vless", address=address, port=443, id="x")


@pytest.mark.parametrize("address", ["example.com:443", "192.0.2.7:443", "[2001:db8::1",
                                     "[2001:db8::1]:443"])
def test_a_port_or_half_an_ipv6_address_is_refused(address):
    # Saved as typed, and the server never connected.
    assert _endpoint_error(_server(address))


@pytest.mark.parametrize("address", ["example.com", "192.0.2.7", "2001:db8::1",
                                     "[2001:db8::1]", "fe80::1%12"])
def test_names_and_addresses_are_kept(address):
    assert _endpoint_error(_server(address)) == ""
