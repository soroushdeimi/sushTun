"""The automatic best server: estimate each server's delay, and move the
user only on real news.

Xray's leastPing jumps between similar servers and every jump changes the
user's address, so this controller decides and Xray's balancer only obeys.

Qt-free and English; the window translates a Decision's reason with tr().
"""
from __future__ import annotations

import logging
import math
import threading
from dataclasses import dataclass

from .. import paths
from . import localproxies, proc
from .metrics import STATS_API_PORT
from .profiles import Profile

logger = logging.getLogger(__name__)

# The one balancer every automatic site rule names.
BALANCER_TAG = "auto"

# RFC 6298's gains: alpha of srtt, beta of rttvar, and the loss EWMA's alpha.
_GAIN_SRTT = 1.0 / 8.0
_GAIN_RTTVAR = 1.0 / 4.0
_GAIN_LOSS = 1.0 / 4.0


class Track:
    """One server's delay estimate (Jacobson/Karels, RFC 6298), O(1) per
    sample; score = (srtt + 4*rttvar) / (1 - loss)^2, infinite when dead."""

    def __init__(self, tag: str) -> None:
        self.tag = tag
        self.srtt: float | None = None
        self.rttvar: float | None = None
        self.loss = 0.0
        self.probes = 0          # samples counted, one per distinct moment
        self.fail_streak = 0     # failed probes in a row, right now
        self.last_try_time: float | None = None

    def sample(self, rtt_ms: float | None, now: float) -> bool:
        """One probe result: a delay in ms, or None for a failed probe.
        Returns whether it was counted (a repeated moment is not)."""
        if self.last_try_time is not None and now <= self.last_try_time:
            return False
        self.last_try_time = now
        self.probes += 1
        if rtt_ms is None:
            self.loss += _GAIN_LOSS * (1.0 - self.loss)
            self.fail_streak += 1
            return True
        self.fail_streak = 0
        self.loss += _GAIN_LOSS * (0.0 - self.loss)
        if self.srtt is None:
            self.srtt = rtt_ms
            self.rttvar = rtt_ms / 2.0
            return True
        err = rtt_ms - self.srtt
        self.srtt += _GAIN_SRTT * err
        self.rttvar += _GAIN_RTTVAR * (abs(err) - self.rttvar)
        return True

    @property
    def dead(self) -> bool:
        """True when the server has been probed and its last probe failed."""
        return self.probes > 0 and self.fail_streak > 0

    @property
    def score(self) -> float:
        """The number the Chooser ranks by, lower being better: infinite
        when unmeasured or dead."""
        if self.dead or self.srtt is None:
            return math.inf
        return (self.srtt + 4.0 * self.rttvar) / (1.0 - self.loss) ** 2


# The dwell between two "better" switches: it doubles with each one and halves
# back after a quiet hour, never below its start.
DWELL_START_S = 300.0
DWELL_MAX_S = 2400.0
DWELL_DECAY_S = 3600.0
BETTER_FACTOR = 0.7       # another server must score under this share...
BETTER_ROUNDS = 3         # ...for this many of its samples in a row
DEAD_PROBES = 2           # failed probes in a row that make us leave

# Plain sentences without a server name: the window adds it.
REASONS = {
    "first": "Picked a server for you.",
    "dead": "Your server stopped answering, so sushTun moved to another one.",
    "better": "Another server has been clearly faster for a while, so sushTun moved to it.",
    "all_down": "None of your servers is answering. sushTun stays put and keeps trying.",
}


@dataclass
class Decision:
    """The tag to steer to (None stays), why, and which kind of news it is."""

    tag: str | None = None
    reason: str = ""
    kind: str = ""   # "" stay, "first", "dead", "better" or "all_down"


def _decision(kind: str, tag: str | None = None) -> Decision:
    return Decision(tag, REASONS[kind], kind)


