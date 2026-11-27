"""Simulated device: one virtual world behind all hardware interfaces."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace

from klex.config import Settings
from klex.hal.interfaces import Hardware
from klex.hal.sim.clock import SimClock
from klex.hal.sim.devices import (
    SimCamera,
    SimColourSensor,
    SimEmergencyStop,
    SimPumpBank,
    SimStatusDisplay,
    SimStirrer,
)
from klex.hal.sim.scene import CardScene, ObjectScene, Scene
from klex.hal.sim.world import SimConfig, SimWorld

ENV_SIM_SPEED = "KLEX_SIM_SPEED"
ENV_SIM_OPTICS = "KLEX_SIM_OPTICS"

__all__ = [
    "ENV_SIM_OPTICS",
    "ENV_SIM_SPEED",
    "CardScene",
    "ObjectScene",
    "Scene",
    "SimClock",
    "SimConfig",
    "SimHardware",
    "SimWorld",
    "create_sim_hardware",
]


@dataclass(kw_only=True)
class SimHardware(Hardware):
    """``Hardware`` plus the handle on the virtual world, for tests and demos."""

    world: SimWorld


def create_sim_hardware(
    settings: Settings | None = None, config: SimConfig | None = None
) -> SimHardware:
    """Build a simulated device. Nothing is initialised yet (F06).

    Without ``config`` two environment variables shape the device:
    ``KLEX_SIM_SPEED`` (unset or 0 is instant virtual time, 1 is real time,
    10 is ten times faster) and ``KLEX_SIM_OPTICS`` (``shares``, the default,
    or ``path``, see ``SimConfig.optics``). An explicit ``config`` wins.
    """
    if config is None:
        config = replace(
            SimConfig(),
            speed=float(os.environ.get(ENV_SIM_SPEED, "0") or 0),
            optics=os.environ.get(ENV_SIM_OPTICS, "").strip().lower() or SimConfig().optics,
        )
    world = SimWorld(settings, config)
    return SimHardware(
        clock=world.clock,
        pumps=SimPumpBank(world),
        stirrer=SimStirrer(world),
        sensor=SimColourSensor(world),
        camera=SimCamera(world),
        display=SimStatusDisplay(world),
        estop=SimEmergencyStop(world),
        simulated=True,
        world=world,
    )
