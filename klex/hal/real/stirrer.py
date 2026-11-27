"""Magnetic stirrer as a switched output (F33, F06).

The Pflichtenheft does not say how the stirrer plate is switched. The driver
therefore only knows "a line that is on or off", for a MOSFET or a relay, and
the line is either a GPIO pin or a PCA9685 output at full duty
(``Settings.wiring.stirrer_output``).

With the GPIO variant the pin is not claimed before ``initialise()``. It is
claimed as an output that is at the "off" level from the first moment. Until
then, during boot, it is a plain input, and it is the pull-down of the relay
module (or on the gate of the MOSFET) that keeps the stirrer off.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Protocol

from klex.config import Settings
from klex.hal.interfaces import Component, Fault, FaultKind, HardwareFault, SafetyViolation
from klex.hal.real.bus import OutputOpener, OutputPin, open_output
from klex.hal.real.faults import fault_from
from klex.hal.real.pca9685 import Pca9685


class Switch(Protocol):
    def prepare(self) -> None:
        """Take the line into use, switched off. Raises on failure."""
        ...

    def set(self, on: bool) -> None: ...

    def try_off(self) -> bool:
        """Switch off without raising. ``False`` if that did not work."""
        ...

    def probe(self) -> None: ...

    def close(self) -> None: ...


class GpioSwitch:
    def __init__(self, gpio: int, active_high: bool, opener: OutputOpener | None = None) -> None:
        self._gpio = gpio
        self._active_high = active_high
        self._opener = opener or open_output
        self._pin: OutputPin | None = None

    def prepare(self) -> None:
        if self._pin is None:
            # Claimed directly at the "off" level, there is no glitch to "on".
            self._pin = self._opener(self._gpio, not self._active_high)
        self.set(False)

    def set(self, on: bool) -> None:
        if self._pin is None:
            raise RuntimeError("stirrer pin is not claimed")
        self._pin.set(on == self._active_high)

    def try_off(self) -> bool:
        if self._pin is None:
            return True  # never driven, so never on
        try:
            self.set(False)
        except Exception:
            return False
        return True

    def probe(self) -> None:
        if self._pin is None:
            raise RuntimeError("stirrer pin is not claimed")

    def close(self) -> None:
        pin, self._pin = self._pin, None
        if pin is not None:
            try:
                pin.close()
            except Exception:
                return


class PcaSwitch:
    def __init__(self, pca: Pca9685, channel: int, active_high: bool) -> None:
        self._pca = pca
        self._channel = channel
        self._active_high = active_high

    def prepare(self) -> None:
        self._pca.configure()
        self.set(False)

    def set(self, on: bool) -> None:
        if on == self._active_high:
            self._pca.set_on(self._channel)
        else:
            self._pca.set_off(self._channel)

    def try_off(self) -> bool:
        if self._active_high:
            return self._pca.try_off((self._channel,))
        try:
            self.set(False)
        except Exception:
            return False
        return True

    def probe(self) -> None:
        self._pca.probe()

    def close(self) -> None:
        return


def create_switch(settings: Settings, pca: Pca9685, opener: OutputOpener | None = None) -> Switch:
    wiring = settings.wiring
    if wiring.stirrer_output == "pca9685":
        return PcaSwitch(pca, wiring.stirrer_pca_channel, wiring.stirrer_active_high)
    return GpioSwitch(wiring.stirrer_gpio, wiring.stirrer_active_high, opener)


class RealStirrer:
    component = Component.STIRRER

    def __init__(self, switch: Switch) -> None:
        self._switch = switch
        self._lock = threading.RLock()
        self._armed = False
        self._on = False
        self._off_failed = False

    def initialise(self) -> None:
        with self._lock:
            self._armed = False
            try:
                self._switch.prepare()
            except Exception as exc:
                fault = fault_from(self.component, exc, "initialise")
                # STUCK only if the stirrer may be on. A switch that is merely
                # missing at start has never driven the stirrer.
                if self._off_failed or self._on:
                    self._off_failed = True
                    fault = replace(fault, kind=FaultKind.STUCK)
                raise HardwareFault(fault) from exc
            self._on = False
            self._off_failed = False
            self._armed = True

    def is_armed(self) -> bool:
        return self._armed

    def is_on(self) -> bool:
        return self._on

    def on(self) -> None:
        with self._lock:
            if not self._armed:
                raise SafetyViolation("stirrer is not armed, call initialise() first")
            try:
                self._switch.set(True)
            except Exception as exc:
                self._off_failed = not self._switch.try_off()
                self._on = False
                fault = fault_from(self.component, exc, "switch on")
                if self._off_failed:
                    fault = replace(fault, kind=FaultKind.STUCK)
                raise HardwareFault(fault) from exc
            self._on = True

    def off(self) -> None:
        with self._lock:
            self._on = False
            try:
                self._switch.set(False)
            except Exception as exc:
                self._off_failed = True
                fault = fault_from(self.component, exc, "switch off")
                raise HardwareFault(replace(fault, kind=FaultKind.STUCK)) from exc

    def safe_stop(self) -> None:
        with self._lock:
            self._armed = False
            self._on = False
            if not self._switch.try_off():
                self._off_failed = True

    def check(self) -> Fault | None:
        try:
            if self._off_failed:
                return Fault(
                    self.component,
                    FaultKind.STUCK,
                    "the stirrer could not be switched off, the hardware cut-off must be used",
                )
            self._switch.probe()
        except Exception as exc:
            return fault_from(self.component, exc, "check")
        return None

    def close(self) -> None:
        self.safe_stop()
        self._switch.close()
