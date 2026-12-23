"""Is the tunnel really carrying traffic, and what to do when it is not.

Xray's TUN accepts TCP handshakes locally even after the server behind it is
gone, so a socket connect proves nothing: only application bytes coming back
through the system route do. This module probes that route and turns the
answers into one of three decisions (healthy / watch / reconnect), with a
backoff schedule for the retries and the rules for calling a server dead.

Qt-free and English; the UI translates its own messages. The clock is always
passed in, and nothing here spawns a thread.
"""
from __future__ import annotations

from . import geo_exit
from .profiles import Profile

# generate_204 answers 204 with an empty body, so the answer costs nothing.
PROBE_URLS = ("https://www.gstatic.com/generate_204",
              "https://cp.cloudflare.com/generate_204")
PROBE_TIMEOUT_S = 6.0
# A captive portal answers 200 with its own page; still an answer from
# somewhere, so both count as a working route.
_OK_STATUS = (200, 204)
# Failed probes in a row before the tunnel is called dead.
_FAILED_PROBES = 3
# Retry backoff, in seconds: 5, 10, 20, 40, then 60 forever.
_BACKOFF_S = (5.0, 10.0, 20.0, 40.0)
_BACKOFF_MAX_S = 60.0
# Reconnects to one server that failed before the server is called dead.
_FAILED_RECONNECTS = 2

OK = "ok"
SUSPECT = "suspect"
RECONNECT = "reconnect"


def probe(timeout: float = PROBE_TIMEOUT_S, opener=None) -> bool:
    """True when a real HTTP answer comes back through the system route.

    *opener* is anything with .open, so a test can pass its own; by default
    the direct one geo_exit builds, which once connected *is* the tunnel,
    because the system route already points at it. Never raises.
    """
    try:
        handle = opener if opener is not None else geo_exit.build_opener(None)
    except Exception:
        return False
    for url in PROBE_URLS:
        try:
            with handle.open(url, timeout=timeout) as resp:
                if getattr(resp, "status", None) in _OK_STATUS:
                    return True
        except Exception:
            continue  # try the next candidate address
    return False


class Policy:
    """The heal decision as pure state: every method takes the clock reading.

    No threads and no I/O, so a test can drive a whole incident with a list
    of timestamps.
    """

    def __init__(self) -> None:
        self._last_failure = 0.0
        self._failed_probes = 0
        self._failed_reconnects = 0
        self._attempts = 0

    # -- the tunnel's health ------------------------------------------------

    def on_probe(self, ok: bool, xray_alive: bool, now: float) -> str:
        """One probe result: "ok", "suspect" or "reconnect".

        A dead Xray process needs no probing -- the reconnect is immediate.
        """
        if not xray_alive:
            return RECONNECT
        if ok:
            self._failed_probes = 0
            return OK
        self._failed_probes += 1
        return RECONNECT if self._failed_probes >= _FAILED_PROBES else SUSPECT

    # -- the retry schedule -------------------------------------------------

    def on_reconnect_failed(self, now: float) -> float:
        """One failed attempt. Returns when the next one is due."""
        self._last_failure = now
        self._attempts += 1
        self._failed_reconnects += 1
        return self.next_attempt_at

    def on_reconnect_ok(self, now: float) -> None:
        """A reconnect that worked ends the incident and the backoff."""
        self._attempts = 0
        self._failed_reconnects = 0

    @property
    def next_attempt_at(self) -> float | None:
        """When the next attempt is due, or None when there is no incident."""
        if not self._attempts:
            return None
        index = self._attempts - 1
        delay = (_BACKOFF_S[index] if index < len(_BACKOFF_S)
                 else _BACKOFF_MAX_S)
        return self._last_failure + delay

    # -- the server's health ------------------------------------------------

    def should_failover(self) -> bool:
        return self._failed_reconnects >= _FAILED_RECONNECTS

    def reset(self) -> None:
        """A user connect or disconnect: the whole incident history goes."""
        self.__init__()


def next_server(profiles: list[Profile], results: dict, current_uid: str | None,
                tried=()) -> Profile | None:
    """The best other server by last measured delay, or None.

    *profiles* is the saved list, *results* the per-uid speed-test report
    (the `delay_ms` core/speedtest.py writes), *current_uid* the one in use,
    *tried* the uids already offered and refused. Only servers with a
    successful measurement are candidates; the first profile wins a tie.
    """
    best: Profile | None = None
    best_delay: float | None = None
    for profile in profiles:
        uid = profile.uid
        if not uid or uid == current_uid or uid in (tried or ()):
            continue
        result = results.get(uid) or {}
        if result.get("error") or result.get("skipped"):
            continue
        delay = result.get("delay_ms")
        if delay is None:
            continue
        if best_delay is None or delay < best_delay:
            best, best_delay = profile, delay
    return best
