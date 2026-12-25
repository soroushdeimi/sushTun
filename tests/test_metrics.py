"""The one-process fallback of the counters."""
from __future__ import annotations

import subprocess

from xrayui.core import metrics


def test_a_missing_or_wedged_core_is_no_reading(monkeypatch):
    for error in (FileNotFoundError("xray"), subprocess.TimeoutExpired("xray", 5)):
        def run(*_a, error=error, **_k):
            raise error

        monkeypatch.setattr(metrics.proc, "run", run)
        assert metrics.query_stats() is None
