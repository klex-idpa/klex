"""Virtual time for the simulator.

With ``speed == 0`` (the default) time only moves when somebody sleeps, and it
moves instantly: a ten-minute flow runs in milliseconds and every run is
reproducible. With ``speed > 0`` virtual time follows real time multiplied by
``speed``, for trying the dashboard against the simulator.

Virtual time never runs past the end of a sleep that is still waiting, nor
past a scheduled event that has not run yet. A host that wakes a thread late
therefore makes virtual time fall behind real time; it does not make the wait
longer. Otherwise a busy machine would stretch every simulated wait by its
lateness times ``speed``.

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
        # Virtual time ``_virtual_origin`` belongs to real time ``_real_origin``.
        self._real_origin = self._real_now()
        self._virtual_origin = 0.0
        # Ends of the sleeps that are waiting right now (speed > 0 only).
        self._deadlines: list[float] = []
        self._events: list[tuple[float, int, Callable[[], None]]] = []
        self._order = itertools.count()
        self._step_listeners: list[StepListener] = []

    # Clock protocol -------------------------------------------------------

    def now(self) -> float:
        if self.speed > 0:
            self._follow_real_time()
        with self.lock:
            return self._t

    def wall(self) -> datetime:
        return self._start + timedelta(seconds=self.now())

    def sleep(self, seconds: float, cancel: threading.Event | None = None) -> bool:
        if seconds < 0:
            raise ValueError("cannot sleep a negative time")
        if self.speed <= 0:
            return self._advance_to(self.now() + seconds, cancel)
        with self.lock:
            deadline = self.now() + seconds
            self._deadlines.append(deadline)
        try:
            while True:
                remaining = deadline - self.now()
                if remaining <= 0:
                    return True
                if cancel is not None and cancel.is_set():
                    return False
                self._real_wait(min(remaining / self.speed, _REAL_SLICE_S), cancel)
        finally:
            with self.lock:
                self._deadlines.remove(deadline)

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

    def _real_now(self) -> float:
        return time.monotonic()

    def _real_wait(self, seconds: float, cancel: threading.Event | None) -> None:
        if cancel is not None:
            cancel.wait(seconds)
        else:
            time.sleep(seconds)

    def _follow_real_time(self) -> None:
        with self.lock:
            real = self._real_now()
            target = self._virtual_origin + (real - self._real_origin) * self.speed
            # Virtual time stops at the next thing that is due: the end of a
            # waiting sleep or a scheduled event. Whoever is late for it loses
            # that time for good, and virtual time goes on from there.
            pending = list(self._deadlines)
            if self._events:
                pending.append(self._events[0][0])
            limit = max(self._t, min(pending, default=float("inf")))
            if target > limit:
                target = limit
                self._real_origin, self._virtual_origin = real, limit
        self._advance_to(target, None)

    def _advance_to(self, target: float, cancel: threading.Event | None) -> bool:
        """Move to ``target`` event by event. False if ``cancel`` came first."""
        while True:
            if cancel is not None and cancel.is_set():
                return False
            due: list[Callable[[], None]] = []
            with self.lock:
                # Checked again here: a sleep may have started since the
                # caller worked out its target.
                target = min([target, *self._deadlines])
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
