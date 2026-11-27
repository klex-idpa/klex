"""Choose the simulated or the real device from ``KLEX_HW``."""

from __future__ import annotations

import os
from pathlib import Path

from klex.config import ENV_HW, Settings, load_settings
from klex.hal.interfaces import Hardware

_PI_MODEL_FILE = Path("/proc/device-tree/model")


def running_on_pi() -> bool:
    try:
        return "Raspberry Pi" in _PI_MODEL_FILE.read_text(errors="ignore")
    except OSError:
        return False


def hardware_mode() -> str:
    """``sim`` or ``real``. Without ``KLEX_HW``: real on the Pi, sim elsewhere."""
    mode = os.environ.get(ENV_HW, "").strip().lower()
    if not mode:
        return "real" if running_on_pi() else "sim"
    if mode not in ("sim", "real"):
        raise ValueError(f"{ENV_HW} must be 'sim' or 'real', not {mode!r}")
    return mode


def create_hardware(settings: Settings | None = None, mode: str | None = None) -> Hardware:
    """Build the device. Nothing is initialised or switched on yet (F06)."""
    settings = settings or load_settings()
    mode = mode or hardware_mode()
    if mode == "sim":
        from klex.hal.sim import create_sim_hardware

        return create_sim_hardware(settings)
    if mode == "real":
        # Imported late: this is the only place that pulls in hardware libraries.
        from klex.hal.real import create_real_hardware

        return create_real_hardware(settings)
    raise ValueError(f"unknown hardware mode: {mode!r}")
