"""Interfaces of the hardware abstraction layer.

Everything above ``klex.hal`` talks to the device only through the Protocols
in this file. Each one has a simulated implementation in ``klex.hal.sim`` and
a real one in ``klex.hal.real``.

Units: volumes in ml, times in seconds, sensor values in raw counts.
Channels are addressed by index 0 to 4 in the order of
``Settings.channels.names``.

Threading: ``PumpBank.run`` and ``Clock.sleep`` block the calling thread.
``safe_stop`` of the pump bank, the stirrer and the ``Hardware`` bundle may
be called from any other thread at any time and takes effect at once.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol, runtime_checkable

import numpy as np

SPECTRAL_WAVELENGTHS_NM: tuple[int, ...] = (415, 445, 480, 515, 555, 590, 630, 680)
"""Centre wavelengths of the AS7341 channels F1 to F8."""

N_SENSOR_VALUES = len(SPECTRAL_WAVELENGTHS_NM) + 2
"""Length of ``SensorReading.as_array()``: F1 to F8, clear, NIR."""


class Component(StrEnum):
    PUMPS = "pumps"
    STIRRER = "stirrer"
    SENSOR = "sensor"
    CAMERA = "camera"
    DISPLAY = "display"
    ESTOP = "estop"


class FaultKind(StrEnum):
    MISSING = "missing"  # the component does not answer at all
    TIMEOUT = "timeout"  # the component did not answer in time
    IO = "io"  # the component answered with an error or with nonsense
    # Pumps and stirrer only: the driver tried to switch the output off and
    # could not confirm it, so the actuator may still be running. Only the
    # hardware cut-off of the emergency stop helps (F60). It is reported from
    # the call that failed to switch off and then by every check() until an
    # initialise() succeeds. It is never the kind of a part that is merely
    # missing and was never switched on.
    STUCK = "stuck"


@dataclass(frozen=True)
class Fault:
    """One fault of one component, in the form F63 needs for log and display."""

    component: Component
    kind: FaultKind
    message: str

    def __str__(self) -> str:
        return f"{self.component.value}: {self.kind.value} ({self.message})"


class HardwareError(Exception):
    """Base class of everything the hardware layer raises on purpose."""


class HardwareFault(HardwareError):
    """A component failed. The control layer must stop safely (F63)."""

    def __init__(self, fault: Fault) -> None:
        super().__init__(str(fault))
        self.fault = fault


class SafetyViolation(HardwareError):
    """The caller asked for something the safety rules forbid.

    Raised for an actuator command before initialisation (F06), after a safe
    stop that was not followed by a new initialisation (F62) and for a second
    pump while one is running (F30). Nothing was switched on.
    """


class Device(Protocol):
    """What every hardware component offers."""

    component: Component

    def initialise(self) -> None:
        """Take the component into use. Raises ``HardwareFault`` if it is absent.

        Until this was called an actuator sends no control signal (F06).
        Calling it again is allowed and leaves actuators off.
        """
        ...

    def check(self) -> Fault | None:
        """Probe the component without changing its state. Never raises."""
        ...

    def close(self) -> None:
        """Switch off and release the component. Never raises."""
        ...


@runtime_checkable
class Clock(Protocol):
    """Time source of the device. All waiting above the HAL goes through it,

    so that the simulator can run a ten-minute flow in milliseconds.
    """

    def now(self) -> float:
        """Seconds on a monotonic scale. Only differences are meaningful."""
        ...

    def wall(self) -> datetime:
        """Current date and time (timezone-aware, UTC) for log entries."""
        ...

    def sleep(self, seconds: float, cancel: threading.Event | None = None) -> bool:
        """Wait. Returns ``True`` after the full time, ``False`` if ``cancel``

        was set first (the wait then ends at once).
        """
        ...


@dataclass(frozen=True)
class PumpRun:
    """Result of one pump run."""

    channel: int
    requested_s: float
    actual_s: float  # shorter than requested if the run was stopped
    completed: bool  # False if safe_stop() ended the run early


class Actuator(Device, Protocol):
    """A component that moves something: pump bank and stirrer.

    An actuator is *armed* between ``initialise()`` and the next
    ``safe_stop()``. Only an armed actuator accepts a switch-on command.
    """

    def safe_stop(self) -> None:
        """Switch off now and disarm, until ``initialise()`` is called again.

        Never raises. Safe at any time, from any thread, also before
        ``initialise()``. Because the actuator stays disarmed, a flow that has
        not yet noticed the stop cannot switch anything back on (F62). If the
        switch-off fails, ``check()`` reports a fault with kind ``STUCK``.
        """
        ...

    def is_armed(self) -> bool: ...


class PumpBank(Actuator, Protocol):
    """Five peristaltic pumps, one at a time (F30)."""

    def run(self, channel: int, seconds: float) -> PumpRun:
        """Run one pump for ``seconds`` and block until it has stopped.

        Raises ``SafetyViolation`` while not armed (F06, F62) and while another
        run is active (F30). Raises ``ValueError`` for an unknown channel or a
        time that is negative or above ``Settings.dosing.max_run_s``. Raises
        ``HardwareFault`` if the driver fails. With kind ``MISSING``,
        ``TIMEOUT`` or ``IO`` the pumps are off afterwards. With kind
        ``STUCK`` the run could not be stopped: the pump may still be
        running, no ``PumpRun`` is returned and the dosed amount is unknown.
        A run ended by ``safe_stop()`` returns with ``completed=False`` and
        the time the pump really ran.
        """
        ...

    def running(self) -> int | None:
        """Index of the pump that is running, or ``None``."""
        ...


class Stirrer(Actuator, Protocol):
    """Magnetic stirrer plate, switchable (F33)."""

    def on(self) -> None:
        """Raises ``SafetyViolation`` while not armed (F06, F62)."""
        ...

    def off(self) -> None:
        """Normal switch-off after stirring. The stirrer stays armed.

        Raises ``HardwareFault`` with kind ``STUCK`` if the switch-off itself
        fails. The stirrer may then still be turning; ``check()`` keeps
        reporting ``STUCK`` and only the hardware cut-off of the emergency
        stop helps.
        """
        ...

    def is_on(self) -> bool: ...


@dataclass(frozen=True)
class SensorReading:
    """One raw AS7341 reading in counts."""

    spectral: tuple[float, ...]  # F1 to F8, see SPECTRAL_WAVELENGTHS_NM
    clear: float
    nir: float
    led_on: bool = True

    def as_array(self) -> np.ndarray:
        """All ten values: F1 to F8, clear, NIR."""
        return np.array([*self.spectral, self.clear, self.nir], dtype=float)

    @classmethod
    def from_array(cls, values: Sequence[float], led_on: bool = True) -> SensorReading:
        v = [float(x) for x in values]
        if len(v) != N_SENSOR_VALUES:
            raise ValueError(f"expected {N_SENSOR_VALUES} values, got {len(v)}")
        return cls(spectral=tuple(v[:-2]), clear=v[-2], nir=v[-1], led_on=led_on)


def average_readings(readings: Sequence[SensorReading]) -> SensorReading:
    """Mean of several single readings: one measurement value (F40)."""
    if not readings:
        raise ValueError("no readings to average")
    mean = np.mean([r.as_array() for r in readings], axis=0)
    return SensorReading.from_array(mean, led_on=readings[0].led_on)


class ColourSensor(Device, Protocol):
    """Spectral sensor AS7341 above the cup, with its own LED (F40)."""

    def set_led(self, on: bool) -> None: ...

    def led_is_on(self) -> bool: ...

    def read(self) -> SensorReading:
        """One single reading with the current LED state.

        Raises ``HardwareFault`` (missing, timeout) and ``SafetyViolation``
        before ``initialise()``.
        """
        ...


class Camera(Device, Protocol):
    """Camera in the photo box with fixed settings (F10)."""

    def capture(self) -> np.ndarray:
        """One frame as ``uint8`` array of shape (height, width, 3), RGB order.

        Raises ``HardwareFault`` (missing, timeout) and ``SafetyViolation``
        before ``initialise()``.
        """
        ...


@dataclass(frozen=True)
class DisplayStatus:
    """What the status display shows (F04)."""

    state: str  # German state name from F03, a klex.control.State value
    round: int | None = None  # current correction round
    max_rounds: int | None = None
    delta_e: float | None = None  # last deviation
    reason: str | None = None  # abort or fault reason in German (F61, F63)


class StatusDisplay(Device, Protocol):
    def show(self, status: DisplayStatus) -> None:
        """Replace the display content. Raises ``HardwareFault`` on failure."""
        ...


EStopListener = Callable[[bool], None]


class EmergencyStop(Device, Protocol):
    """Signal contact of the emergency stop button (F60)."""

    def is_pressed(self) -> bool:
        """Raises ``HardwareFault`` if the input cannot be read."""
        ...

    def subscribe(self, listener: EStopListener) -> Callable[[], None]:
        """Call ``listener(pressed)`` on every change, pressed and released.

        The listener may run on a foreign thread and must return quickly.
        Returns a function that removes the listener again.
        """
        ...


@dataclass
class Hardware:
    """All components of one device, simulated or real."""

    clock: Clock
    pumps: PumpBank
    stirrer: Stirrer
    sensor: ColourSensor
    camera: Camera
    display: StatusDisplay
    estop: EmergencyStop
    simulated: bool = False
    _unsubscribe: Callable[[], None] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # Second line of defence behind the hardware cut-off (F60): whatever
        # the control layer does, the control signals go off with the button.
        self._unsubscribe = self.estop.subscribe(self._on_estop)

    def _on_estop(self, pressed: bool) -> None:
        if pressed:
            self.safe_stop()

    @property
    def devices(self) -> tuple[Device, ...]:
        return (self.pumps, self.stirrer, self.sensor, self.camera, self.display, self.estop)

    def initialise(self) -> list[Fault]:
        """Initialise every component and return the faults found.

        Actuators stay off and are armed afterwards, unless the emergency stop
        is pressed. This is also the way back after ``safe_stop()``, to be
        called only on the user's acknowledgement (F62). A component that
        failed keeps raising ``HardwareFault`` when used.
        """
        faults: list[Fault] = []
        for device in self.devices:
            try:
                device.initialise()
            except HardwareFault as exc:
                faults.append(exc.fault)
        try:
            pressed = self.estop.is_pressed()
        except HardwareFault:
            # An unreadable emergency stop must not count as "not pressed".
            pressed = True
        if pressed:
            self.safe_stop()
        return faults

    def safe_stop(self) -> None:
        """Pumps and stirrer off and disarmed (F61, F63). Never raises."""
        for actuator in (self.pumps, self.stirrer):
            try:
                actuator.safe_stop()
            except Exception:  # a failing driver must not keep the other one running
                continue

    def check(self) -> list[Fault]:
        """Probe every component, for the fault monitoring of F63."""
        return [fault for device in self.devices if (fault := device.check()) is not None]

    def close(self) -> None:
        self.safe_stop()
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        for device in self.devices:
            device.close()