class Chooser:
    """Decides when the user moves: at once when the current server fails
    DEAD_PROBES probes in a row, otherwise only after the same other server
    stays clearly better for BETTER_ROUNDS samples and the dwell is over.
    O(n) per step for n candidates. accept() makes a Decision real."""

    def __init__(self, candidates, current: str | None = None) -> None:
        self.candidates = tuple(dict.fromkeys(candidates))
        self.current = current
        self.tracks: dict[str, Track] = {}
        self._dwell_s = DWELL_START_S
        self._switched_at: float | None = None
        self._quiet_since: float | None = None   # last switch or halving
        self._contender: str | None = None
        self._rounds = 0
        self._said_down = False

    def step(self, observatory, now: float) -> Decision | None:
        """One look at {tag: (alive, delay_ms, last_seen_s, last_try_s)}.
        None when there is nothing to read."""
        if not observatory:
            return None
        fresh = self._observe(observatory)
        if self._switched_at is None:
            self._switched_at = self._quiet_since = now
        elif now - self._quiet_since >= DWELL_DECAY_S:
            self._dwell_s = max(DWELL_START_S, self._dwell_s / 2.0)
            self._quiet_since = now
        if any(not t.dead for t in self.tracks.values()):
            self._said_down = False

        best = self._best_other()
        current = self.tracks.get(self.current)
        if self.current is None:
            return _decision("first", best) if best else self._all_down()
        if current is None:   # not probed yet
            return Decision()
        if current.dead:
            self._contender, self._rounds = None, 0
            if current.fail_streak < DEAD_PROBES:
                return Decision()
            return _decision("dead", best) if best else self._all_down()

        if best is None or self.tracks[best].score >= BETTER_FACTOR * current.score:
            self._contender, self._rounds = None, 0
            return Decision()
        if best != self._contender:
            self._contender, self._rounds = best, 0
        if best in fresh:
            self._rounds = min(self._rounds + 1, BETTER_ROUNDS)
        if self._rounds == BETTER_ROUNDS and now - self._switched_at >= self._dwell_s:
            return _decision("better", best)
        return Decision()

    def accept(self, decision: Decision, now: float) -> None:
        """Move the current server and pay the dwell; a stay changes nothing."""
        if decision.tag is None:
            return
        self.current = decision.tag
        self._contender, self._rounds = None, 0
        self._switched_at = self._quiet_since = now
        if decision.kind == "better":
            self._dwell_s = min(DWELL_MAX_S, self._dwell_s * 2.0)

    def _observe(self, observatory) -> set[str]:
        """Feed the tracks; returns the tags that brought a new sample."""
        fresh = set()
        for tag in self.candidates:
            entry = observatory.get(tag)
            if entry is None:
                if self.tracks.pop(tag, None) is not None and tag == self.current:
                    self.current = None
                continue
            alive, delay_ms, _seen, tried = entry
            track = self.tracks.get(tag) or self.tracks.setdefault(tag, Track(tag))
            if track.sample(delay_ms if alive else None, tried):
                fresh.add(tag)
        return fresh

    def _best_other(self) -> str | None:
        """The lowest finite score among the others; ties go to candidate order."""
        ranked = [(self.tracks[t].score, i, t) for i, t in enumerate(self.candidates)
                  if t != self.current and t in self.tracks]
        score, _i, tag = min(ranked, default=(math.inf, 0, None))
        return tag if score < math.inf else None

    def _all_down(self) -> Decision:
        """Say once that every server is down, then stay quietly."""
        if self._said_down or not self.tracks \
                or not all(t.dead for t in self.tracks.values()):
            return Decision()
        self._said_down = True
        return _decision("all_down")


class Steering:
    """Runs the Chooser and tells Xray's balancer: one `api bo` call per
    change. Meant for a pool thread; never raises."""

    def __init__(self, candidates=(), port: int = STATS_API_PORT, run=proc.run) -> None:
        self._port = port
        self._run = run
        self._busy = threading.Lock()
        self.reset(candidates)

    def reset(self, candidates) -> None:
        """A new connection: forget everything."""
        self.chooser = Chooser(candidates)
        self._failed = False

    def tick(self, observatory, now: float) -> Decision | None:
        """step() and apply. None when nothing happened, including a failed
        call, which the next tick tries again."""
        if not self._busy.acquire(blocking=False):
            return None
        try:
            chooser = self.chooser
            decision = chooser.step(observatory, now)
            if decision is None or not decision.kind:
                return None
            if decision.tag is not None and decision.tag != chooser.current:
                if not self._force(decision.tag):
                    return None
                chooser.accept(decision, now)
            return decision
        except Exception:
            logger.warning("automatic server: a round failed", exc_info=True)
            return None
        finally:
            self._busy.release()

    def _force(self, tag: str) -> bool:
        try:
            done = self._run([str(paths.xray_exe()), "api", "bo",
                              f"--server=127.0.0.1:{self._port}", "-b", BALANCER_TAG, tag],
                             timeout=5)
            error = "" if done.returncode == 0 else (done.stderr or done.stdout).strip()
            ok = done.returncode == 0
        except Exception as exc:
            ok, error = False, str(exc)
        if not ok and not self._failed:
            logger.warning("automatic server: could not switch: %s", error)
        self._failed = not ok
        return ok


def pick_candidates(profiles, results: dict, limit: int = 5, *,
                    core_cfg: dict | None = None,
                    on_legacy: bool = False) -> list[Profile]:
    """The fastest measured servers the running core can carry, at most two
    per host; ties by uid. O(n log n)."""
    measured = []
    for profile in profiles:
        delay = (results.get(profile.uid) or {}).get("delay_ms")
        if delay is not None:
            measured.append((delay, profile.uid, profile))
    picked: list[Profile] = []
    per_host: dict[str, int] = {}
    for _delay, _uid, profile in sorted(measured, key=lambda m: m[:2]):
        if len(picked) >= limit:
            break
        host = (profile.address or "").lower()
        if per_host.get(host, 0) >= 2:
            continue
        if localproxies.core_problem(profile, core_cfg, on_legacy) is not None:
            continue
        per_host[host] = per_host.get(host, 0) + 1
        picked.append(profile)
    return picked
