"""The observable status of the controller and the names of its commands.

A ``Status`` is an immutable snapshot. The dashboard renders it
and enables its buttons from ``allowed_commands``. ``to_dict()`` gives plain
JSON data.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, StrEnum
from typing import Any

import numpy as np

from klex.color.lab import Lab
from klex.color.mix import Volumes
from klex.color.optimizer import Recipe
from klex.control.state import EndReason, State
from klex.vision.api import DominantColour


class Mode(StrEnum):
    """What the device is being used for right now (chapter "Betriebsarten")."""

    NONE = "none"
    MIX = "mix"  # F50
    DATA_CAPTURE = "data_capture"  # F51
    SELFTEST = "selftest"  # F52
    CALIBRATE_PUMP = "calibrate_pump"  # F53
    CALIBRATE_CAMERA = "calibrate_camera"  # F53, one frame of a grid card
    CALIBRATE_CAMERA_PATCHES = "calibrate_camera_patches"  # F53, patch by patch
    CALIBRATE_SENSOR = "calibrate_sensor"  # F53


class Command(StrEnum):
    """Every command of the controller. The value is the method name."""

    CAPTURE = "capture"
    SELECT_COLOUR = "select_colour"
    SET_TARGET = "set_target"
    START_MIX = "start_mix"
    ABORT = "abort"
    ACKNOWLEDGE = "acknowledge"
    RESET = "reset"
    START_DATA_CAPTURE = "start_data_capture"
    ADD_DATA_POINT = "add_data_point"
    MEASURE_CUP = "measure_cup"
    CONFIRM_CUP_CHANGE = "confirm_cup_change"
    START_SELFTEST = "start_selftest"
    RETRAIN_MODEL = "retrain_model"
    START_PUMP_CALIBRATION = "start_pump_calibration"
    RUN_PUMP_CALIBRATION = "run_pump_calibration"
    ENTER_PUMP_AMOUNT = "enter_pump_amount"
    START_CAMERA_CALIBRATION = "start_camera_calibration"
    CAPTURE_CAMERA_CALIBRATION = "capture_camera_calibration"
    START_PATCH_CALIBRATION = "start_patch_calibration"
    CAPTURE_FLAT_FRAME = "capture_flat_frame"
    SKIP_FLAT_FRAME = "skip_flat_frame"
    CAPTURE_PATCH = "capture_patch"
    REMOVE_PATCH = "remove_patch"
    FINISH_PATCH_CALIBRATION = "finish_patch_calibration"
    START_SENSOR_CALIBRATION = "start_sensor_calibration"
    MEASURE_SENSOR_STEP = "measure_sensor_step"
    SAVE_CALIBRATION = "save_calibration"
    END_SESSION = "end_session"


class Prompt(StrEnum):
    """What the device is waiting for the user to do."""

    CUP_CHANGE = "cup_change"  # put a fresh, empty cup in place, then confirm
    MEASURING_CUP = "measuring_cup"  # put a measuring cup under the dosing head
    ENTER_AMOUNT = "enter_amount"  # type in what the pump delivered
    PLACE_CARD = "place_card"  # lay the reference card into the photo box
    FLAT_FRAME = "flat_frame"  # empty the photo box for the flat frame, or skip it
    PLACE_PATCH = "place_patch"  # lay the named patch at the patch place in the box
    SENSOR_DARK = "sensor_dark"  # nothing to do, the LED is switched off
    SENSOR_WHITE = "sensor_white"  # white ground under the sensor
    SENSOR_PATCH = "sensor_patch"  # the named card patch under the sensor


PROMPT_TEXT: dict[Prompt, str] = {
    Prompt.CUP_CHANGE: "Leeren Becher einsetzen und bestätigen",
    Prompt.MEASURING_CUP: "Messbecher unter den Dosierkopf stellen",
    Prompt.ENTER_AMOUNT: "Gemessene Menge in ml eingeben",
    Prompt.PLACE_CARD: "Referenzkarte in die Fotobox legen",
    Prompt.FLAT_FRAME: "Fotobox leeren und Weissbild aufnehmen (empfohlen) oder überspringen",
    Prompt.PLACE_PATCH: "Farbfeld in der Fotobox an den Messort legen und aufnehmen",
    Prompt.SENSOR_DARK: "Dunkelwert messen (Beleuchtung aus)",
    Prompt.SENSOR_WHITE: "Weissen Untergrund an die Messposition legen",
    Prompt.SENSOR_PATCH: "Farbfeld der Referenzkarte an die Messposition legen",
}


@dataclass(frozen=True)
class FaultInfo:
    """A fault as it is shown and logged (F63)."""

    source: str  # a Component value, "dashboard" or "internal"
    kind: str  # a FaultKind value, "connection" or "internal"
    message: str  # German, for display and dashboard
    detail: str = ""  # English, technical, for the log


@dataclass(frozen=True)
class RoundInfo:
    """One round of the current run. Number 1 is the first mix."""

    number: int
    dosed_ml: Volumes  # added in this round, from run times and calibration
    cup_ml: Volumes  # whole cup content after the round
    measured: Lab | None  # None if the round was stopped before the measurement
    delta_e: float | None
    outcome: EndReason | None  # set on the round in which the run ended
    duration_s: float


@dataclass(frozen=True)
class CalibrationDates:
    """When each active calibration was stored. None: never calibrated."""

    pump: datetime | None = None
    camera: datetime | None = None
    sensor: datetime | None = None


@dataclass(frozen=True)
class DataCaptureInfo:
    series: str  # identifier of the current cup in the database
    cup_number: int
    points_in_cup: int
    points_total: int
    room_ml: float  # what still fits into the cup
    source: str = "plan"  # where additions without amounts come from: "plan" or "random"
    steps_left_in_cup: int | None = None  # planned additions left for this cup


@dataclass(frozen=True)
class ModelInfo:
    """The mixing model in use and the result of the last retraining (F20, F24)."""

    name: str
    fitted: bool  # False: guessed coefficients, no data points behind it yet
    training: bool  # a retraining is running
    trained_at: datetime | None = None  # last retraining since the start
    comparison: dict[str, Any] | None = None  # Comparison.to_dict() of that retraining


@dataclass(frozen=True)
class SelftestResult:
    patch: str
    target: Lab
    run_id: int | None
    end_reason: EndReason
    final_delta_e: float | None
    rounds: int
    delta_e_per_round: tuple[float | None, ...]


@dataclass(frozen=True)
class SelftestInfo:
    series: str
    patches: tuple[str, ...]  # the chosen targets, in order
    next_index: int  # index of the target that runs after the next cup change
    results: tuple[SelftestResult, ...]
    finished: bool


@dataclass(frozen=True)
class PatchState:
    """One patch of the reference list in the camera calibration from single patches."""

    index: int  # position in the reference list, from 0
    name: str
    lab: Lab  # nominal colour
    state: str  # "open" (not captured), "ok" or "saturated" (captured, but not usable)
    delta_e: float | None = None  # residual after finishing, None if open or saturated


@dataclass(frozen=True)
class CalibrationInfo:
    """Progress of the guided calibration that is open (F53)."""

    kind: str  # "pump", "camera" or "sensor"
    can_save: bool
    # Pump
    channel: int | None = None
    runs: tuple[tuple[float, float], ...] = ()  # (seconds, measured ml)
    pending_run_s: float | None = None  # a run whose amount is not entered yet
    suggested_run_s: float | None = None
    flow_ml_per_s: float | None = None
    afterflow_ml: float | None = None
    # Sensor
    next_step: str | None = None  # "dark", "white" or "patch"
    next_patch: int | None = None
    next_patch_name: str | None = None
    next_patch_lab: Lab | None = None
    patches_measured: tuple[int, ...] = ()
    patches_total: int = 0
    # Camera
    residual_delta_e: float | None = None
    # Camera from single patches (kind "camera_patches"). It also uses
    # next_patch, next_patch_name, next_patch_lab, patches_measured,
    # patches_total and residual_delta_e (the mean after finishing).
    flat: str | None = None  # "pending", "done" or "skipped"
    usable: int | None = None  # captured patches that count
    needed: int | None = None  # how many the fit needs at least
    can_finish: bool = False
    patches: tuple[PatchState, ...] = ()
    max_delta_e: float | None = None
    saved: bool = False  # finished: the result is stored and in use


@dataclass(frozen=True)
class Status:
    revision: int  # grows with every push, to drop late arrivals
    state: State
    mode: Mode
    busy: bool  # a flow is being executed
    stopping: bool  # a stop was requested and is being carried out
    allowed_commands: tuple[Command, ...]
    prompt: Prompt | None
    message: str | None  # German note about the last command, not an error state

    round: int | None  # current round of a mixing run
    max_rounds: int | None
    target: Lab | None
    target_source: str
    candidates: tuple[DominantColour, ...]  # after Erfassen, for Auswahl
    recipe: Recipe | None
    cup_ml: Volumes
    last_measurement: Lab | None
    # The same measurement as ten normalised sensor values (0 dark, 1 white).
    last_channels: tuple[float, ...] | None
    last_delta_e: float | None
    history: tuple[RoundInfo, ...]
    run_id: int | None

    end_reason: EndReason | None  # why the run ended (Fertig) or stopped (Abbruch)
    reason_text: str | None  # the same in German, with the fault named
    fault: FaultInfo | None
    estop_pressed: bool
    # Actuators (Component values) that cannot be relied on to be off, and what
    # the user has to do about it (German). Empty and None in normal operation.
    unsafe_actuators: tuple[str, ...]
    alarm_text: str | None
    # The book of the cup is not to be trusted (a pump could not be stopped):
    # the user must discard the cup.
    cup_uncertain: bool
    hardware_faults: tuple[FaultInfo, ...]  # found at start or at the last acknowledge
    calibrated: CalibrationDates

    data_capture: DataCaptureInfo | None = None
    selftest: SelftestInfo | None = None
    calibration: CalibrationInfo | None = None
    model: ModelInfo | None = None
    # Which camera calibration the dashboard offers first: "patches" or "card".
    camera_calibration_default: str = "patches"

    @property
    def cup_total_ml(self) -> float:
        return float(sum(self.cup_ml))

    def allows(self, command: Command | str) -> bool:
        return command in self.allowed_commands

    def to_dict(self) -> dict[str, Any]:
        data = plain(self)
        data["cup_total_ml"] = self.cup_total_ml
        data["prompt_text"] = None if self.prompt is None else PROMPT_TEXT[self.prompt]
        return data


def plain(value: Any) -> Any:
    """Turn status data into what ``json.dumps`` accepts."""
    if isinstance(value, Lab):
        return {"L": value.L, "a": value.a, "b": value.b, "hex": value.to_hex()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset | np.ndarray):
        return [plain(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value
