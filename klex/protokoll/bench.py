"""The device under test: hardware, database and Controller for one protocol run.

The tests never talk to pumps or stirrer themselves. Everything that moves
goes through the commands of the Controller, the same way the dashboard does
it. The bench only starts and restarts the device, waits for flows and looks
things up in the database.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from typing import Any

from klex.api.db import CalibrationKind, Database
from klex.color.optimizer import Recipe
from klex.color.reference import Patch
from klex.config import Settings
from klex.control import Command, CommandError, Controller, Mode, State, Status
from klex.hal import PumpCalibration, create_hardware, hardware_mode
from klex.protokoll.person import Person
from klex.vision.api import CameraCalibration


class NotRunnable(Exception):
    """A test cannot be carried out. The message is German and says why."""


class Stopped(Exception):
    """The device went to Abbruch although the test did not ask for it."""


class Bench:
    def __init__(self, settings: Settings, db: Database, person: Person) -> None:
        # The runner is no dashboard and sends no sign of life.
        self._base = settings.with_overrides({"control": {"heartbeat_timeout_s": 0.0}})
        # What the device itself would use (F63), for the tests about the dashboard.
        self.heartbeat_timeout_s = settings.control.heartbeat_timeout_s
        # The settings the device runs with right now; a test may restart it
        # with other values.
        self.settings = self._base
        self.db = db
        self.person = person
        self.hw: Any = None
        self.controller: Controller | None = None
        self.steps: frozenset[str] | None = None
        # Longest wait for one flow, in real seconds: a complete run may take
        # the whole time of F44.
        self.patience_s = self.settings.mixing.max_total_time_s + 180.0
        self._reachable: tuple[Patch, Recipe] | None = None

    # Life cycle -------------------------------------------------------------

    def start(
        self,
        overrides: dict[str, dict[str, Any]] | None = None,
        before_start: Callable[[Any], None] | None = None,
        watched: bool = False,
        sim_speed: float = 0.0,
    ) -> Status:
        """Build the device and start the Controller, as after power-on.

        ``watched`` switches the heartbeat monitoring on, for the tests with a
        dashboard. ``sim_speed`` lets a simulated device run at that factor
        on real time instead of instantly: a browser, and a connection that
        is lost for some seconds, only exist in real time.
        """
        settings = self._base.with_overrides(overrides) if overrides else self._base
        simulated = hardware_mode() == "sim"
        if watched:
            # Measured on the device clock, so the window is stretched with
            # the speed of the simulator to stay the same in real seconds.
            factor = sim_speed if simulated and sim_speed > 0 else 1.0
            settings = settings.with_overrides(
                {"control": {"heartbeat_timeout_s": self.heartbeat_timeout_s * factor}}
            )
        self.settings = settings
        if simulated and sim_speed > 0:
            from klex.hal.sim import ENV_SIM_OPTICS, SimConfig, create_sim_hardware

            optics = os.environ.get(ENV_SIM_OPTICS, "").strip().lower() or SimConfig().optics
            self.hw = create_sim_hardware(settings, SimConfig(speed=sim_speed, optics=optics))
        else:
            self.hw = create_hardware(settings)
        if before_start is not None:
            before_start(self.hw)
        self.person.attach(self.hw)
        self.controller = Controller(settings, self.hw, self.db)
        return self.controller.startup()

    def stop(self) -> None:
        if self.controller is not None:
            self.controller.shutdown()
            self.controller = None

    def restart(
        self,
        overrides: dict[str, dict[str, Any]] | None = None,
        before_start: Callable[[Any], None] | None = None,
        watched: bool = False,
        sim_speed: float = 0.0,
    ) -> Status:
        self.stop()
        return self.start(overrides, before_start, watched, sim_speed)

    # About the device -------------------------------------------------------

    @property
    def simulated(self) -> bool:
        return bool(self.hw.simulated)

    @property
    def device_text(self) -> str:
        if self.simulated:
            return f"Simulator, Optik «{self.hw.world.config.optics}»"
        return "echtes Gerät"

    def stamp(self) -> str:
        """Makes series names of this run unique in the database."""
        return f"{datetime.now():%Y%m%d-%H%M%S}"

    # Waiting ----------------------------------------------------------------

    def wait(self) -> Status:
        """Wait until the flow that was started has ended, however it ended."""
        return self.controller.wait_idle(self.patience_s)

    def done(self) -> Status:
        """Wait for the flow and insist that it was not stopped."""
        status = self.wait()
        if status.state is State.ABORT:
            raise Stopped(status.reason_text or "Abbruch")
        return status

    def on_state(self, state: State, action: Callable[[], None]) -> None:
        """Run ``action`` once, when ``state`` is entered the next time.

        The action runs on the control thread and must return at once.
        """
        fired: list[bool] = []

        def listener(status: Status) -> None:
            if status.state is state and not fired:
                fired.append(True)
                action()

        self.controller.subscribe(listener)

    def after(self, delay_s: float, action: Callable[[], None]) -> None:
        """Run ``action`` after ``delay_s`` seconds of device time."""
        clock = self.hw.clock
        if hasattr(clock, "call_later"):
            clock.call_later(delay_s, action)
        else:
            timer = threading.Timer(delay_s, action)
            timer.daemon = True
            timer.start()

    # Preconditions ----------------------------------------------------------

    def require(self, *needs: str) -> None:
        """Refuse a test whose calibrations or model are missing."""
        status = self.controller.status()
        missing = []
        texts = {
            "pump": "Pumpenkalibrierung",
            "camera": "Kamerakalibrierung",
            "sensor": "Sensorkalibrierung",
        }
        for need in needs:
            if need == "model":
                if not (status.model and status.model.fitted):
                    missing.append("Mischmodell aus Datenpunkten")
            elif getattr(status.calibrated, need) is None:
                missing.append(texts[need])
        if status.state is not State.IDLE or status.mode is not Mode.NONE:
            missing.append(f"Gerät im Leerlauf (ist: {status.state.value})")
        if missing:
            raise NotRunnable("Voraussetzung fehlt: " + ", ".join(missing))

    def pump_calibration(self) -> PumpCalibration:
        record = self.db.latest_calibration(CalibrationKind.PUMP)
        if record is None:
            raise NotRunnable("Voraussetzung fehlt: Pumpenkalibrierung")
        return PumpCalibration.from_dict(record.data)

    def camera_calibration(self) -> CameraCalibration:
        record = self.db.latest_calibration(CalibrationKind.CAMERA)
        if record is None:
            raise NotRunnable("Voraussetzung fehlt: Kamerakalibrierung")
        return CameraCalibration.from_dict(record.data)

    def camera_calibrated_from_patches(self) -> bool:
        """Whether the reference is laid in patch by patch instead of as one card.

        A list of patches (one row, as for a colour fan) has no grid a single
        frame could show. With a grid card it depends on how the active
        calibration was made, which its note in the database tells.
        """
        if self.controller.card.rows == 1:
            return True
        record = self.db.latest_calibration(CalibrationKind.CAMERA)
        return record is not None and "single patches" in record.note

    def reachable_patch(self) -> tuple[Patch, Recipe]:
        """A patch of the reference card the model can mix, with its recipe."""
        if self._reachable is None:
            limit = self.settings.mixing.unreachable_delta_e / 2
            for patch in self.controller.card.patches:
                recipe = self.controller.optimizer.first_recipe(patch.lab)
                if recipe.reachable and recipe.expected_delta_e <= limit:
                    self._reachable = (patch, recipe)
                    break
            else:
                raise NotRunnable(
                    "Kein Feld der Referenzkarte liegt sicher im erreichbaren Farbraum."
                )
        return self._reachable

    # Looking at the device --------------------------------------------------

    def nothing_runs(self) -> bool:
        """What the drivers report: no pump commanded, stirrer off."""
        return self.hw.pumps.running() is None and not self.hw.stirrer.is_on()

    def disarmed(self) -> bool:
        return not self.hw.pumps.is_armed() and not self.hw.stirrer.is_armed()

    def recover(self) -> None:
        """Bring the device back to Leerlauf after a test, whatever state it left."""
        controller = self.controller
        if controller is None:
            return
        with suppress(TimeoutError):
            controller.wait_idle(self.patience_s)
        for _ in range(4):
            status = controller.status()
            if status.state is State.IDLE and status.mode is Mode.NONE:
                return
            for command in (
                Command.ACKNOWLEDGE,
                Command.END_SESSION,
                Command.RESET,
                Command.ABORT,
            ):
                if status.allows(command):
                    with suppress(CommandError):
                        getattr(controller, command.value)()
                    break
            else:
                return
            with suppress(TimeoutError):
                controller.wait_idle(self.patience_s)
