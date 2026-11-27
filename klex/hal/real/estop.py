"""Signal contact of the emergency stop on a GPIO input (F60, F61).

Safe polarity: the contact is normally closed and connects the pin to GND,
the internal pull-up pulls it high. Button pressed and wire broken both open
the circuit, so both read high, and high means "pressed". The polarity and
the pull are in ``Settings.wiring`` in case the button is wired differently.

The input is polled instead of waiting for edges: a lost edge would be a lost
emergency stop, a poll cannot lose a state. A change counts after
``estop_debounce_samples`` equal samples in a row.

If the input cannot be read, listeners are told "pressed": an emergency stop
that cannot be seen must not count as released. ``is_pressed()`` raises
``HardwareFault`` in that case and ``check()`` reports the fault.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from klex.config import Settings
from klex.hal.interfaces import Component, EStopListener, Fault, HardwareFault
from klex.hal.real.bus import InputOpener, InputPin, open_input
from klex.hal.real.faults import fault_from


def _nothing() -> None:
    return None


class RealEmergencyStop:
    component = Component.ESTOP

    def __init__(
        self, settings: Settings, opener: InputOpener | None = None, poll: bool = True
    ) -> None:
        wiring = settings.wiring
        self._gpio = wiring.estop_gpio
        self._pull_up = wiring.estop_pull_up
        self._pressed_is_high = wiring.estop_pressed_is_high
        self._poll_s = wiring.estop_poll_s
        self._needed = max(1, wiring.estop_debounce_samples)
        self._opener = opener or open_input
        self._poll = poll
        self._pin: InputPin | None = None
        self._lock = threading.RLock()
        self._listeners: list[EStopListener] = []
        # What the listeners were told last. None: nothing known yet.
        self._reported: bool | None = None
        self._candidate: bool | None = None
        self._count = 0
        self._fault: Fault | None = None
        self._sequence = 0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def initialise(self) -> None:
        failure: Exception | None = None
        with self._lock:
            try:
                if self._pin is None:
                    self._pin = self._opener(self._gpio, self._pull_up)
                pressed = self._read()
            except Exception as exc:
                failure = exc
                fault = self._fault = fault_from(self.component, exc, "initialise")
                deliver = self._change(True)
            else:
                self._fault = None
                # The state at start is taken as it is, without debouncing.
                self._candidate, self._count = pressed, self._needed
                deliver = self._change(pressed)
        deliver()
        if failure is not None:
            raise HardwareFault(fault) from failure
        with self._lock:
            if self._poll and self._thread is None:
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, name="klex-estop", daemon=True)
                self._thread.start()

    def _read(self) -> bool:
        if self._pin is None:
            raise RuntimeError("emergency stop input is not initialised")
        return self._pin.is_high() == self._pressed_is_high

    def is_pressed(self) -> bool:
        with self._lock:
            try:
                return self._read()
            except Exception as exc:
                raise HardwareFault(fault_from(self.component, exc, "read")) from exc

    def subscribe(self, listener: EStopListener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def sample(self) -> None:
        """One poll step. Called by the poll thread, and directly by tests."""
        self._step()()

    def _step(self) -> Callable[[], None]:
        with self._lock:
            if self._pin is None:
                return _nothing
            try:
                pressed = self._read()
            except Exception as exc:
                self._fault = fault_from(self.component, exc, "read")
                self._candidate, self._count = None, 0
                return self._change(True)
            self._fault = None
            if pressed == self._candidate:
                self._count += 1
            else:
                self._candidate, self._count = pressed, 1
            if self._count >= self._needed:
                return self._change(pressed)
            return _nothing

    def _change(self, pressed: bool) -> Callable[[], None]:
        """Record a new state. Call with the lock held; the returned function
        tells the listeners and must be called after the lock is released.

        Listeners run without the lock: a listener may take a lock of its own
        while another thread holds that lock and asks ``is_pressed()``.
        """
        if pressed == self._reported:
            return _nothing
        first = self._reported is None
        self._reported = pressed
        if first and not pressed:
            return _nothing  # "released" at start is not a change
        self._sequence += 1
        sequence = self._sequence
        listeners = list(self._listeners)

        def deliver() -> None:
            # A press is always delivered. A release that a newer change has
            # overtaken on another thread is dropped, so that the last thing a
            # listener hears is never an outdated "released".
            if not pressed and sequence != self._sequence:
                return
            for listener in listeners:
                try:
                    listener(pressed)
                except Exception:  # one failing listener must not hide the stop from the others
                    continue

        return deliver

    def _run(self) -> None:
        while not self._stop.wait(self._poll_s):
            try:
                self.sample()
            except Exception:  # the watch on the button must outlive any surprise
                continue

    def check(self) -> Fault | None:
        with self._lock:
            if self._fault is not None:
                return self._fault
            try:
                self._read()
            except Exception as exc:
                return fault_from(self.component, exc, "check")
            return None

    def close(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        with self._lock:
            pin, self._pin = self._pin, None
            self._reported = None
        if pin is not None:
            try:
                pin.close()
            except Exception:
                return
