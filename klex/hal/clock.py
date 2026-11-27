"""The real clock. The simulated one is ``klex.hal.sim.clock.SimClock``."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime


class SystemClock:
    """``Clock`` backed by the operating system."""

    def now(self) -> float:
        return time.monotonic()

    def wall(self) -> datetime:
        return datetime.now(UTC)

    def sleep(self, seconds: float, cancel: threading.Event | None = None) -> bool:
        if seconds < 0:
            raise ValueError("cannot sleep a negative time")
        if cancel is None:
            time.sleep(seconds)
            return True
        return not cancel.wait(seconds)
