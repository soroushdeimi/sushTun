"""What a typed site address becomes."""
from __future__ import annotations

from xrayui.core import siteroutes


def test_a_port_is_not_part_of_the_site():
    # Saved as domain:example.com:443, which no request ever matches.
    assert siteroutes.normalise_domains(["example.com:443", "domain:example.org:80"]) == [
        "domain:example.com", "domain:example.org"]
