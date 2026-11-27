"""Real drivers for the Raspberry Pi. Written by session S6.

This package is only imported when ``KLEX_HW=real``. Hardware libraries
(picamera2, I2C, GPIO, SPI) must be imported inside this package only, so that
everything else loads on a normal Linux machine.

S6 implements one class per Protocol of ``klex.hal.interfaces`` (suggested
files: ``pumps.py``, ``stirrer.py``, ``sensor.py``, ``camera.py``,
``display.py``, ``estop.py``) and fills in ``create_real_hardware``.
"""

from __future__ import annotations

from klex.config import Settings
from klex.hal.interfaces import Hardware


def create_real_hardware(settings: Settings) -> Hardware:
    """Build the real device. Nothing may be switched on here (F06)."""
    raise NotImplementedError(
        "the real drivers are not written yet (session S6), run with KLEX_HW=sim"
    )
