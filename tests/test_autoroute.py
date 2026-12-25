"""core/autoroute.py: the delay estimate, the Chooser, the candidates and Steering.

Every number here is the RFC 6298 gain worked out by hand; the expected
values come from the module's own arithmetic, never copied from it.
"""
from __future__ import annotations

import math
import random
import subprocess
import time

import pytest

from xrayui.core.autoroute import (
    BETTER_ROUNDS,
    DWELL_START_S,
    Chooser,
    Decision,
    Steering,
    Track,
    pick_candidates,
)
from xrayui.core.profiles import Profile


def test_an_unmeasured_server_scores_infinite():
    track = Track("a")
    assert track.score == math.inf
    assert track.dead is False
    assert track.srtt is None and track.rttvar is None


def test_the_first_sample_sets_srtt_and_rttvar_from_it_alone():
    """srtt = r and rttvar = r/2 (the RFC's first-measurement rule)."""
    track = Track("a")
    assert track.sample(100.0, now=0.0) is True
    assert track.srtt == pytest.approx(100.0)
    assert track.rttvar == pytest.approx(50.0)
    assert track.loss == pytest.approx(0.0)
    assert track.probes == 1
    assert track.fail_streak == 0
    assert track.dead is False
    # (srtt + 4*rttvar) / (1 - loss)^2 = (100 + 200) / 1 = 300
    assert track.score == pytest.approx(300.0)


def test_the_second_sample_moves_srtt_by_one_eighth_of_the_error():
    """alpha = 1/8: srtt += (r - srtt)/8; rttvar += (|r - srtt| - rttvar)/4."""
    track = Track("a")
    track.sample(100.0, now=0.0)          # srtt 100, rttvar 50
    assert track.sample(120.0, now=60.0) is True
    assert track.srtt == pytest.approx(102.5)   # 100 + 20/8
    assert track.rttvar == pytest.approx(42.5)  # 50 + (20 - 50)/4
    assert track.loss == pytest.approx(0.0)     # a success pulls loss down
    assert track.fail_streak == 0
    assert track.probes == 2


def test_a_failed_probe_raises_the_loss_and_never_touches_srtt():
    """beta is the loss EWMA's gain: loss += (1 - loss)/4, srtt untouched."""
    track = Track("a")
    track.sample(100.0, now=0.0)          # srtt 100, rttvar 50, loss 0
    assert track.sample(None, now=60.0) is True
    assert track.srtt == pytest.approx(100.0)
    assert track.rttvar == pytest.approx(50.0)
    assert track.loss == pytest.approx(0.25)    # 0 + (1 - 0)/4
    assert track.fail_streak == 1
    assert track.probes == 2
    assert track.dead is True
    # A dead server scores infinite, whatever its srtt was.
    assert track.score == math.inf


def test_a_failure_after_a_failure_keeps_the_loss_ewma_moving():
    """Two failed probes in a row: loss 1/4 then 1/4 + (3/4)/4 = 7/16."""
    track = Track("a")
    track.sample(100.0, now=0.0)
    track.sample(None, now=60.0)          # loss 0.25
    assert track.sample(None, now=120.0) is True
    assert track.loss == pytest.approx(0.4375)  # 0.25 + 0.75/4
    assert track.fail_streak == 2
    assert track.probes == 3


def test_a_success_pulls_the_loss_back_down():
    """A success moves the loss toward 0 with the same gain: loss -= loss/4."""
    track = Track("a")
    track.sample(100.0, now=0.0)
    track.sample(None, now=60.0)          # loss 0.25
    assert track.sample(110.0, now=120.0) is True
    assert track.loss == pytest.approx(0.1875)   # 0.25 - 0.25/4
    assert track.fail_streak == 0
    assert track.dead is False


def test_a_repeated_moment_is_counted_once():
    """now must move: the same reading twice is one sample, not two."""
    track = Track("a")
    assert track.sample(100.0, now=0.0) is True
    assert track.sample(200.0, now=0.0) is False   # not later: dropped
    assert track.sample(200.0, now=0.0) is False
    assert track.probes == 1
    assert track.srtt == pytest.approx(100.0)      # the second never counted
    assert track.last_try_time == 0.0
    assert track.sample(200.0, now=60.0) is True   # a real new moment
    assert track.probes == 2


def test_a_track_started_mid_flight_counts_its_first_sample():
    """last_try_time starts at None, so the first sample is always counted."""
    track = Track("a")
    assert track.last_try_time is None
    assert track.sample(50.0, now=0.0) is True
    assert track.last_try_time == 0.0


def test_dead_is_only_true_after_a_probe():
    """A server that was never probed is unmeasured, not dead."""
    track = Track("a")
    assert track.dead is False
    track.sample(None, now=0.0)
    assert track.dead is True
    assert track.score == math.inf
    track.sample(100.0, now=60.0)
    assert track.dead is False
    assert track.score != math.inf


