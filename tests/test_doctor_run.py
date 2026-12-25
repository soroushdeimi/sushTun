"""The run itself: when it stops, what it asks, and what it leaves behind."""
from __future__ import annotations

import threading
import time

import pytest

from xrayui.core import doctor
from xrayui.core.doctor import Finding, run

_GOOD = {
    "default_route": True, "connected": True, "guard_holding": False,
    "xray_alive": True, "sub_expired": False, "sub_quota_used_up": False,
    "clock_skew_s": 0.0, "server_reachable": True, "direct_internet": True,
    "tunnel_ok": True, "dns_ok": True, "site_owner": "main", "site_ok": True,
}


_HELD = threading.Event()


@pytest.fixture(autouse=True)
def _let_slow_probes_go():
    """A probe the run did not wait for ends with its test, not in the next one."""
    _HELD.clear()
    before = set(threading.enumerate())
    yield
    _HELD.set()
    for thread in _doctor_threads(before):
        thread.join(5)


def _probes(asked=None, delays=None, **over):
    def make(name, value):
        def probe():
            if asked is not None:
                asked.append(name)
            _HELD.wait((delays or {}).get(name, 0))
            return value
        return probe
    return {name: make(name, value) for name, value in {**_GOOD, **over}.items()}


def _doctor_threads(before=()):
    return [t for t in threading.enumerate()
            if t.name.startswith("doctor-") and t not in before]


def _timed(*args, **kwargs):
    start = time.monotonic()
    result = run(*args, **kwargs)
    return result, time.monotonic() - start


def test_a_rule_waits_for_its_own_second_field():
    probes = _probes(server_reachable=False, direct_internet=False,
                     delays={"direct_internet": 0.2})
    assert run(probes, None)[1] == Finding("NO_INTERNET", "none")


def test_a_wrong_clock_is_not_certain_until_the_tunnel_answered():
    probes = _probes(clock_skew_s=500.0, delays={"tunnel_ok": 0.2})
    assert run(probes, None)[1].code == "ALL_OK"
    view = doctor._View(doctor.Facts(server_reachable=False), {"direct_internet"})
    assert doctor.certain(view) is None


def test_a_finding_after_the_site_rules_does_not_wait_for_the_slow_rest():
    probes = _probes(site_owner="block", delays={"site_ok": 5.0})
    (_, finding), took = _timed(probes, "x.example")
    assert finding == Finding("SITE_BLOCKED", "open_routes")
    assert took < 2.5  # the slow probe takes 5 s


def test_a_missing_probe_is_known_to_be_none():
    probes = {"connected": lambda: False, "tunnel_ok": lambda: True,
              "direct_internet": lambda: _HELD.wait(5.0) and None}
    (_, finding), took = _timed(probes, None)
    assert finding == Finding("NOT_CONNECTED", "connect")
    assert took < 2.5  # the slow probe takes 5 s


def test_answers_are_read_as_they_land_not_in_list_order():
    probes = {"default_route": lambda: time.sleep(0.05) or True,
              "connected": lambda: False}
    seen = []
    run(probes, None, on_step=lambda label, mark: seen.append((label, mark)))
    assert seen.index(("sushTun", "bad")) < seen.index(("Your network", "ok"))


def test_no_network_ends_the_run_right_after_its_probe():
    probes = _probes(default_route=False, delays={
        "connected": 5.0, "guard_holding": 5.0, "sub_expired": 5.0})
    (_, finding), took = _timed(probes, None)
    assert finding.code == "NO_NETWORK"
    assert took < 2.5  # the slow probes take 5 s


@pytest.mark.parametrize("connected", [False, None])
def test_tunnel_questions_are_only_asked_when_connected(connected):
    asked = []
    facts, _ = run(_probes(asked, connected=connected, direct_internet=False),
                   "x.example")
    for name in ("xray_alive", "server_reachable", "tunnel_ok", "dns_ok",
                 "site_ok", "clock_skew_s"):
        assert name not in asked
        assert getattr(facts, name) is None


def test_the_guard_is_asked_with_no_tunnel():
    probes = _probes(connected=False, guard_holding=True)
    assert run(probes, None)[1].code == "GUARD_HOLDS"


@pytest.mark.parametrize("direct, tunnel, asked_clock", [
    (True, False, True), (True, None, True),
    (False, False, False), (None, None, False),
])
def test_the_clock_needs_an_https_answer(direct, tunnel, asked_clock):
    asked = []
    run(_probes(asked, direct_internet=direct, tunnel_ok=tunnel,
                server_reachable=None), None)
    assert ("clock_skew_s" in asked) is asked_clock


@pytest.mark.parametrize("site", [None, "x.example"])
def test_a_healthy_run_is_parallel(site):
    lock, now, peak = threading.Lock(), 0, 0

    def counted(probe):
        def call():
            nonlocal now, peak
            with lock:
                now += 1
                peak = max(peak, now)
            try:
                return probe()
            finally:
                with lock:
                    now -= 1
        return call

    probes = _probes(delays=dict.fromkeys(_GOOD, 0.2))
    (_, finding), took = _timed({n: counted(p) for n, p in probes.items()}, site)
    assert finding.code == ("SITE_OK" if site else "ALL_OK")
    assert peak == 4  # rounds of four, not one probe after another
    assert took < 0.2 * len(_GOOD) * 0.75


def test_at_most_four_daemon_threads_and_none_is_left():
    peak, daemons, before = [], [], set(threading.enumerate())

    def probe():
        peak.append(len(_doctor_threads(before)))
        daemons.append(threading.current_thread().daemon)
        time.sleep(0.05)
        return True

    run({name: probe for name in _GOOD}, None)
    assert max(peak) <= 4 and all(daemons)
    time.sleep(0.2)
    assert _doctor_threads() == []


def test_queued_probes_are_dropped_after_the_answer():
    asked = []
    slow = ("connected", "guard_holding", "sub_expired", "sub_quota_used_up",
            "direct_internet")
    run(_probes(asked, default_route=False, delays=dict.fromkeys(slow, 0.2)), None)
    time.sleep(0.4)
    assert "direct_internet" not in asked
    assert _doctor_threads() == []


def test_the_budget_ends_the_run_and_nothing_is_reported_later(monkeypatch):
    monkeypatch.setattr(doctor, "RUN_BUDGET_S", 0.1)
    seen = []
    (facts, finding), took = _timed(
        {"default_route": lambda: time.sleep(1.5) or True}, None,
        on_step=lambda label, mark: seen.append(mark))
    assert took < 1.2
    assert finding.code == "CANNOT_TELL" and facts.default_route is None
    time.sleep(1.6)
    assert seen == ["running"] and _doctor_threads() == []


def test_cancel_returns_while_a_probe_is_still_working():
    cancel = threading.Event()
    threading.Timer(0.1, cancel.set).start()
    _, took = _timed({"default_route": lambda: _HELD.wait(5.0) and None}, None, cancel=cancel)
    assert took < 2.5  # the slow probe takes 5 s


@pytest.mark.parametrize("name, value, mark", [
    ("tunnel_ok", False, "bad"), ("tunnel_ok", "yes", "unknown"),
    ("clock_skew_s", True, "unknown"), ("clock_skew_s", 500.0, "bad"),
    ("site_owner", "direct", ""),
])
def test_marks(name, value, mark):
    probes = {"connected": lambda: True, "direct_internet": lambda: True,
              name: lambda: value}
    seen = []
    run(probes, "x.example", on_step=lambda label, got: seen.append((label, got)))
    label = {n: text for n, text, _good in doctor._ASKED}[name]
    assert (label, mark) in seen
