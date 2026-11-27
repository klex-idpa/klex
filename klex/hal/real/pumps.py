"""Five DFRobot DFR0523 peristaltic pumps on a PCA9685 (F30, F31, F06).

Signal values from the DFRobot wiki for the DFR0523 (read 2026-11-27): pulse
width 500 to 2500 us, forward 500 to 1400 us (500 fastest), stop 1400 to
1600 us, reverse 1600 to 2500 us (2500 fastest), quiescent current below 1 mA
without a signal. DFRobot's example uses the Arduino servo library, so one
pulse every 20 ms. All of these values live in ``Settings.wiring``.

An output is in one of three states: fully off (no pulses, the state of every
pump that is not running), the run pulse, or for a moment after a run the
stop pulse. Fully off is what "disarmed" means electrically: a stop pulse
that is slightly off centre can make a pump creep, a missing signal cannot.
"""

from __future__ import annotations

import threading
from dataclasses import replace

from klex.config import N_CHANNELS, Settings
from klex.hal.interfaces import (
    Clock,
    Component,
    Fault,
    FaultKind,
    HardwareFault,
    PumpRun,
    SafetyViolation,
)
from klex.hal.real.faults import fault_from
from klex.hal.real.pca9685 import Pca9685


class RealPumpBank:
    component = Component.PUMPS

    def __init__(self, settings: Settings, pca: Pca9685, clock: Clock) -> None:
        wiring = settings.wiring
        self._pca = pca
        self._clock = clock
        self._channels = tuple(wiring.pump_pwm_channels)
        self._run_us = tuple(wiring.pump_run_pulse_us)
        self._stop_us = tuple(wiring.pump_stop_pulse_us + trim for trim in wiring.pump_stop_trim_us)
        self._stop_hold_s = wiring.pump_stop_hold_s
        self._max_run_s = settings.dosing.max_run_s
        # Fails here, at start, if a configured pulse cannot be produced.
        for pulse in (*self._run_us, *self._stop_us):
            pca.ticks_for(pulse)
        self._lock = threading.RLock()
        self._armed = False
        self._running: int | None = None
        self._cancel: threading.Event | None = None
        self._off_failed = False

    def initialise(self) -> None:
        with self._lock:
            # Disarmed first: a pump bank that fails to initialise stays off.
            self._armed = False
            if self._cancel is not None:
                self._cancel.set()
            try:
                self._pca.configure()
                for channel in self._channels:
                    self._pca.set_off(channel)
            except Exception as exc:
                fault = fault_from(self.component, exc, "initialise")
                # STUCK only if a pump may be on: a run in progress or an
                # earlier failed switch-off. A board that is merely missing
                # at start has never driven a pump.
                if self._off_failed or self._running is not None:
                    self._off_failed = True
                    fault = replace(fault, kind=FaultKind.STUCK)
                raise HardwareFault(fault) from exc
            self._off_failed = False
            self._armed = True

    def is_armed(self) -> bool:
        return self._armed

    def running(self) -> int | None:
        return self._running

    def run(self, channel: int, seconds: float) -> PumpRun:
        if not isinstance(channel, int) or isinstance(channel, bool):
            raise ValueError(f"unknown pump channel: {channel!r}")
        if not 0 <= channel < N_CHANNELS:
            raise ValueError(f"unknown pump channel: {channel!r}")
        if not 0 <= seconds <= self._max_run_s:
            raise ValueError(f"pump run time out of range: {seconds!r} s")
        output = self._channels[channel]
        with self._lock:
            if not self._armed:
                raise SafetyViolation("pump bank is not armed, call initialise() first")
            if self._running is not None:
                raise SafetyViolation(
                    f"pump {self._running} is running, only one pump at a time is allowed"
                )
            cancel = threading.Event()
            self._cancel = cancel
            self._running = channel
            try:
                self._pca.probe()
                self._pca.set_pulse(output, self._run_us[channel])
            except Exception as exc:
                self._off_failed = not self._pca.try_off(self._channels)
                self._running = None
                self._cancel = None
                fault = fault_from(self.component, exc, "start pump")
                if self._off_failed:
                    fault = replace(fault, kind=FaultKind.STUCK)
                raise HardwareFault(fault) from exc
        start = self._clock.now()
        fault: Fault | None = None
        completed = False
        try:
            completed = self._clock.sleep(seconds, cancel)
        finally:
            actual = min(seconds, self._clock.now() - start)
            fault = self._end_run(channel, output)
        if fault is not None:
            raise HardwareFault(fault)
        return PumpRun(channel, seconds, actual, completed)

    def _end_run(self, channel: int, output: int) -> Fault | None:
        """Stop pulse, short hold, output off. ``_running`` stays set until
        the output is off, so no other pump can start in between (F30)."""
        fault: Fault | None = None
        try:
            with self._lock:
                brake = self._armed and self._stop_hold_s > 0
                if brake:
                    self._pca.set_pulse(output, self._stop_us[channel])
            if brake:
                self._clock.sleep(self._stop_hold_s)
            self._pca.set_off(output)
        except Exception as exc:
            self._off_failed = not self._pca.try_off(self._channels)
            fault = fault_from(self.component, exc, "stop pump")
            if self._off_failed:
                fault = replace(fault, kind=FaultKind.STUCK)
        finally:
            with self._lock:
                self._running = None
                self._cancel = None
        return fault

    def safe_stop(self) -> None:
        with self._lock:
            self._armed = False
            if not self._pca.try_off(self._channels):
                self._off_failed = True
            if self._cancel is not None:
                self._cancel.set()

    def check(self) -> Fault | None:
        try:
            if self._off_failed:
                return Fault(
                    self.component,
                    FaultKind.STUCK,
                    "a pump output could not be switched off, the hardware cut-off must be used",
                )
            self._pca.probe()
        except Exception as exc:
            return fault_from(self.component, exc, "check")
        return None

    def close(self) -> None:
        self.safe_stop()
