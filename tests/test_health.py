"""core/health.py: the probe and the heal policy, with the clock passed in.

Every decision is driven here with explicit timestamps, so a whole incident
runs in microseconds and the backoff numbers are the ones the module holds.
"""
from __future__ import annotations

import pytest

from xrayui.core import health
from xrayui.core.profiles import Profile

# conftest answers every probe True so a window's timer cannot reach the
# network; this file is about the probe itself and opts back out.
pytestmark = pytest.mark.real_probe

A = Profile(name="a", protocol="vless", address="a.example.com", uid="u1")
B = Profile(name="b", protocol="vless", address="b.example.com", uid="u2")
C = Profile(name="c", protocol="vless", address="c.example.com", uid="u3")


class FakeOpener:
    """An opener whose answers the test decides; records what it was asked."""

    def __init__(self, answers: dict):
        self.answers = answers
        self.opened: list[str] = []

    def open(self, url, timeout=None):
        self.opened.append(url)
        answer = self.answers.get(url)
        if isinstance(answer, Exception):
            raise answer
        return _FakeResponse(answer)


class _FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# -- probe -------------------------------------------------------------------

def test_probe_counts_a_204_as_a_real_answer():
    opener = FakeOpener({health.PROBE_URLS[0]: 204})
    assert health.probe(opener=opener) is True
    assert opener.opened == [health.PROBE_URLS[0]]


def test_probe_counts_a_200_as_a_real_answer():
    opener = FakeOpener({health.PROBE_URLS[0]: 200})
    assert health.probe(opener=opener) is True


def test_probe_refuses_a_captive_portal_page():
    # A 302 redirect to a hotel login page is not an answer from the internet.
    opener = FakeOpener({url: 302 for url in health.PROBE_URLS})
    assert health.probe(opener=opener) is False
    assert opener.opened == list(health.PROBE_URLS)


def test_probe_survives_an_exception_and_says_false():
    opener = FakeOpener({url: OSError("no route") for url in health.PROBE_URLS})
    assert health.probe(opener=opener) is False


def test_probe_tries_the_second_url_when_the_first_fails():
    opener = FakeOpener({health.PROBE_URLS[0]: OSError("timeout"),
                         health.PROBE_URLS[1]: 204})
    assert health.probe(opener=opener) is True
    assert opener.opened == list(health.PROBE_URLS)


def test_probe_passes_the_timeout_and_the_default_opener(monkeypatch):
    seen: dict = {}

    def fake_build_opener(proxy):
        seen["proxy"] = proxy
        return FakeOpener({health.PROBE_URLS[0]: 204})

    monkeypatch.setattr(health.geo_exit, "build_opener", fake_build_opener)
    assert health.probe(3.5) is True
    assert seen == {"proxy": None}


def test_probe_defaults_to_its_own_timeout():
    assert health.PROBE_TIMEOUT_S == 6.0


def test_probe_sends_its_timeout_to_the_opener():
    seen = []

    class _Opener(FakeOpener):
        def open(self, url, timeout=None):
            seen.append(timeout)
            return super().open(url, timeout)

    assert health.probe(3.5, opener=_Opener({health.PROBE_URLS[0]: 204})) is True
    assert seen == [3.5]


# -- Policy.on_probe ---------------------------------------------------------

def test_a_dead_xray_reconnects_at_once():
    policy = health.Policy()
    # No failed probe at all: the process being gone is enough.
    assert policy.on_probe(True, False, 0.0) == health.RECONNECT


def test_three_failed_probes_in_a_row_reconnect():
    # A tunnel that has been proven good: three bad probes and it is dead.
    policy = health.Policy()
    policy.on_probe(True, True, 0.0)
    assert policy.on_probe(False, True, 1.0) == health.SUSPECT
    assert policy.on_probe(False, True, 2.0) == health.SUSPECT
    assert policy.on_probe(False, True, 3.0) == health.RECONNECT


def test_a_good_probe_resets_the_count():
    policy = health.Policy()
    assert policy.on_probe(True, True, 0.0) == health.OK
    assert policy.on_probe(False, True, 1.0) == health.SUSPECT
    assert policy.on_probe(False, True, 2.0) == health.SUSPECT
    assert policy.on_probe(True, True, 3.0) == health.OK
    # Back to the start: two more failures are still "suspect".
    assert policy.on_probe(False, True, 4.0) == health.SUSPECT
    assert policy.on_probe(False, True, 5.0) == health.SUSPECT
    assert policy.on_probe(False, True, 6.0) == health.RECONNECT


