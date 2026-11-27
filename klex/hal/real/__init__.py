"""Real drivers for the Raspberry Pi 5.

This package is only imported for the real device (``KLEX_HW=real``, the
default on a Pi, and the bring-up scripts in ``tools/``). Importing it loads no
hardware library either: smbus2, spidev, gpiozero and picamera2 are imported
inside ``bus.py`` and ``camera.py`` at the moment a component is initialised.
That is why a library or a component that is missing shows up as a fault of
that one component (F63) and not as a crash at start.

One file per component: ``pumps.py`` and ``stirrer.py`` (on ``pca9685.py``),
``sensor.py``, ``camera.py``, ``display.py`` (picture from ``render.py``),
``estop.py``. Every driver takes its bus or pin opener as an argument, so the
tests run them against fakes.
"""

from __future__ import annotations

from dataclasses import dataclass

from klex.config import Settings
from klex.hal.clock import SystemClock
from klex.hal.interfaces import Hardware
from klex.hal.real.bus import SharedI2C
from klex.hal.real.camera import RealCamera
from klex.hal.real.display import RealStatusDisplay
from klex.hal.real.estop import RealEmergencyStop
from klex.hal.real.pca9685 import Pca9685
from klex.hal.real.pumps import RealPumpBank
from klex.hal.real.sensor import RealColourSensor
from klex.hal.real.stirrer import RealStirrer, create_switch

__all__ = [
    "Pca9685",
    "RealCamera",
    "RealColourSensor",
    "RealEmergencyStop",
    "RealPumpBank",
    "RealStatusDisplay",
    "RealStirrer",
    "SharedI2C",
    "create_real_hardware",
]


@dataclass(kw_only=True)
class RealHardware(Hardware):
    """``Hardware`` that also releases the shared I2C bus on ``close()``."""

    i2c: SharedI2C

    def close(self) -> None:
        super().close()
        self.i2c.close()


def create_real_hardware(settings: Settings) -> Hardware:
    """Build the real device. Nothing is opened or switched on here (F06).

    No bus is opened and no pin is claimed before ``Hardware.initialise()``.
    """
    wiring = settings.wiring
    clock = SystemClock()
    i2c = SharedI2C(wiring.i2c_bus)
    pca = Pca9685(i2c, wiring.pca9685_address, wiring.pump_frame_hz, wiring.pca9685_oscillator_hz)
    return RealHardware(
        clock=clock,
        pumps=RealPumpBank(settings, pca, clock),
        stirrer=RealStirrer(create_switch(settings, pca)),
        sensor=RealColourSensor(settings, i2c, clock),
        camera=RealCamera(settings),
        display=RealStatusDisplay(settings, clock),
        estop=RealEmergencyStop(settings),
        simulated=False,
        i2c=i2c,
    )
