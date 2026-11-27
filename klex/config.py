"""All tunable values of kleX in one typed settings object.

Every value the Pflichtenheft marks "vorläufig" lives here and nowhere else.
Values can be changed without a code change through a TOML file whose tables
mirror the groups below, for example::

    [mixing]
    delta_e_limit = 4.0

    [stirring]
    stir_time_s = 15

The file is taken from the ``KLEX_CONFIG`` environment variable, or from
``<data dir>/klex.toml`` if that exists. Unknown keys are an error so that a
typo cannot silently leave a default in place.
"""

from __future__ import annotations

import dataclasses
import os
import tomllib
import types
import typing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

N_CHANNELS = 5

ENV_CONFIG = "KLEX_CONFIG"
ENV_DATA_DIR = "KLEX_DATA_DIR"
ENV_HW = "KLEX_HW"


class ConfigError(ValueError):
    """The settings file is malformed or contains an unknown key."""


@dataclass(frozen=True)
class ChannelSettings:
    """The five liquids in pump order. The index (0 to 4) is the channel id."""

    names: tuple[str, ...] = ("cyan", "magenta", "yellow", "black", "water")
    # Shown in the dashboard. The fifth channel is water for the test setup;
    # water or white is decided at milestone M3.
    labels: tuple[str, ...] = ("Cyan", "Magenta", "Gelb", "Schwarz", "Wasser")


@dataclass(frozen=True)
class MixingSettings:
    delta_e_limit: float = 5.0  # F42, F46 (vorläufig)
    unreachable_delta_e: float = 10.0  # F22 (vorläufig)
    lightness_offset: float = 5.0  # F23 (vorläufig)
    first_mix_ml: float = 50.0  # F32 (vorläufig)
    max_volume_ml: float = 100.0  # F32
    max_rounds: int = 6  # F44 (vorläufig)
    max_total_time_s: float = 600.0  # F44 (vorläufig)
    first_mix_max_time_s: float = 180.0  # Q01 (vorläufig)
    # Not from the Pflichtenheft: amounts below this are not dosed, because a
    # peristaltic pump cannot deliver them reproducibly.
    min_dose_ml: float = 0.2
    # Not from the Pflichtenheft: a correction must promise at least this gain
    # in Delta E, otherwise "no addition improves the mix" (F44).
    min_improvement_delta_e: float = 0.2


@dataclass(frozen=True)
class DosingSettings:
    # Used until a pump calibration exists (F31). DFR0523 at 5 V.
    nominal_flow_ml_per_s: float = 1.0
    nominal_afterflow_ml: float = 0.0
    tolerance: float = 0.05  # F34: within 5 % of the requested amount (vorläufig)
    calibration_run_s: float = 20.0  # F53: fixed run time of the guided calibration
    test_dose_ml: float = 20.0  # T03
    max_run_s: float = 150.0  # a single pump run longer than this is refused
    # F53: every second run of the guided pump calibration is this short, so
    # that two different run times separate flow rate and afterflow.
    calibration_short_run_s: float = 5.0
    pause_between_pumps_s: float = 0.3


@dataclass(frozen=True)
class StirringSettings:
    stir_time_s: float = 10.0  # F33 (vorläufig)
    settle_time_s: float = 3.0  # F33 (vorläufig)
    extra_stir_time_s: float = 10.0  # T09
    extra_stir_delta_e: float = 1.0  # T09 (vorläufig)


@dataclass(frozen=True)
class SensorSettings:
    readings_per_measurement: int = 10  # F40 (vorläufig)
    repeat_delta_e: float = 2.0  # T05 (vorläufig)
    timeout_s: float = 2.0  # F63: no answer within this time is a fault
    # AS7341 register settings, fixed so that calibration stays valid (Q02).
    gain: int = 8
    atime: int = 29
    astep: int = 599
    led_current_ma: int = 12


@dataclass(frozen=True)
class CameraSettings:
    # F10: everything fixed, no automatic control.
    resolution: tuple[int, int] = (1536, 864)  # width, height
    exposure_us: int = 20000
    analogue_gain: float = 1.0
    colour_gains: tuple[float, float] = (1.8, 1.6)  # red, blue
    lens_position: float = 8.0
    timeout_s: float = 3.0  # F63
    repeat_delta_e: float = 3.0  # F14, T04 (vorläufig)


@dataclass(frozen=True)
class VisionSettings:
    min_colours: int = 3  # F12
    max_colours: int = 5  # F12
    # Not from the Pflichtenheft: clusters smaller than this share are noise.
    min_share: float = 0.03


@dataclass(frozen=True)
class ModelSettings:
    train_fraction: float = 0.8  # F20, T06: share of data points used for training
    repeat_mix_delta_e: float = 3.0  # T17 (vorläufig)


@dataclass(frozen=True)
class SelftestSettings:
    targets_per_run: int = 3  # F52


@dataclass(frozen=True)
class ControlSettings:
    """Values of the control layer (session S4). None is from the Pflichtenheft."""

    # F63: without a sign of life from the dashboard for this long, a running
    # flow is stopped safely. 0 switches the monitoring off (tests, demo).
    heartbeat_timeout_s: float = 5.0
    # Real seconds between two looks of the watchdog thread at the heartbeat.
    watchdog_interval_s: float = 0.2
    # Longest uninterrupted wait inside a flow. After each slice the flow
    # looks for a stop request and a lost connection.
    poll_interval_s: float = 0.5
    # F51: size of the first random mix in an empty cup and of every further
    # random addition. A cup change is asked for once the next one no longer fits.
    # Time one measurement (F40) is assumed to take when a correction round
    # is checked against the time limit of F44 before it starts.
    measure_time_estimate_s: float = 1.0
    data_capture_first_ml: float = 30.0
    data_capture_addition_ml: float = 12.0


