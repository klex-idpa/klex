"""Guided calibrations of pumps, camera and sensor (F53, F11, F41).

Each one is a short dialogue: the device does one step, the user does the
next (weigh, lay the card in, hold a patch under the sensor). Nothing is
stored until ``save_calibration``; from then on the result is the active
calibration and carries its date.
"""

from __future__ import annotations

from klex.api.db import CalibrationKind, EventKind
from klex.config import N_CHANNELS
from klex.control import texts
from klex.control.core import CommandError
from klex.control.modes import ModesMixin
from klex.control.sessions import (
    CameraCalibrationSession,
    PatchCalibrationSession,
    PumpCalibrationSession,
    SensorCalibrationSession,
)
from klex.control.state import State
from klex.control.status import CalibrationInfo, Command, Mode, PatchState, Prompt
from klex.hal.interfaces import Component, HardwareFault
from klex.hal.pump_calibration import PumpCalibration

MIN_SENSOR_PATCHES = 3


class CalibrationMixin(ModesMixin):
    # Pumps --------------------------------------------------------------------

    def start_pump_calibration(self, channel: int) -> None:
        """Open the calibration of one pump. Needs a measuring cup under the head."""
        if not isinstance(channel, int) or not 0 <= channel < N_CHANNELS:
            raise CommandError("Diese Pumpe gibt es nicht.")
        with self._command(Command.START_PUMP_CALIBRATION):
            self._clear_run()
            self._session = PumpCalibrationSession(channel=channel)
            self._mode = Mode.CALIBRATE_PUMP
            self._prompt = Prompt.MEASURING_CUP

    def run_pump_calibration(self, seconds: float | None = None) -> None:
        """Run the chosen pump for a fixed time (F53).

        Without ``seconds`` the suggested time is used: long and short runs
        take turns, because only two different run times tell flow rate and
        afterflow apart.
        """
        with self._command(Command.RUN_PUMP_CALIBRATION):
            session = self._pump_session()
            run_s = self._suggested_run_s(session) if seconds is None else float(seconds)
            if not 0 < run_s <= self.settings.dosing.max_run_s:
                raise CommandError("Die Laufzeit ist ungültig.")
            self._launch(lambda: self._job_pump_run(session, run_s))

    def enter_pump_amount(self, measured_ml: float) -> None:
        """The amount the user measured for the last run, in ml."""
        with self._command(Command.ENTER_PUMP_AMOUNT):
            session = self._pump_session()
            try:
                amount = float(measured_ml)
            except (TypeError, ValueError):
                raise CommandError("Die Menge ist keine Zahl.") from None
            if not amount > 0 or session.pending_s is None:
                raise CommandError("Die Menge muss grösser als 0 sein.")
            runs = [*session.runs, (session.pending_s, amount)]
            flow, afterflow = PumpCalibration.fit_runs(runs)
            if flow <= 0:
                raise CommandError("Aus diesen Werten ergibt sich keine Fördermenge.")
            session.runs = runs
            session.pending_s = None
            session.flow, session.afterflow = flow, afterflow
            self._prompt = Prompt.MEASURING_CUP

    def _pump_session(self) -> PumpCalibrationSession:
        session = self._session
        assert isinstance(session, PumpCalibrationSession)
        return session

    def _suggested_run_s(self, session: PumpCalibrationSession) -> float:
        dosing = self.settings.dosing
        long_run = len(session.runs) % 2 == 0
        return dosing.calibration_run_s if long_run else dosing.calibration_short_run_s

    def _job_pump_run(self, session: PumpCalibrationSession, seconds: float) -> None:
        self._precheck(Component.PUMPS, Component.ESTOP)
        with self._lock:
            self._prompt = None
        self._set_state(State.DOSE)
        # Not booked: the liquid goes into a measuring cup, not into a mix.
        run = self._actuators.run_pump(session.channel, seconds)
        if not run.completed:
            self._interrupted()
        with self._lock:
            session.pending_s = run.actual_s
            self._prompt = Prompt.ENTER_AMOUNT
            self._machine.to(State.IDLE)

    # Camera -------------------------------------------------------------------

    def start_camera_calibration(self) -> None:
        """Open the camera calibration from one frame of a grid card (F11)."""
        if self.card.is_list:
            # A list has no layout, so there is no patch to find in a frame.
            raise CommandError(texts.LIST_HAS_NO_GRID)
        with self._command(Command.START_CAMERA_CALIBRATION):
            self._clear_run()
            self._session = CameraCalibrationSession()
            self._mode = Mode.CALIBRATE_CAMERA
            self._prompt = Prompt.PLACE_CARD

    def capture_camera_calibration(self) -> None:
        """Photograph the reference card and compute the correction matrix (F11)."""
        with self._command(Command.CAPTURE_CAMERA_CALIBRATION):
            session = self._session
            assert isinstance(session, CameraCalibrationSession)
            self._launch(lambda: self._job_camera_calibration(session))

    def _job_camera_calibration(self, session: CameraCalibrationSession) -> None:
        self._set_state(State.CAPTURE)
        frame = self._capture_frame()
        message = None
        try:
            result = self.vision.calibrate(frame, self.card)
        except ValueError as exc:
            # A misplaced or wrong card: say why and let the user try again.
            # The user reads German; the technical text goes to the log.
            result = None
            message = texts.card_problem(exc)
            self._log_event(EventKind.INFO, message, details={"error": str(exc)})
        with self._lock:
            session.result = result
            self._message = message
            self._machine.to(State.IDLE)

    # Camera from single patches -----------------------------------------------

    def start_patch_calibration(self) -> None:
        """Open the camera calibration from single patches (F11, F53).

        For a reference without a grid, such as a colour fan: every patch of
        the reference list is laid at the patch place and captured on its own.
        """
        with self._command(Command.START_PATCH_CALIBRATION):
            self._clear_run()
            self._session = PatchCalibrationSession(
                calibrator=self.vision.start_patch_calibration(self.card.name)
            )
            self._mode = Mode.CALIBRATE_CAMERA_PATCHES
            self._prompt = Prompt.FLAT_FRAME

    def capture_flat_frame(self) -> None:
        """Capture the empty photo box. It gives the falloff towards the frame edge.

        Recommended as the first step, possible at any time before finishing.
        """
        with self._command(Command.CAPTURE_FLAT_FRAME):
            session = self._patch_session()
            self._launch(lambda: self._job_flat_frame(session))

    def skip_flat_frame(self) -> None:
        """Go on without a flat frame. Colours are then right at the patch place only."""
        with self._command(Command.SKIP_FLAT_FRAME):
            session = self._patch_session()
            session.flat = "skipped"
            self._prompt = self._patch_prompt(session)

    def capture_patch(self, patch: int | None = None) -> None:
        """Capture the patch that lies at the patch place.

        Without ``patch`` it is taken as the next patch of the reference list
        not captured yet. ``patch`` (index in the list, from 0) picks one out
        of order or captures one again.
        """
        with self._command(Command.CAPTURE_PATCH):
            session = self._patch_session()
            index = self._next_open_patch(session) if patch is None else patch
            if index is None:
                raise CommandError("Alle Farbfelder sind aufgenommen.")
            if not isinstance(index, int) or not 0 <= index < len(self.card.patches):
                raise CommandError("Dieses Farbfeld gibt es nicht.")
            self._launch(lambda: self._job_patch(session, index))

    def remove_patch(self, patch: int) -> None:
        """Take a captured patch out again, for example a wrong strip of the fan."""
        with self._command(Command.REMOVE_PATCH):
            session = self._patch_session()
            if not isinstance(patch, int) or not 0 <= patch < len(self.card.patches):
                raise CommandError("Dieses Farbfeld gibt es nicht.")
            name = self.card.patches[patch].name
            if name not in {sample.name for sample in session.calibrator.samples}:
                raise CommandError("Dieses Farbfeld ist nicht aufgenommen.")
            session.calibrator.remove_patch(name)
            session.report, session.saved = None, False
            self._prompt = self._patch_prompt(session)

    def finish_patch_calibration(self) -> None:
        """Compute the calibration from the captured patches, store it and use it.

        The flow stays open afterwards and shows the residual of every patch.
        Patches may still be repeated and the calibration finished again;
        ``end_session`` leaves.
        """
        with self._command(Command.FINISH_PATCH_CALIBRATION):
            session = self._patch_session()
            self._launch(lambda: self._job_finish_patches(session))

    def _patch_session(self) -> PatchCalibrationSession:
        session = self._session
        assert isinstance(session, PatchCalibrationSession)
        return session

    def _next_open_patch(self, session: PatchCalibrationSession) -> int | None:
        captured = {sample.name for sample in session.calibrator.samples}
        return next(
            (i for i, patch in enumerate(self.card.patches) if patch.name not in captured), None
        )

    def _patch_prompt(self, session: PatchCalibrationSession) -> Prompt | None:
        if session.flat == "pending":
            return Prompt.FLAT_FRAME
        return None if self._next_open_patch(session) is None else Prompt.PLACE_PATCH

    def _calibration_step_failed(self, exc: ValueError, subject: str) -> str:
        """A step the user can repeat: German reason to the user, the rest to the log."""
        message = texts.calibration_problem(exc, subject)
        self._log_event(EventKind.INFO, message, details={"error": str(exc)})
        return message

    def _job_flat_frame(self, session: PatchCalibrationSession) -> None:
        self._set_state(State.CAPTURE)
        frame = self._capture_frame()
        message = None
        try:
            session.calibrator.set_flat(frame)
        except ValueError as exc:
            message = self._calibration_step_failed(exc, "flat")
        with self._lock:
            if message is None:
                session.flat = "done"
                session.report, session.saved = None, False
            self._message = message
            self._prompt = self._patch_prompt(session)
            self._machine.to(State.IDLE)

    def _job_patch(self, session: PatchCalibrationSession, index: int) -> None:
        patch = self.card.patches[index]
        self._set_state(State.CAPTURE)
        frame = self._capture_frame()
        message = None
        try:
            sample = session.calibrator.add_patch(frame, patch.name, patch.lab)
        except ValueError as exc:
            message = self._calibration_step_failed(exc, "patch")
        else:
            if sample.saturated:
                message = (
                    f"Das Farbfeld «{patch.name}» ist überbelichtet und zählt nicht. "
                    "Es bleibt in der Liste und kann wiederholt oder entfernt werden."
                )
        with self._lock:
            session.report, session.saved = None, False
            self._message = message
            self._prompt = self._patch_prompt(session)
            self._machine.to(State.IDLE)

    def _job_finish_patches(self, session: PatchCalibrationSession) -> None:
        message = None
        try:
            report = session.calibrator.finish()
        except ValueError as exc:
            report = None
            message = self._calibration_step_failed(exc, "fit")
        if report is not None:
            at = self.hw.clock.wall()
            usable = sum(1 for p in report.patches if p.delta_e is not None)
            self.db.save_calibration(
                CalibrationKind.CAMERA,
                report.calibration.to_dict(),
                at=at,
                note=f"{usable} single patches, flat frame {session.flat}",
            )
            stored = self.db.latest_calibration(CalibrationKind.CAMERA).created_at
            self._activate(CalibrationKind.CAMERA, report.calibration, stored)
            message = (
                f"Kamerakalibrierung gespeichert: {usable} Farbfelder, "
                f"mittleres Delta E {report.mean_delta_e:.1f}"
            )
        with self._lock:
            session.report = report
            session.saved = report is not None
            self._message = message

    # Sensor -------------------------------------------------------------------

    def start_sensor_calibration(self) -> None:
        with self._command(Command.START_SENSOR_CALIBRATION):
            self._clear_run()
            self._session = SensorCalibrationSession()
            self._mode = Mode.CALIBRATE_SENSOR
            self._prompt = Prompt.SENSOR_DARK

    def measure_sensor_step(self, patch: int | None = None) -> None:
        """Measure the step the dialogue is at: dark, white, then card patches.

        ``patch`` picks a patch out of order or measures one again. Without it
        the next patch not measured yet is taken (F41).
        """
        with self._command(Command.MEASURE_SENSOR_STEP):
            session = self._sensor_session()
            step, index = self._sensor_step(session)
            if patch is not None:
                if step != "patch":
                    raise CommandError("Zuerst Dunkel- und Weisswert messen.")
                if not isinstance(patch, int) or not 0 <= patch < len(self.card.patches):
                    raise CommandError("Dieses Farbfeld gibt es nicht.")
                index = patch
            if step == "patch" and index is None:
                raise CommandError("Alle Farbfelder sind gemessen.")
            self._launch(lambda: self._job_sensor_step(session, step, index))

    def _sensor_session(self) -> SensorCalibrationSession:
        session = self._session
        assert isinstance(session, SensorCalibrationSession)
        return session

    def _sensor_step(self, session: SensorCalibrationSession) -> tuple[str, int | None]:
        if session.dark is None:
            return ("dark", None)
        if session.white is None:
            return ("white", None)
        missing = [i for i in range(len(self.card.patches)) if i not in session.patches]
        return ("patch", missing[0] if missing else None)

    def _job_sensor_step(
        self, session: SensorCalibrationSession, step: str, index: int | None
    ) -> None:
        if (fault := self.hw.sensor.check()) is not None:
            raise HardwareFault(fault)
        reading = self._measure(led=step != "dark")
        with self._lock:
            if step == "dark":
                session.dark = reading
            elif step == "white":
                session.white = reading
            elif index is not None:
                session.patches[index] = reading
            next_step, _ = self._sensor_step(session)
            self._prompt = {"white": Prompt.SENSOR_WHITE}.get(next_step, Prompt.SENSOR_PATCH)
            self._machine.to(State.IDLE)

    # Saving -------------------------------------------------------------------

    def save_calibration(self) -> None:
        """Store the result of the open calibration with its date and use it."""
        with self._command(Command.SAVE_CALIBRATION):
            session = self._session
            at = self.hw.clock.wall()
            if isinstance(session, PumpCalibrationSession):
                assert session.flow is not None
                value = self._pump_cal.with_channel(
                    session.channel, session.flow, session.afterflow
                )
                kind = CalibrationKind.PUMP
                note = f"channel {session.channel}, {len(session.runs)} runs"
            elif isinstance(session, CameraCalibrationSession):
                assert session.result is not None
                value, kind, note = session.result, CalibrationKind.CAMERA, ""
            else:
                session = self._sensor_session()
                assert session.dark is not None and session.white is not None
                patches = [
                    (reading, self.card.patches[index].lab)
                    for index, reading in sorted(session.patches.items())
                ]
                try:
                    value = self.calibrator.calibrate(session.dark, session.white, patches)
                except ValueError:
                    raise CommandError(
                        "Aus diesen Messungen lässt sich keine Kalibrierung berechnen."
                    ) from None
                kind, note = CalibrationKind.SENSOR, f"{len(patches)} patches"
            self.db.save_calibration(kind, value.to_dict(), at=at, note=note)
            # The date as the database keeps it, so that it reads the same after a restart.
            self._activate(kind, value, self.db.latest_calibration(kind).created_at)
            self._end_session()

    def _calibration_info(self) -> CalibrationInfo | None:
        session = self._session
        if isinstance(session, PumpCalibrationSession):
            return CalibrationInfo(
                kind="pump",
                can_save=session.flow is not None and session.pending_s is None,
                channel=session.channel,
                runs=tuple(session.runs),
                pending_run_s=session.pending_s,
                suggested_run_s=self._suggested_run_s(session),
                flow_ml_per_s=session.flow,
                afterflow_ml=None if session.flow is None else session.afterflow,
            )
        if isinstance(session, CameraCalibrationSession):
            result = session.result
            return CalibrationInfo(
                kind="camera",
                can_save=result is not None,
                residual_delta_e=None if result is None else result.residual_delta_e,
                patches_total=len(self.card.patches),
            )
        if isinstance(session, PatchCalibrationSession):
            return self._patch_calibration_info(session)
        if isinstance(session, SensorCalibrationSession):
            step, index = self._sensor_step(session)
            patch = None if index is None else self.card.patches[index]
            return CalibrationInfo(
                kind="sensor",
                can_save=(
                    session.dark is not None
                    and session.white is not None
                    and len(session.patches) >= MIN_SENSOR_PATCHES
                ),
                next_step=step,
                next_patch=index,
                next_patch_name=None if patch is None else patch.name,
                next_patch_lab=None if patch is None else patch.lab,
                patches_measured=tuple(sorted(session.patches)),
                patches_total=len(self.card.patches),
            )
        return None

    def _patch_calibration_info(self, session: PatchCalibrationSession) -> CalibrationInfo:
        calibrator = session.calibrator
        samples = {sample.name: sample for sample in calibrator.samples}
        report = session.report
        residuals = {} if report is None else {p.name: p.delta_e for p in report.patches}
        patches = []
        for index, patch in enumerate(self.card.patches):
            sample = samples.get(patch.name)
            state = "open" if sample is None else "saturated" if sample.saturated else "ok"
            patches.append(
                PatchState(index, patch.name, patch.lab, state, residuals.get(patch.name))
            )
        following = self._next_open_patch(session)
        upcoming = None if following is None else self.card.patches[following]
        known = [value for value in residuals.values() if value is not None]
        return CalibrationInfo(
            kind="camera_patches",
            can_save=False,  # finishing stores the result, there is no separate save
            next_patch=following,
            next_patch_name=None if upcoming is None else upcoming.name,
            next_patch_lab=None if upcoming is None else upcoming.lab,
            patches_measured=tuple(p.index for p in patches if p.state != "open"),
            patches_total=len(patches),
            residual_delta_e=None if report is None else report.mean_delta_e,
            flat=session.flat,
            usable=calibrator.usable,
            needed=calibrator.needed,
            can_finish=bool(calibrator.can_finish),
            patches=tuple(patches),
            max_delta_e=max(known) if known else None,
            saved=session.saved,
        )
