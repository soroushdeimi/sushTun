"""An international domain typed by the user must match what a browser sends."""
from __future__ import annotations

from xrayui.core import render


def test_rules_and_dns_carry_the_punycode_name():
    # Xray compares bytes, and the request says xn--..., so a Persian name
    # written as typed never matched anything.
    cfg = {
        "routing": {"rules": [{"domain": [
            "domain:کیهان.ایران", "full:www.کیهان.com", "geosite:ir",
            "domain:example.com", "keyword:کیهان"]}]},
        "dns": {"servers": ["1.1.1.1", {"domains": ["domain:کیهان.ایران"]}]},
    }
    render._ascii_domains(cfg)
    name = "domain:xn--mgb6db50buf.xn--mgba3a4f16a"
    assert cfg["routing"]["rules"][0]["domain"] == [
        name, "full:www.xn--mgb6db50buf.com", "geosite:ir", "domain:example.com",
        "keyword:کیهان"]
    assert cfg["dns"]["servers"][1]["domains"] == [name]
