"""The commands of the controller as they arrive over HTTP.

Every command has a strict description of its arguments. The route checks the
arguments, then calls the controller method of the same name. Whether the
command is allowed right now is decided by the controller alone (section 12
of ``docs/schnittstellen.md``); the API adds no device logic.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    model_validator,
)

from klex.color.lab import Lab
from klex.config import N_CHANNELS
from klex.control import Controller

Number = StrictInt | StrictFloat


class InvalidArguments(ValueError):
    """The arguments of a command are wrong. The message is German."""


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(_Args):
    pass


class SelectColour(_Args):
    index: StrictInt


class SetTarget(_Args):
    """Exactly one of the three ways to enter a colour (F13)."""

    hex: str | None = None
    rgb: Annotated[list[StrictInt], Field(min_length=3, max_length=3)] | None = None
    lab: Annotated[list[Number], Field(min_length=3, max_length=3)] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> SetTarget:
        if sum(v is not None for v in (self.hex, self.rgb, self.lab)) != 1:
            raise ValueError("genau eine Angabe aus hex, rgb oder lab")
        return self

    def target(self) -> tuple[Lab, str]:
        try:
            if self.hex is not None:
                return Lab.from_hex(self.hex.strip()), "hex"
            if self.rgb is not None:
                return Lab.from_srgb8(tuple(self.rgb)), "rgb"
        except ValueError:
            raise InvalidArguments("Die Farbe ist ungültig.") from None
        assert self.lab is not None
        L, a, b = (float(v) for v in self.lab)
        if not (0.0 <= L <= 100.0 and -128.0 <= a <= 127.0 and -128.0 <= b <= 127.0):
            raise InvalidArguments(
                "CIELAB ausserhalb des Bereichs: L von 0 bis 100, a und b von -128 bis 127."
            )
        return Lab(L, a, b), "lab"


class StartDataCapture(_Args):
    series: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    seed: StrictInt | None = None
    # False: additions follow the collection plan of the model training.
    random: StrictBool = False


class AddDataPoint(_Args):
    additions_ml: (
        Annotated[list[Number], Field(min_length=N_CHANNELS, max_length=N_CHANNELS)] | None
    ) = None


class MeasureCup(_Args):
    extra_stir_s: Number = 0.0


class StartSelftest(_Args):
    targets: StrictInt | None = None


class StartPumpCalibration(_Args):
    channel: StrictInt


class RunPumpCalibration(_Args):
    seconds: Number | None = None


class EnterPumpAmount(_Args):
    measured_ml: Number


class MeasureSensorStep(_Args):
    patch: StrictInt | None = None


class CapturePatch(_Args):
    patch: StrictInt | None = None


class RemovePatch(_Args):
    patch: StrictInt


@dataclass(frozen=True)
class CommandSpec:
    args: type[_Args]
    call: Callable[[Controller, Any], None]


def _plain(name: str) -> CommandSpec:
    return CommandSpec(NoArgs, lambda controller, _: getattr(controller, name)())


def _set_target(controller: Controller, args: SetTarget) -> None:
    lab, source = args.target()
    controller.set_target(lab, source)


COMMANDS: dict[str, CommandSpec] = {
    "capture": _plain("capture"),
    "select_colour": CommandSpec(SelectColour, lambda c, a: c.select_colour(a.index)),
    "set_target": CommandSpec(SetTarget, _set_target),
    "start_mix": _plain("start_mix"),
    "abort": _plain("abort"),
    "acknowledge": _plain("acknowledge"),
    "reset": _plain("reset"),
    "start_data_capture": CommandSpec(
        StartDataCapture, lambda c, a: c.start_data_capture(a.series, a.seed, a.random)
    ),
    "add_data_point": CommandSpec(AddDataPoint, lambda c, a: c.add_data_point(a.additions_ml)),
    "measure_cup": CommandSpec(MeasureCup, lambda c, a: c.measure_cup(a.extra_stir_s)),
    "confirm_cup_change": _plain("confirm_cup_change"),
    "start_selftest": CommandSpec(StartSelftest, lambda c, a: c.start_selftest(a.targets)),
    "start_pump_calibration": CommandSpec(
        StartPumpCalibration, lambda c, a: c.start_pump_calibration(a.channel)
    ),
    "run_pump_calibration": CommandSpec(
        RunPumpCalibration, lambda c, a: c.run_pump_calibration(a.seconds)
    ),
    "enter_pump_amount": CommandSpec(
        EnterPumpAmount, lambda c, a: c.enter_pump_amount(a.measured_ml)
    ),
    "start_camera_calibration": _plain("start_camera_calibration"),
    "capture_camera_calibration": _plain("capture_camera_calibration"),
    "start_patch_calibration": _plain("start_patch_calibration"),
    "capture_flat_frame": _plain("capture_flat_frame"),
    "skip_flat_frame": _plain("skip_flat_frame"),
    "capture_patch": CommandSpec(CapturePatch, lambda c, a: c.capture_patch(a.patch)),
    "remove_patch": CommandSpec(RemovePatch, lambda c, a: c.remove_patch(a.patch)),
    "finish_patch_calibration": _plain("finish_patch_calibration"),
    "start_sensor_calibration": _plain("start_sensor_calibration"),
    "measure_sensor_step": CommandSpec(
        MeasureSensorStep, lambda c, a: c.measure_sensor_step(a.patch)
    ),
    "save_calibration": _plain("save_calibration"),
    "end_session": _plain("end_session"),
    "retrain_model": _plain("retrain_model"),
}
