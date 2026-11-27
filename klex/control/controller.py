"""The controller: the one object that runs the device.

It owns the hardware bundle, executes all flows in a worker thread and offers
thread-safe commands plus an observable status. The public interface is
described in ``docs/schnittstellen.md``, section 12.
"""

from __future__ import annotations

from klex.color.mix import total_ml
from klex.control.calibration import CalibrationMixin
from klex.control.sessions import (
    CameraCalibrationSession,
    DataCaptureSession,
    PatchCalibrationSession,
    PumpCalibrationSession,
    SelftestSession,
    SensorCalibrationSession,
)
from klex.control.state import State
from klex.control.status import (
    CalibrationInfo,
    Command,
    DataCaptureInfo,
    Mode,
    SelftestInfo,
)

_C = Command


class Controller(CalibrationMixin):
    def _allowed(self) -> frozenset[Command]:
        """Which commands are possible now (chapter 4.2: buttons follow the state)."""
        state = self._machine.state
        if self._stop is not None:
            return frozenset()
        if state is State.ABORT:
            waiting = self._busy or self._estop_pressed
            return frozenset() if waiting else frozenset({_C.ACKNOWLEDGE})
        if self._training:
            return frozenset()  # a fit cannot be interrupted, and it moves nothing
        if self._busy:
            return frozenset({_C.ABORT})

        allowed: set[Command] = set()
        session = self._session
        has_camera = self._camera_cal is not None
        has_sensor = self._sensor_cal is not None
        if self._mode in (Mode.NONE, Mode.MIX):
            if state is State.IDLE:
                allowed |= {
                    _C.SET_TARGET,
                    _C.START_PUMP_CALIBRATION,
                    _C.START_PATCH_CALIBRATION,
                    _C.START_SENSOR_CALIBRATION,
                    _C.RETRAIN_MODEL,
                }
                if not self.card.is_list:
                    allowed.add(_C.START_CAMERA_CALIBRATION)
                if has_camera:
                    allowed.add(_C.CAPTURE)
                if has_sensor:
                    allowed |= {_C.START_DATA_CAPTURE, _C.START_SELFTEST}
            elif state is State.SELECT:
                allowed |= {_C.SELECT_COLOUR, _C.SET_TARGET, _C.CAPTURE, _C.ABORT}
            elif state is State.RECIPE:
                allowed |= {_C.SET_TARGET, _C.ABORT}
                if has_camera:
                    allowed.add(_C.CAPTURE)
                if self._recipe is not None and self._recipe.reachable and has_sensor:
                    allowed.add(_C.START_MIX)
            elif state is State.DONE:
                allowed.add(_C.RESET)
        elif isinstance(session, DataCaptureSession):
            allowed |= {_C.END_SESSION, _C.CONFIRM_CUP_CHANGE}
            if self._prompt is None:
                allowed.add(_C.ADD_DATA_POINT)
                if total_ml(self._cup) > 0:
                    allowed.add(_C.MEASURE_CUP)
        elif isinstance(session, SelftestSession):
            if session.index < len(session.targets):
                allowed |= {_C.CONFIRM_CUP_CHANGE, _C.ABORT}
            else:
                allowed.add(_C.RESET)
        elif isinstance(session, PumpCalibrationSession):
            allowed.add(_C.END_SESSION)
            if session.pending_s is None:
                allowed.add(_C.RUN_PUMP_CALIBRATION)
                if session.flow is not None:
                    allowed.add(_C.SAVE_CALIBRATION)
            else:
                allowed.add(_C.ENTER_PUMP_AMOUNT)
        elif isinstance(session, CameraCalibrationSession):
            allowed |= {_C.END_SESSION, _C.CAPTURE_CAMERA_CALIBRATION}
            if session.result is not None:
                allowed.add(_C.SAVE_CALIBRATION)
        elif isinstance(session, PatchCalibrationSession):
            allowed |= {_C.END_SESSION, _C.CAPTURE_FLAT_FRAME}
            if session.flat == "pending":
                allowed.add(_C.SKIP_FLAT_FRAME)
            else:
                allowed.add(_C.CAPTURE_PATCH)
                if session.calibrator.samples:
                    allowed.add(_C.REMOVE_PATCH)
                if session.calibrator.can_finish:
                    allowed.add(_C.FINISH_PATCH_CALIBRATION)
        elif isinstance(session, SensorCalibrationSession):
            allowed.add(_C.END_SESSION)
            info = self._calibration_info()
            assert info is not None
            if info.next_step != "patch" or len(session.patches) < info.patches_total:
                allowed.add(_C.MEASURE_SENSOR_STEP)
            if info.can_save:
                allowed.add(_C.SAVE_CALIBRATION)
        return frozenset(allowed)

    def _session_infos(
        self,
    ) -> tuple[DataCaptureInfo | None, SelftestInfo | None, CalibrationInfo | None]:
        session = self._session
        data_capture = selftest = None
        if isinstance(session, DataCaptureSession):
            data_capture = DataCaptureInfo(
                series=session.series,
                cup_number=session.cup_number,
                points_in_cup=session.points_in_cup,
                points_total=session.points_total,
                room_ml=self.settings.mixing.max_volume_ml - total_ml(self._cup),
                source="random" if session.plan is None else "plan",
                steps_left_in_cup=self._plan_steps_left(session),
            )
        elif isinstance(session, SelftestSession):
            selftest = SelftestInfo(
                series=session.series,
                patches=tuple(patch.name for patch, _ in session.targets),
                next_index=session.index,
                results=tuple(session.results),
                finished=session.index >= len(session.targets),
            )
        return (data_capture, selftest, self._calibration_info())
