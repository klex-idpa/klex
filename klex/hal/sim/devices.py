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
        kind = self.world.fault_of(self.component)
        return None if kind is None else Fault(self.component, kind, _FAULT_TEXT[kind])

    def close(self) -> None:
        self._initialised = False

    def _require_initialised(self) -> None:
        if not self._initialised:
            raise SafetyViolation(f"{self.component.value} used before initialise()")

    def _raise_if_faulty(self) -> None:
        fault = self.check()
        if fault is None:
            return
        if fault.kind is FaultKind.TIMEOUT:
            self.world.clock.sleep(self.timeout_s)
        raise HardwareFault(fault)


class SimPumpBank(_SimDevice):
    component = Component.PUMPS

    def __init__(self, world: SimWorld) -> None:
        super().__init__(world)
        self._armed = False
        self._running: int | None = None
        self._cancel: threading.Event | None = None

    def initialise(self) -> None:
        with self.world.lock:
            # Disarmed first: a pump bank that fails to initialise stays off.
            self._armed = False
            # A run in progress ends here, as with the real pump bank. Without
            # this its caller would get back a full, completed run for a pump
            # that was switched off halfway.
            if self._cancel is not None:
                self._cancel.set()
            self.world.set_pump_signal(None)
            super().initialise()
            self._armed = True

    def is_armed(self) -> bool:
        return self._armed

    def running(self) -> int | None:
        return self._running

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
            cancel = threading.Event()
            self._cancel = cancel
            self._running = channel
            self.world.set_pump_signal(channel, seconds)
        try:
            completed = clock.sleep(seconds, cancel)
        finally:
            with self.world.lock:
                ran = self.world.pump_signal_seconds()
                self.world.set_pump_signal(None)
                self._running = None
                self._cancel = None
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
            self.world.set_pump_signal(None)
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

    def initialise(self) -> None:
        with self.world.lock:
            self._armed = False
            self._switch(False)
            super().initialise()
            self._armed = True

    def is_armed(self) -> bool:
        return self._armed

    def is_on(self) -> bool:
        return self._on

    def on(self) -> None:
        with self.world.lock:
            if not self._armed:
                raise SafetyViolation("stirrer is not armed, call initialise() first")
            self._raise_if_faulty()
            self._switch(True)

    def off(self) -> None:
        with self.world.lock:
            self._switch(False)

    def safe_stop(self) -> None:
        with self.world.lock:
            self._armed = False
            self._switch(False)

    def close(self) -> None:
        self.safe_stop()
        super().close()

    def _switch(self, on: bool) -> None:
        self._on = on
        self.world.set_stirrer_signal(on)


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