def test_two_tracks_are_independent():
    """One server's samples never touch another's."""
    a = Track("a")
    b = Track("b")
    a.sample(100.0, now=0.0)
    b.sample(200.0, now=0.0)
    assert a.srtt == pytest.approx(100.0) and a.tag == "a"
    assert b.srtt == pytest.approx(200.0) and b.tag == "b"


# -- the Chooser -----------------------------------------------------------------
class World:
    """A fake observatory: one probe per server per 60 s round."""

    def __init__(self, delays, seed=7):
        self.delays = delays          # tag -> f(round, rng) -> ms or None
        self.rng = random.Random(seed)
        self.round = 0

    def observe(self):
        now = self.round * 60
        out = {}
        for tag, delay in self.delays.items():
            ms = delay(self.round, self.rng)
            out[tag] = (ms is not None, int(ms or 0), now, now + 1)
        self.round += 1
        return out, float(now + 1)


def _steady(ms, jitter=0.0):
    return lambda _r, rng: ms + rng.uniform(-jitter, jitter)


def _run(chooser, world, rounds):
    """[(round, Decision)] for every switch, plus leastPing's switch count on
    the very same samples."""
    switches, least, least_switches = [], None, 0
    for _ in range(rounds):
        index = world.round
        seen, now = world.observe()
        alive = {t: e[1] for t, e in seen.items() if e[0]}
        if alive:
            pick = min(alive, key=alive.get)
            least_switches += least is not None and pick != least
            least = pick
        decision = chooser.step(seen, now)
        if decision.tag is not None:
            chooser.accept(decision, now)
            switches.append((index, decision))
    return switches, least_switches


def test_similar_servers_do_not_drag_the_user_around():
    world = World({"a": _steady(100, 20), "b": _steady(100, 20)})
    switches, least = _run(Chooser(["a", "b"]), world, 24 * 60)
    moves = len(switches) - 1        # the first pick is not a move
    print(f"similar pair over 24 h: chooser {moves} switches, leastPing {least}")
    assert switches[0][1].kind == "first"
    assert moves <= 2
    assert least > 100


def test_a_dead_current_server_is_left_on_its_second_failed_probe():
    world = World({"a": lambda r, _: 50 if r < 20 else None, "b": _steady(100)})
    chooser = Chooser(["a", "b"])
    switches, _ = _run(chooser, world, 21)        # round 20 is the 1st failure
    assert [d.tag for _, d in switches] == ["a"]
    switches, _ = _run(chooser, world, 1)
    assert [(i, d.tag, d.kind) for i, d in switches] == [(21, "b", "dead")]


def test_a_server_that_turns_three_times_slower_is_left():
    world = World({"a": lambda r, _: 80 if r < 60 else 240, "b": _steady(100)})
    switches, _ = _run(Chooser(["a", "b"]), world, 90)
    assert [d.kind for _, d in switches] == ["first", "better"]
    took = switches[1][0] - 60 + 1
    print(f"3x slower: left after {took} rounds")
    assert took <= DWELL_START_S / 60 + BETTER_ROUNDS


