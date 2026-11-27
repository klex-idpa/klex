"""Shared start-up of the bring-up tests in this folder.

Each test initialises only the one component it is about, through the real
driver of ``klex.hal.real``, so it tests the wiring and the driver together.
The settings are the ones the device software uses (``klex.toml`` included).
"""

from __future__ import annotations

import sys

from klex.config import Settings, load_settings
from klex.hal import HardwareFault
from klex.hal.interfaces import Hardware


def build(hardware: Hardware | None = None) -> tuple[Settings, Hardware]:
    """The real device, not initialised. Tests pass in a device on fakes."""
    from klex.hal.real import create_real_hardware

    settings = load_settings()
    return settings, hardware or create_real_hardware(settings)


def start(device, name: str) -> bool:
    """Initialise one component and say in German what happened."""
    try:
        device.initialise()
    except HardwareFault as exc:
        print(f"FEHLER: {name} lässt sich nicht in Betrieb nehmen.", file=sys.stderr)
        print(f"  {exc.fault}", file=sys.stderr)
        return False
    print(f"{name}: in Betrieb.")
    return True
