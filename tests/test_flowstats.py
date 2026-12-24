"""core/flowstats.py: Xray's own outbound counters, read twice.

`parse()` takes the `statsquery` answer as it comes and gives (up, down)
bytes per outbound tag; `Rates` turns two readings into Mbit/s per tag. Every
number here comes from running the code: 1 000 000 bytes in one second is
8 Mbit/s, and nothing else is assumed.
"""
from __future__ import annotations

import types

import pytest

from xrayui.core import flowstats, metrics


def _stat(name: str, value) -> dict:
    return {"name": name, "value": value}


# -- parse ------------------------------------------------------------------
def test_parse_reads_both_directions_of_one_tag():
    data = {"stat": [_stat("outbound>>>proxy>>>traffic>>>uplink", 100),
                     _stat("outbound>>>proxy>>>traffic>>>downlink", 900)]}
    assert flowstats.parse(data) == {"proxy": (100, 900)}


def test_parse_adds_a_tag_seen_twice():
    data = {"stat": [_stat("outbound>>>proxy>>>traffic>>>uplink", 100),
                     _stat("outbound>>>proxy>>>traffic>>>downlink", 900),
                     _stat("outbound>>>proxy>>>traffic>>>uplink", 50),
                     _stat("outbound>>>proxy>>>traffic>>>downlink", 25)]}
    assert flowstats.parse(data) == {"proxy": (150, 925)}


def test_parse_keeps_every_tag_apart():
    data = {"stat": [_stat("outbound>>>proxy>>>traffic>>>downlink", 10),
                     _stat("outbound>>>direct>>>traffic>>>downlink", 20),
                     _stat("outbound>>>sites-u1>>>traffic>>>uplink", 30)]}
    assert flowstats.parse(data) == {"proxy": (0, 10), "direct": (0, 20),
                                     "sites-u1": (30, 0)}


def test_parse_ignores_the_inbound_counters():
    """The inbound ones are the whole tunnel's, not one line's: the status
    card reads them elsewhere and the map must not double count them."""
    data = {"stat": [_stat("inbound>>>tun-in>>>traffic>>>uplink", 111),
                     _stat("inbound>>>tun-in>>>traffic>>>downlink", 222),
                     _stat("outbound>>>proxy>>>traffic>>>downlink", 5)]}
    assert flowstats.parse(data) == {"proxy": (0, 5)}


def test_parse_ignores_a_name_it_cannot_read():
    """A name with no four parts, no "traffic" in the third, or no direction
    in the fourth adds no bytes to the tag it names."""
    data = {"stat": [_stat("outbound>>>proxy>>>traffic>>>ping", 4),
                     _stat("outbound>>>proxy", 6),
                     _stat("proxy>>>traffic>>>uplink", 8),
                     _stat("outbound>>>proxy>>>extra>>>uplink", 2),
                     _stat("", 1),
                     _stat("outbound>>>direct>>>traffic>>>uplink", 30)]}
    assert flowstats.parse(data) == {"proxy": (0, 0), "direct": (30, 0)}


def test_parse_ignores_a_value_that_is_not_a_number():
    """A value Xray did not send as a number adds nothing, and a tag whose
    every value is unreadable is still there with zero bytes."""
    data = {"stat": [_stat("outbound>>>proxy>>>traffic>>>uplink", "lots"),
                     _stat("outbound>>>proxy>>>traffic>>>downlink", 90),
                     _stat("outbound>>>direct>>>traffic>>>uplink", None),
                     _stat("outbound>>>block>>>traffic>>>uplink", 0)]}
    assert flowstats.parse(data) == {"proxy": (0, 90), "direct": (0, 0),
                                     "block": (0, 0)}


def test_parse_answers_nothing_for_nothing():
    assert flowstats.parse({"stat": []}) == {}
    assert flowstats.parse({"stat": None}) == {}
    assert flowstats.parse({}) == {}
    assert flowstats.parse(None) == {}
    assert flowstats.parse("not a dict") == {}


def test_query_stats_carries_the_outbounds_with_the_totals(monkeypatch):
    """One `xray api statsquery` call answers both: the inbound totals the
    status card shows and the per-outbound bytes the map needs."""
    payload = ('{"stat":['
               '{"name":"inbound>>>tun-in>>>traffic>>>uplink","value":100},'
               '{"name":"inbound>>>tun-in>>>traffic>>>downlink","value":900},'
               '{"name":"outbound>>>proxy>>>traffic>>>uplink","value":30},'
               '{"name":"outbound>>>proxy>>>traffic>>>downlink","value":70},'
               '{"name":"outbound>>>direct>>>traffic>>>downlink","value":7}]}')
    monkeypatch.setattr(metrics.proc, "run",
                        lambda *a, **k: types.SimpleNamespace(stdout=payload,
                                                              returncode=0))
    out = metrics.query_stats()
    assert out == {"up": 100, "down": 900,
                   "outbounds": {"proxy": (30, 70), "direct": (0, 7)}}


def test_query_stats_answers_none_for_bad_output(monkeypatch):
    monkeypatch.setattr(metrics.proc, "run",
                        lambda *a, **k: types.SimpleNamespace(stdout="not json",
                                                              returncode=0))
    assert metrics.query_stats() is None