def test_a_flapping_server_does_not_drag_the_user_along():
    """Up 5 min, down 5 min, and faster than the steady one while up."""
    world = World({"flap": lambda r, rng: None if (r // 5) % 2 else rng.uniform(40, 60),
                   "steady": _steady(100, 10)})
    switches, least = _run(Chooser(["flap", "steady"]), world, 24 * 60)
    moves = len(switches) - 1
    print(f"flapping over 24 h: chooser {moves} switches, leastPing {least}")
    assert moves <= 3
    assert least > 100


def _obs(tried, **delays):
    """One observatory answer; a delay of None is a failed probe."""
    return {t: (d is not None, d or 0, 0, tried) for t, d in delays.items()}


def _on(current, **delays):
    """A chooser sitting on *current* after one look at *delays*, at time 0."""
    chooser = Chooser(delays, current=current)
    chooser.step(_obs(0, **delays), 0)
    return chooser


def test_the_three_rounds_must_be_the_same_server():
    chooser = _on("a", a=300, b=10, c=20)          # b leads: round 1
    assert chooser.step(_obs(1, a=300, b=10, c=20), 1001).kind == ""
    for n in (2, 3):                               # b fails, c leads: 1, 2
        assert chooser.step(_obs(n, a=300, b=None, c=20), 1000 + n).kind == ""
    assert chooser.step(_obs(4, a=300, b=None, c=20), 1004).tag == "c"


def test_the_same_answer_twice_counts_once():
    chooser = _on("a", a=300, b=10)
    for _ in range(5):
        assert chooser.step(_obs(0, a=300, b=10), 1000).kind == ""


def test_full_rounds_wait_for_the_dwell_and_switch_as_it_ends():
    chooser = _on("a", a=300, b=10)
    for n in (1, 2, 3):
        assert chooser.step(_obs(n, a=300, b=10), n * 10).kind == ""
    assert chooser.step(_obs(3, a=300, b=10), DWELL_START_S - 1).kind == ""
    assert chooser.step(_obs(3, a=300, b=10), DWELL_START_S).kind == "better"


def test_the_dwell_doubles_and_never_falls_below_its_start():
    chooser = _on("a", a=300, b=300)
    chooser.accept(Decision("b", "", "better"), 100)
    assert chooser._dwell_s == 2 * DWELL_START_S
    for hour in range(1, 6):
        chooser.step(_obs(hour, a=300, b=300), 100 + hour * 3600)
    assert chooser._dwell_s == DWELL_START_S


def test_every_server_down_is_said_once_and_the_user_stays():
    chooser = _on("a", a=300, b=300)
    kinds = [chooser.step(_obs(n, a=None, b=None), n * 60).kind for n in (1, 2, 3, 4)]
    assert kinds == ["", "all_down", "", ""]
    assert chooser.current == "a"


def test_strangers_are_ignored_and_a_vanished_candidate_is_forgotten():
    chooser = _on("a", a=300, b=300)
    chooser.step(_obs(1, a=300, b=300, stranger=1), 60)
    assert set(chooser.tracks) == {"a", "b"}
    decision = chooser.step(_obs(2, b=300), 120)
    assert set(chooser.tracks) == {"b"}
    assert (decision.tag, decision.kind) == ("b", "first")
    assert "b" not in decision.reason.split()
    assert chooser.step({}, 180) is None and chooser.step(None, 180) is None


def test_a_step_over_five_servers_is_cheap():
    tags = list("abcde")
    chooser = Chooser(tags, current="a")
    answers = [_obs(n, **dict.fromkeys(tags, 100)) for n in range(2000)]
    started = time.perf_counter()
    for n, answer in enumerate(answers):
        chooser.step(answer, n)
    per_step = (time.perf_counter() - started) / len(answers) * 1000
    print(f"step() with 5 servers: {per_step:.4f} ms")
    assert per_step < 0.1


# -- the candidates ----------------------------------------------------------------
def _server(uid, host, **kw):
    fields = dict(uid=uid, name=uid, protocol="vless", address=host, port=443,
                  id="11111111-1111-1111-1111-111111111111", network="tcp",
                  security="tls", sni=host)
    return Profile(**{**fields, **kw})


def test_candidates_are_the_fastest_two_per_host_that_the_core_can_carry():
    profiles = [_server("a", "x.example"), _server("b", "X.example"),
                _server("c", "x.example"), _server("plain", "p.example", security="none"),
                _server("dead", "d.example"), _server("new", "n.example"),
                _server("e", "e.example"), _server("f", "f.example")]
    results = {"a": {"delay_ms": 30}, "b": {"delay_ms": 20}, "c": {"delay_ms": 10},
               "plain": {"delay_ms": 1}, "dead": {"delay_ms": None},
               "e": {"delay_ms": 50}, "f": {"delay_ms": 50}}
    assert [p.uid for p in pick_candidates(profiles, results)] == ["c", "b", "e", "f"]
    assert [p.uid for p in pick_candidates(profiles[::-1], results, limit=3)] \
        == ["c", "b", "e"]
    assert pick_candidates(profiles, {}) == []


# -- Steering ------------------------------------------------------------------------
class Api:
    def __init__(self, *codes):
        self.codes, self.calls = list(codes), []

    def __call__(self, args, timeout=None):
        self.calls.append(args)
        code = self.codes.pop(0) if self.codes else 0
        if isinstance(code, Exception):
            raise code
        return subprocess.CompletedProcess(args, code, "", "refused")


def test_steering_calls_the_balancer_only_when_the_server_changes():
    api = Api()
    steering = Steering(["a", "b"], port=1234, run=api)
    assert steering.tick(_obs(1, a=10, b=300), 60).kind == "first"
    assert steering.tick(_obs(2, a=10, b=300), 120) is None
    assert len(api.calls) == 1
    assert api.calls[0][1:] == ["api", "bo", "--server=127.0.0.1:1234", "-b", "auto", "a"]
    steering.reset(["a", "b"])
    assert steering.chooser.current is None and not steering.chooser.tracks


def test_a_failed_call_moves_nothing_is_logged_once_and_is_retried(caplog):
    api = Api(1, OSError("no binary"), 0)
    steering = Steering(["a"], run=api)
    for n in (1, 2):
        assert steering.tick(_obs(n, a=10), n * 60) is None
        assert steering.chooser.current is None
    assert steering.tick(_obs(3, a=10), 180).tag == "a"
    assert steering.chooser.current == "a" and len(api.calls) == 3
    assert caplog.text.count("could not switch") == 1


def test_steering_never_raises():
    steering = Steering(["a"], run=Api())
    assert steering.tick({"a": "rubbish"}, 60) is None
