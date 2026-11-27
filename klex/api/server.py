"""Builds what ``python -m klex.api`` runs: hardware, database, one controller."""

from __future__ import annotations

import logging
import os
from dataclasses import replace

from klex.api.db import CalibrationKind, Database
from klex.config import Settings
from klex.control import Controller
from klex.hal import create_hardware
from klex.hal.factory import hardware_mode
from klex.hal.interfaces import Hardware

log = logging.getLogger(__name__)


def _sim_config(settings: Settings):
    from klex.hal.sim import ENV_SIM_OPTICS, ENV_SIM_SPEED, SimConfig

    base = SimConfig()
    speed = os.environ.get(ENV_SIM_SPEED, "").strip()
    optics = os.environ.get(ENV_SIM_OPTICS, "").strip().lower()
    return replace(
        base,
        # Instant virtual time is for tests. In front of a browser nobody
        # could follow it, so without an explicit wish the simulator runs at
        # a speed a person can watch.
        speed=float(speed) if speed else settings.api.sim_default_speed,
        optics=optics or base.optics,
    )


def seed_demo_calibrations(settings: Settings, db: Database, config) -> bool:
    """Simulator only: store the calibrations a user would have made before.

    They are measured on a twin of the virtual device that runs in instant
    time, the same way the guided flows measure them. Does nothing if any
    calibration exists already.
    """
    from klex.color import create_sensor_calibrator, load_reference_card
    from klex.hal.sim import create_sim_hardware
    from klex.hal.sim.bench import calibrate_camera, calibrate_pumps, calibrate_sensor
    from klex.vision import create_vision

    if db.list_calibrations():
        return False
    twin = create_sim_hardware(settings, replace(config, speed=0.0))
    try:
        twin.initialise()
        card = load_reference_card(settings)
        note = "Simulator, Vorführung"
        pumps = calibrate_pumps(twin)
        db.save_calibration(CalibrationKind.PUMP, pumps.to_dict(), note=note)
        sensor = calibrate_sensor(twin, create_sensor_calibrator(settings), card)
        db.save_calibration(CalibrationKind.SENSOR, sensor.to_dict(), note=note)
        vision = create_vision(settings)
        if settings.control.camera_calibration_default == "card":
            camera, way = calibrate_camera(twin, vision, card), "card frame"
        else:
            camera, way = _calibrate_camera_from_patches(twin, vision, card), "single patches"
        db.save_calibration(CalibrationKind.CAMERA, camera.to_dict(), note=f"{way}, {note}")
    finally:
        twin.close()
    return True


def _calibrate_camera_from_patches(twin, vision, card):
    """The way of the colour fan: flat frame of the empty box, then strip by strip."""
    from klex.api.sim import PATCH_COVERAGE
    from klex.hal.sim import ObjectScene

    calibrator = vision.start_patch_calibration(card.name)
    twin.world.scene = ObjectScene()
    calibrator.set_flat(twin.camera.capture())
    for patch in card.patches:
        twin.world.scene = ObjectScene(((patch.lab, 1.0),), coverage=PATCH_COVERAGE)
        calibrator.add_patch(twin.camera.capture(), patch.name, patch.lab)
    return calibrator.finish().calibration


def build_controller(settings: Settings, demo: bool = False) -> Controller:
    """Create the hardware from ``KLEX_HW``, open the database, build the controller.

    The controller is not started yet: nothing is initialised (F06).
    """
    db = Database(settings.paths.database)
    hw: Hardware
    if hardware_mode() == "sim":
        from klex.hal.sim import create_sim_hardware

        config = _sim_config(settings)
        # The heartbeat window is measured on the device clock. On a virtual
        # clock that runs faster than real time it would close before the
        # browser can send its next sign of life, so it is stretched to stay
        # the same in real seconds. Speed 0 (instant time) switches it off.
        window = settings.control.heartbeat_timeout_s * config.speed
        settings = settings.with_overrides({"control": {"heartbeat_timeout_s": window}})
        if demo and seed_demo_calibrations(settings, db, config):
            log.info("simulator: demo calibrations stored")
        hw = create_sim_hardware(settings, config)
        log.info("simulated device, %g times real time", config.speed)
    else:
        if demo:
            raise SystemExit("--demo gibt es nur mit dem simulierten Gerät (KLEX_HW=sim).")
        hw = create_hardware(settings, "real")
    return Controller(settings, hw, db)
