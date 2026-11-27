"""Simulated drivers. Each one implements a Protocol of ``klex.hal.interfaces``

on top of the shared ``SimWorld``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

import numpy as np

from klex.config import N_CHANNELS
from klex.hal.interfaces import (
    Component,
    DisplayStatus,
    EStopListener,
    Fault,
    FaultKind,
    HardwareFault,
    PumpRun,
    SafetyViolation,
    SensorReading,
)
from klex.hal.sim.world import SimWorld

_FAULT_TEXT = {
    FaultKind.MISSING: "no answer from the component",
    FaultKind.TIMEOUT: "the component did not answer in time",
    FaultKind.IO: "the component answered with an error",
}


class _SimDevice:
    component: Component
    # How long a caller waits before a timeout is reported.
    timeout_s: float = 1.0

    def __init__(self, world: SimWorld) -> None:
        self.world = world
        self._initialised = False

    def initialise(self) -> None:
        self._raise_if_faulty()
        self._initialised = True

    def check(self) -> Fault | None:
        return self._injected_fault()

    def _injected_fault(self) -> Fault | None:
        kind = self.world.fault_of(self.component)
        return None if kind is None else Fault(self.component, kind, _FAULT_TEXT[kind])

    def close(self) -> None:
        self._initialised = False

    def _require_initialised(self) -> None:
        if not self._initialised:
            raise SafetyViolation(f"{self.component.value} used before initialise()")

    def _raise_if_faulty(self) -> None:
        fault = self._injected_fault()
        if fault is None:
            return
        if fault.kind is FaultKind.TIMEOUT:
            self.world.clock.sleep(self.timeout_s)
        raise HardwareFault(fault)


def _no_response(component: Component, doing: str) -> Fault:
    """A command reached an output that does not react (a jammed output)."""
    return Fault(component, FaultKind.IO, f"{doing}: the output does not respond")


def _stuck(component: Component, doing: str) -> Fault:
    """A switch-off was tried and failed: the actuator may still run."""
    return Fault(component, FaultKind.STUCK, f"{doing}: the output could not be switched off")


# Same wording as the real drivers, the dashboard shows it.
_STUCK_TEXT = {
    Component.PUMPS: "a pump output could not be switched off, the hardware cut-off must be used",
    Component.STIRRER: "the stirrer could not be switched off, the hardware cut-off must be used",
}


class SimPumpBank(_SimDevice):
    component = Component.PUMPS

    def __init__(self, world: SimWorld) -> None:
        super().__init__(world)
        self._armed = False
        self._running: int | None = None
        self._cancel: threading.Event | None = None
        self._off_failed = False

    def initialise(self) -> None:
        with self.world.lock:
            # Disarmed first: a pump bank that fails to initialise stays off.
            self._armed = False
            # A run in progress ends here, as with the real pump bank. Without
            # this its caller would get back a full, completed run for a pump
            # that was switched off halfway.
            if self._cancel is not None:
                self._cancel.set()
            if not self.world.set_pump_signal(None):
                # STUCK only if a pump may be on: a run in progress or an
                # earlier failed switch-off. As in the real pump bank.
                if self._off_failed or self._running is not None:
                    self._off_failed = True
                    raise HardwareFault(_stuck(self.component, "initialise"))
                raise HardwareFault(_no_response(self.component, "initialise"))
            super().initialise()
            self._off_failed = False
            self._armed = True

    def is_armed(self) -> bool:
        return self._armed

    def running(self) -> int | None:
        return self._running

    def check(self) -> Fault | None:
        if self._off_failed:
            return Fault(self.component, FaultKind.STUCK, _STUCK_TEXT[self.component])
        if self.world.output_jammed(self.component):
            return _no_response(self.component, "check")
        return super().check()

    def run(self, channel: int, seconds: float) -> PumpRun:
        # bool is an int in Python; the real pump bank refuses it as well.
        if not isinstance(channel, int) or isinstance(channel, bool):
            raise ValueError(f"unknown pump channel: {channel!r}")
        if not 0 <= channel < N_CHANNELS:
            raise ValueError(f"unknown pump channel: {channel!r}")
        if not 0 <= seconds <= self.world.settings.dosing.max_run_s:
            raise ValueError(f"pump run time out of range: {seconds!r} s")
        clock = self.world.clock
        self._refuse_if_unsafe()
        # A timeout takes time, so it is waited for outside the lock.
        self._raise_if_faulty()
        with self.world.lock:
            self._refuse_if_unsafe()
            if not self.world.set_pump_signal(channel, seconds):
                # The real pump bank tries to switch off after a failed start,
                # which fails as well on a jammed output.
                self._off_failed = True
                raise HardwareFault(_stuck(self.component, "start pump"))
            cancel = threading.Event()
            self._cancel = cancel
            self._running = channel
        try:
            completed = clock.sleep(seconds, cancel)
        finally:
            with self.world.lock:
                ran = self.world.pump_signal_seconds()
                switched_off = self.world.set_pump_signal(None)
                self._running = None
                self._cancel = None
                if not switched_off:
                    self._off_failed = True
        if not switched_off:
            # As with the real pump bank: no PumpRun, the pump may still run.
            raise HardwareFault(_stuck(self.component, "stop pump"))
        # The time the signal was on, not the time this thread was away: a
        # late wake-up must not show up as a longer run.
        return PumpRun(channel, seconds, seconds if completed else min(seconds, ran), completed)

    def _refuse_if_unsafe(self) -> None:
        if not self._armed:
            raise SafetyViolation("pump bank is not armed, call initialise() first")
        if self._running is not None:
            raise SafetyViolation(
                f"pump {self._running} is running, only one pump at a time is allowed"
            )

    def safe_stop(self) -> None:
        with self.world.lock:
            self._armed = False
            if not self.world.set_pump_signal(None):
                self._off_failed = True
            if self._cancel is not None:
                self._cancel.set()

    def close(self) -> None:
        self.safe_stop()
        super().close()


class SimStirrer(_SimDevice):
    component = Component.STIRRER

    def __init__(self, world: SimWorld) -> None:
        super().__init__(world)
        self._armed = False
        self._on = False
        self._off_failed = False

    def initialise(self) -> None:
        with self.world.lock:
            self._armed = False
            if not self.world.set_stirrer_signal(False):
                # STUCK only if the stirrer may be on. As in the real driver.
                if self._off_failed or self._on:
                    self._off_failed = True
                    raise HardwareFault(_stuck(self.component, "initialise"))
                raise HardwareFault(_no_response(self.component, "initialise"))
            self._on = False
            super().initialise()
            self._off_failed = False
            self._armed = True

    def is_armed(self) -> bool:
        return self._armed

    def is_on(self) -> bool:
        return self._on

    def check(self) -> Fault | None:
        if self._off_failed:
            return Fault(self.component, FaultKind.STUCK, _STUCK_TEXT[self.component])
        if self.world.output_jammed(self.component):
            return _no_response(self.component, "check")
        return super().check()

    def on(self) -> None:
        with self.world.lock:
            if not self._armed:
                raise SafetyViolation("stirrer is not armed, call initialise() first")
            self._raise_if_faulty()
            if not self.world.set_stirrer_signal(True):
                # The real driver tries to switch off again after a failed
                # switch-on, which fails as well on a jammed output.
                self._off_failed = True
                self._on = False
                raise HardwareFault(_stuck(self.component, "switch on"))
            self._on = True

    def off(self) -> None:
        with self.world.lock:
            self._on = False
            if not self.world.set_stirrer_signal(False):
                self._off_failed = True
                raise HardwareFault(_stuck(self.component, "switch off"))

    def safe_stop(self) -> None:
        with self.world.lock:
            self._armed = False
            self._on = False
            if not self.world.set_stirrer_signal(False):
                self._off_failed = True

    def close(self) -> None:
        self.safe_stop()
        super().close()


class SimColourSensor(_SimDevice):
    component = Component.SENSOR

    def __init__(self, world: SimWorld) -> None:
        super().__init__(world)
        self.timeout_s = world.settings.sensor.timeout_s

    def initialise(self) -> None:
        super().initialise()
        self.world.led_on = False

    def set_led(self, on: bool) -> None:
        self._require_initialised()
        self._raise_if_faulty()
        self.world.led_on = on

    def led_is_on(self) -> bool:
        return self.world.led_on

    def read(self) -> SensorReading:
        self._require_initialised()
        self._raise_if_faulty()
        self.world.clock.sleep(self.world.config.sensor_read_time_s)
        return self.world.read_sensor()

    def close(self) -> None:
        self.world.led_on = False
        super().close()


class SimCamera(_SimDevice):
    component = Component.CAMERA

    def __init__(self, world: SimWorld) -> None:
        super().__init__(world)
        self.timeout_s = world.settings.camera.timeout_s

    def capture(self) -> np.ndarray:
        self._require_initialised()
        self._raise_if_faulty()
        self.world.clock.sleep(self.world.config.camera_capture_time_s)
        return self.world.render_camera()


class SimStatusDisplay(_SimDevice):
    component = Component.DISPLAY

    def __init__(self, world: SimWorld) -> None:
        super().__init__(world)
        self.current: DisplayStatus | None = None
        self.history: list[DisplayStatus] = []

    def show(self, status: DisplayStatus) -> None:
        self._require_initialised()
        self._raise_if_faulty()
        self.current = status
        self.history.append(status)


class SimEmergencyStop(_SimDevice):
    component = Component.ESTOP

    def is_pressed(self) -> bool:
        self._raise_if_faulty()
        return self.world.estop_pressed()

    def subscribe(self, listener: EStopListener) -> Callable[[], None]:
        return self.world.subscribe_estop(listener)
