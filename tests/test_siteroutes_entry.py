"""What a typed site address becomes."""
from __future__ import annotations

import pytest

from xrayui.core import siteroutes


def _rules_for(sites: list[str]) -> list[dict]:
    items = [{"target": "direct", "domains": sites, "enabled": True}]
    routes, _warnings = siteroutes.prepare(items, {}.get)
    rules, _warnings = siteroutes.apply({}, routes, None, None)
    return rules


def test_a_port_is_not_part_of_the_site():
    # Saved as domain:example.com:443, which no request ever matches.
    assert siteroutes.normalise_domains(["example.com:443", "domain:example.org:80"]) == [
        "domain:example.com", "domain:example.org"]


@pytest.mark.parametrize(("entry", "address"), [
    ("192.0.2.7", "192.0.2.7"),
    ("full:192.0.2.7", "192.0.2.7"),
    ("192.0.2.0/24", "192.0.2.0/24"),
    ("2001:db8::1", "2001:db8::1"),
    ("https://[2001:db8::1]/x", "2001:db8::1"),
    ("https://[2001:db8::1]:8443/x", "2001:db8::1"),
])
def test_an_address_makes_an_ip_rule(entry, address):
    assert _rules_for([entry]) == [{"type": "field", "ip": [address], "outboundTag": "direct"}]


def test_names_and_addresses_get_separate_rules():
    assert _rules_for(["example.com", "192.0.2.7"]) == [
        {"type": "field", "domain": ["domain:example.com"], "outboundTag": "direct"},
        {"type": "field", "ip": ["192.0.2.7"], "outboundTag": "direct"},
    ]


@pytest.mark.parametrize("entry", ["192.0.2.0/255.255.255.0", "fe80::1%12"])
def test_a_form_xray_cannot_read_never_becomes_an_ip_rule(entry):
    # ipaddress takes both; one such ip rule makes Xray refuse the whole config.
    assert not any("ip" in rule for rule in _rules_for([entry]))
