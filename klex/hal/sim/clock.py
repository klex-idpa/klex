"""Virtual time for the simulator.

With ``speed == 0`` (the default) time only moves when somebody sleeps, and it
moves instantly: a ten-minute flow runs in milliseconds and every run is
reproducible. With ``speed > 0`` virtual time follows real time multiplied by
``speed``, for trying the dashboard against the simulator.

Callbacks (scheduled events) run on the thread that moves the clock and are
called without the simulator lock held.
"""

from __future__ import annotations

import heapq
import itertools
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

StepListener = Callable[[float], None]

# Real seconds between two world updates when the clock follows real time.
_REAL_SLICE_S = 0.02


class SimClock:
    def __init__(
        self,
        speed: float = 0.0,
        start: datetime | None = None,
        lock: threading.RLock | None = None,
    ) -> None:
        if speed < 0:
            raise ValueError("speed must not be negative")
        self.speed = speed
        self.lock = lock or threading.RLock()
        self._t = 0.0
        self._start = start or datetime.now(UTC)
        self._real_origin = time.monotonic()
        self._events: list[tuple[float, int, Callable[[], None]]] = []
        self._order = itertools.count()
        self._step_listeners: list[StepListener] = []

    # Clock protocol -------------------------------------------------------

    def now(self) -> float:
        if self.speed > 0:
            self._advance_to((time.monotonic() - self._real_origin) * self.speed, None)
        with self.lock:
            return self._t

    def wall(self) -> datetime:
        return self._start + timedelta(seconds=self.now())

    def sleep(self, seconds: float, cancel: threading.Event | None = None) -> bool:
        if seconds < 0:
            raise ValueError("cannot sleep a negative time")
        deadline = self.now() + seconds
        if self.speed <= 0:
            return self._advance_to(deadline, cancel)
        while True:
            remaining = deadline - self.now()
            if remaining <= 0:
                return True
            if cancel is not None and cancel.is_set():
                return False
            wait = min(remaining / self.speed, _REAL_SLICE_S)
            if cancel is not None:
                cancel.wait(wait)
            else:
                time.sleep(wait)

    # Simulator controls ---------------------------------------------------

    def advance(self, seconds: float) -> None:
        """Let virtual time pass without a caller that sleeps (tests)."""
        if self.speed > 0:
            raise RuntimeError("advance() is only available with speed 0")
        self.sleep(seconds)

    def call_at(self, when: float, callback: Callable[[], None]) -> None:
        """Run ``callback`` once virtual time reaches ``when``."""
        with self.lock:
            heapq.heappush(self._events, (when, next(self._order), callback))

    def call_later(self, delay: float, callback: Callable[[], None]) -> None:
        self.call_at(self.now() + delay, callback)

    def on_step(self, listener: StepListener) -> None:
        """Register ``listener(dt)``, called under the lock for every step."""
        self._step_listeners.append(listener)

    # Internals ------------------------------------------------------------

    def _advance_to(self, target: float, cancel: threading.Event | None) -> bool:
        """Move to ``target`` event by event. False if ``cancel`` came first."""
        while True:
            if cancel is not None and cancel.is_set():
                return False
            due: list[Callable[[], None]] = []
            with self.lock:
                next_event = self._events[0][0] if self._events else float("inf")
                step_to = min(target, next_event)
                if step_to > self._t:
                    dt = step_to - self._t
                    self._t = step_to
                    for listener in self._step_listeners:
                        listener(dt)
                while self._events and self._events[0][0] <= self._t:
                    due.append(heapq.heappop(self._events)[2])
                reached = self._t >= target
            for callback in due:
                callback()
            if reached:
                # An event at the very end may have set ``cancel``, but the
                # full time has passed, so the wait counts as complete.
                return True
