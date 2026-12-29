"""The time, asked for in one place, so a test can move the clock (monkeypatch clock.now)."""

import time


def now() -> float:
    """Seconds, as time.time()."""
    return time.time()