@dataclass(frozen=True)
class WiringSettings:
    """Bus addresses and pins of the real device (chapter 4.3). Owned by S6."""

    i2c_bus: int = 1
    pca9685_address: int = 0x40
    pump_pwm_channels: tuple[int, ...] = (0, 1, 2, 3, 4)
    as7341_address: int = 0x39
    stirrer_gpio: int = 17
    estop_gpio: int = 27
    display_spi_bus: int = 0
    display_spi_device: int = 0
    display_dc_gpio: int = 25
    display_reset_gpio: int = 24
    display_backlight_gpio: int = 18


@dataclass(frozen=True)
class PathSettings:
    data_dir: Path = Path("data")

    @property
    def database(self) -> Path:
        return self.data_dir / "klex.sqlite3"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def reference_card(self) -> Path:
        """Manufacturer values of the reference colour card (F11), as JSON."""
        return self.data_dir / "referenzkarte.json"

    @property
    def config_file(self) -> Path:
        return self.data_dir / "klex.toml"


@dataclass(frozen=True)
class Settings:
    channels: ChannelSettings = field(default_factory=ChannelSettings)
    mixing: MixingSettings = field(default_factory=MixingSettings)
    dosing: DosingSettings = field(default_factory=DosingSettings)
    stirring: StirringSettings = field(default_factory=StirringSettings)
    sensor: SensorSettings = field(default_factory=SensorSettings)
    camera: CameraSettings = field(default_factory=CameraSettings)
    vision: VisionSettings = field(default_factory=VisionSettings)
    model: ModelSettings = field(default_factory=ModelSettings)
    selftest: SelftestSettings = field(default_factory=SelftestSettings)
    control: ControlSettings = field(default_factory=ControlSettings)
    wiring: WiringSettings = field(default_factory=WiringSettings)
    paths: PathSettings = field(default_factory=PathSettings)

    def __post_init__(self) -> None:
        for name in ("names", "labels"):
            if len(getattr(self.channels, name)) != N_CHANNELS:
                raise ConfigError(f"channels.{name} must list exactly {N_CHANNELS} entries")
        if len(self.wiring.pump_pwm_channels) != N_CHANNELS:
            raise ConfigError(f"wiring.pump_pwm_channels must list exactly {N_CHANNELS} entries")
        if self.mixing.first_mix_ml > self.mixing.max_volume_ml:
            raise ConfigError("mixing.first_mix_ml must not exceed mixing.max_volume_ml")

    def with_overrides(self, overrides: dict[str, dict[str, Any]]) -> Settings:
        """Return a copy with values replaced, ``{"mixing": {"max_rounds": 3}}``."""
        return _apply(self, overrides, "")


def _coerce(value: Any, annotation: Any, where: str) -> Any:
    origin = typing.get_origin(annotation)
    if annotation is Path:
        return Path(value).expanduser()
    if annotation is float and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    if origin is tuple:
        if not isinstance(value, list | tuple):
            raise ConfigError(f"{where}: expected a list")
        args = typing.get_args(annotation)
        item = args[0] if args else Any
        if len(args) > 1 and args[1] is not Ellipsis and len(args) != len(value):
            raise ConfigError(f"{where}: expected {len(args)} entries")
        return tuple(_coerce(v, item, where) for v in value)
    if isinstance(annotation, type) and not isinstance(annotation, types.GenericAlias):
        if isinstance(value, bool) and annotation is not bool:
            raise ConfigError(f"{where}: expected {annotation.__name__}")
        if not isinstance(value, annotation):
            raise ConfigError(f"{where}: expected {annotation.__name__}")
    return value


def _apply(obj: Any, overrides: dict[str, Any], prefix: str) -> Any:
    hints = typing.get_type_hints(type(obj))
    known = {f.name for f in dataclasses.fields(obj)}
    changes: dict[str, Any] = {}
    for key, value in overrides.items():
        where = f"{prefix}{key}"
        if key not in known:
            raise ConfigError(f"unknown setting: {where}")
        current = getattr(obj, key)
        if dataclasses.is_dataclass(current):
            if not isinstance(value, dict):
                raise ConfigError(f"{where}: expected a table")
            changes[key] = _apply(current, value, f"{where}.")
        else:
            changes[key] = _coerce(value, hints[key], where)
    return dataclasses.replace(obj, **changes)


def load_settings(path: Path | str | None = None) -> Settings:
    """Build the settings: defaults, then the TOML file, then ``KLEX_DATA_DIR``.

    ``path`` wins over ``KLEX_CONFIG``, which wins over ``<data dir>/klex.toml``.
    A file named explicitly must exist; the default location is optional.
    """
    settings = Settings()
    data_dir = os.environ.get(ENV_DATA_DIR)
    if data_dir:
        settings = settings.with_overrides({"paths": {"data_dir": data_dir}})

    explicit = path or os.environ.get(ENV_CONFIG)
    file = Path(explicit).expanduser() if explicit else settings.paths.config_file
    if explicit and not file.is_file():
        raise ConfigError(f"settings file not found: {file}")
    if file.is_file():
        try:
            overrides = tomllib.loads(file.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{file}: {exc}") from exc
        settings = settings.with_overrides(overrides)
        # The environment still decides where the data lives, so one settings
        # file can be shared between the Pi and a development machine.
        if data_dir:
            settings = settings.with_overrides({"paths": {"data_dir": data_dir}})
    return settings