# -- the backoff schedule ----------------------------------------------------

def test_backoff_grows_5_10_20_40_then_60_forever():
    policy = health.Policy()
    at = 1000.0
    due = []
    for _ in range(8):
        at = policy.on_reconnect_failed(at)
        due.append(at)
    # One failure waits 5 s, the next 10, then 20 and 40; from the fifth on
    # the wait is 60 s forever. Each is measured from the failure before it.
    assert [at - 1000.0 for at in due] == [5.0, 15.0, 35.0, 75.0,
                                           135.0, 195.0, 255.0, 315.0]


def test_next_attempt_is_none_until_a_failure():
    policy = health.Policy()
    assert policy.next_attempt_at is None
    policy.on_reconnect_failed(10.0)
    assert policy.next_attempt_at == 15.0
    policy.on_reconnect_ok(12.0)
    assert policy.next_attempt_at is None


def test_a_successful_reconnect_clears_the_schedule():
    policy = health.Policy()
    policy.on_reconnect_failed(0.0)
    policy.on_reconnect_failed(1.0)
    policy.on_reconnect_ok(2.0)
    assert policy.next_attempt_at is None
    # Only a probe that answers proves the tunnel; a success on its own does
    # not clear what the server did before it.
    assert policy.should_failover() is True
    policy.on_probe(True, True, 2.5)
    assert policy.should_failover() is False
    # And the next failure starts the backoff over again.
    assert policy.on_reconnect_failed(3.0) == 8.0


# -- the server's health -----------------------------------------------------

def test_failover_needs_two_failed_reconnects():
    policy = health.Policy()
    policy.on_reconnect_failed(0.0)
    assert policy.should_failover() is False
    policy.on_reconnect_failed(1.0)
    assert policy.should_failover() is True


def test_one_success_ends_the_incident():
    policy = health.Policy()
    policy.on_reconnect_failed(0.0)
    policy.on_reconnect_ok(1.0)
    policy.on_reconnect_failed(2.0)
    # The success did not prove anything by itself: only a probe does that.
    assert policy.should_failover() is True
    policy.on_probe(True, True, 3.0)
    assert policy.should_failover() is False
    policy.on_reconnect_failed(4.0)
    assert policy.should_failover() is False


def test_reset_clears_the_whole_incident():
    policy = health.Policy()
    policy.on_probe(False, True, 0.0)
    policy.on_probe(False, True, 1.0)
    policy.on_reconnect_failed(2.0)
    policy.on_reconnect_failed(3.0)
    policy.reset()
    assert policy.next_attempt_at is None
    assert policy.should_failover() is False
    assert policy.on_probe(False, True, 4.0) == health.SUSPECT


# -- next_server -------------------------------------------------------------

def test_next_server_picks_the_fastest_measured_server():
    results = {"u1": {"delay_ms": 100.0, "error": None},
               "u2": {"delay_ms": 42.0, "error": None},
               "u3": {"delay_ms": 17.5, "error": None}}
    assert health.next_server([A, B, C], results, "u1") is C
    # The current server is never its own replacement.
    assert health.next_server([A, B, C], results, "u3") is B


def test_next_server_ignores_failed_and_skipped_results():
    results = {"u1": {"delay_ms": 90.0},
               "u2": {"delay_ms": None, "error": "timeout", "skipped": False},
               "u3": {"delay_ms": None, "error": None, "skipped": True}}
    assert health.next_server([A, B, C], results, "u1") is None


def test_next_server_skips_what_was_already_tried():
    results = {"u1": {"delay_ms": 90.0}, "u2": {"delay_ms": 42.0},
               "u3": {"delay_ms": 17.5}}
    assert health.next_server([A, B, C], results, "u1", tried=["u2"]) is C


def test_next_server_breaks_a_tie_by_the_saved_order():
    results = {"u1": {"delay_ms": 90.0}, "u2": {"delay_ms": 20.0},
               "u3": {"delay_ms": 20.0}}
    assert health.next_server([A, B, C], results, "u1") is B


def test_next_server_is_none_without_results():
    assert health.next_server([A, B, C], {}, "u1") is None
    assert health.next_server([A], {"u1": {"delay_ms": 5.0}}, "u1") is None