# -- Rates ------------------------------------------------------------------
def test_the_first_reading_has_no_speed():
    """Nothing was measured before it, so there is nothing to divide by."""
    rates = flowstats.Rates()
    assert rates.update({"proxy": (1_000_000, 1_000_000)}, 10.0) == {}


def test_two_readings_give_megabits_per_second():
    """4 MB up and 12 MB down in two seconds: (16 000 000 bytes) * 8 / 2 s
    = 64 000 000 bit/s = 64 Mbit/s."""
    rates = flowstats.Rates()
    rates.update({"proxy": (0, 0)}, 0.0)
    got = rates.update({"proxy": (4_000_000, 12_000_000)}, 2.0)
    assert got == pytest.approx({"proxy": 64.0})


def test_up_and_down_are_added_not_compared():
    """The counter is the total of both directions: a line that uploads
    1 000 000 bytes and downloads 1 000 000 in two seconds is 8 Mbit/s, the
    same as one direction alone at that rate."""
    rates = flowstats.Rates()
    rates.update({"proxy": (0, 0)}, 0.0)
    both = rates.update({"proxy": (1_000_000, 1_000_000)}, 2.0)
    rates.reset()
    rates.update({"proxy": (0, 0)}, 0.0)
    one = rates.update({"proxy": (2_000_000, 0)}, 2.0)
    assert both == pytest.approx({"proxy": 8.0})
    assert one == pytest.approx({"proxy": 8.0})


def test_a_tag_that_appears_later_has_no_speed():
    """Its first reading is now, so there is no earlier one to compare."""
    rates = flowstats.Rates()
    rates.update({"proxy": (1_000_000, 0)}, 0.0)
    got = rates.update({"proxy": (2_000_000, 0), "direct": (0, 500_000)}, 1.0)
    assert got == pytest.approx({"proxy": 8.0})
    assert "direct" not in got


def test_a_tag_that_gone_vanishes_has_no_speed():
    rates = flowstats.Rates()
    rates.update({"proxy": (1_000_000, 0), "direct": (1_000_000, 0)}, 0.0)
    got = rates.update({"proxy": (2_000_000, 0)}, 1.0)
    assert got == pytest.approx({"proxy": 8.0})


def test_a_counter_that_went_back_reads_zero_not_negative():
    """A new Xray process starts its counters at zero: that is not a negative
    speed, it is no speed yet."""
    rates = flowstats.Rates()
    rates.update({"proxy": (5_000_000, 5_000_000)}, 0.0)
    got = rates.update({"proxy": (1_000_000, 1_000_000)}, 1.0)
    assert got == pytest.approx({"proxy": 0.0})


def test_a_clock_that_did_not_move_never_divides_by_zero():
    """The same reading twice answers nothing -- and so does an earlier one:
    a time that went back is no time at all to divide by."""
    rates = flowstats.Rates()
    rates.update({"proxy": (1_000_000, 0)}, 5.0)
    assert rates.update({"proxy": (2_000_000, 0)}, 5.0) == {}
    assert rates.update({"proxy": (1_500_000, 0)}, 5.0) == {}
    assert rates.update({"proxy": (1_500_000, 0)}, 3.0) == {}
    # The last reading was taken at 3.0 s with 1 500 000 bytes on the
    # counter, so the gap is 2 s and the growth 1 500 000 bytes: 6 Mbit/s.
    assert rates.update({"proxy": (3_000_000, 0)}, 5.0) == pytest.approx(
        {"proxy": 6.0})


def test_a_reading_after_an_empty_one_still_measures():
    """The first call stores the counters even though it answers nothing, so
    the second one has something to compare with."""
    rates = flowstats.Rates()
    assert rates.update({"proxy": (0, 0)}, 0.0) == {}
    assert rates.update({"proxy": (1_250_000, 0)}, 1.0) == pytest.approx(
        {"proxy": 10.0})


def test_reset_forgets_everything():
    rates = flowstats.Rates()
    rates.update({"proxy": (1_000_000, 0)}, 0.0)
    rates.reset()
    assert rates.update({"proxy": (9_000_000, 0)}, 1.0) == {}
    assert rates.update({"proxy": (10_000_000, 0)}, 2.0) == pytest.approx(
        {"proxy": 8.0})


def test_every_tag_of_one_reading_is_answered_separately():
    rates = flowstats.Rates()
    rates.update({"proxy": (0, 0), "direct": (0, 0), "lane-u1": (0, 0)}, 0.0)
    got = rates.update({"proxy": (1_000_000, 0), "direct": (250_000, 0),
                        "lane-u1": (0, 1_000_000)}, 1.0)
    assert got == pytest.approx({"proxy": 8.0, "direct": 2.0, "lane-u1": 8.0})


def test_a_half_second_reading_is_the_same_speed_as_two_seconds():
    rates = flowstats.Rates()
    rates.update({"proxy": (0, 0)}, 0.0)
    fast = rates.update({"proxy": (500_000, 0)}, 0.5)
    rates.reset()
    rates.update({"proxy": (0, 0)}, 0.0)
    slow = rates.update({"proxy": (2_000_000, 0)}, 2.0)
    assert fast == pytest.approx(slow)
