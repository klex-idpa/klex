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
    # Not from the Pflichtenheft: settings of the numerical search (F21, F43).
    # The problem is not convex, so the optimizer starts from several mixes:
    # the best of ``optimizer_candidates`` random ones.
    optimizer_starts: int = 6
    optimizer_candidates: int = 2000
    # Not from the Pflichtenheft: what filling the whole cup may cost in
    # Delta E. Makes the optimizer prefer the smaller of two equally good
    # additions, so that volume stays free for later rounds (F32).
    volume_penalty_delta_e: float = 2.0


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
    # Not from the Pflichtenheft: pull of the calibration matrix towards the
    # ideal sensor (F41). Larger values give a calmer matrix, smaller ones a
    # closer fit to the reference patches.
    calibration_ridge: float = 1e-3


@dataclass(frozen=True)
class CameraSettings:
    # F10: everything fixed, no automatic control. ``klex.vision.capture``
    # turns these values into the exact controls the camera driver applies.
    resolution: tuple[int, int] = (1536, 864)  # width, height
    exposure_us: int = 20000
    # Fixed frame time. Without it the driver may shorten or stretch frames,
    # and the exposure with them.
    frame_duration_us: int = 33333
    analogue_gain: float = 1.0
    colour_gains: tuple[float, float] = (1.8, 1.6)  # red, blue
    lens_position: float = 8.0  # dioptres, 8.0 is a focus distance of 12.5 cm
    # Image tuning pinned to neutral values so that a library update cannot
    # change the colours behind a stored calibration (Q02).
    brightness: float = 0.0
    contrast: float = 1.0
    saturation: float = 1.0
    sharpness: float = 1.0
    noise_reduction: int = 0  # 0 is off
    # Frames thrown away after the camera starts, until the controls apply.
    settle_frames: int = 8
    # Largest relative difference between a configured value and what the
    # camera reports back before the capture counts as not fixed.
    control_tolerance: float = 0.05
    timeout_s: float = 3.0  # F63
    repeat_delta_e: float = 3.0  # F14, T04 (vorläufig)
    repeat_patches: int = 6  # T04: reference patches per run
    repeat_captures: int = 5  # T04: captures per patch

    def __post_init__(self) -> None:
        if self.exposure_us > self.frame_duration_us:
            raise ConfigError("camera.exposure_us must not exceed camera.frame_duration_us")


@dataclass(frozen=True)
class VisionSettings:
    # F12 asks for three to five colours. Five is the upper limit; there is no
    # lower one, because an object with one colour has one colour.
    max_colours: int = 5
    # Not from the Pflichtenheft: clusters smaller than this share are noise.
    min_share: float = 0.03

    # Everything below is not from the Pflichtenheft either. These are the
    # working values of the image processing, tuned in the simulator and to be
    # checked again on the device.

    # F11: where the reference card lies in the frame, as shares of the frame
    # (left, top, right, bottom). The card has a fixed place in the photo box.
    card_region: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    # F11 with single patches (a strip of a colour fan): the part of the frame
    # a patch must cover, in the same form. It is the place where objects go.
    patch_region: tuple[float, float, float, float] = (0.4, 0.4, 0.6, 0.6)
    # Columns and rows of the blocks a frame of the empty floor is cut into to
    # measure the loss of light towards the edges.
    flat_grid: tuple[int, int] = (12, 8)
    # Largest relative difference between a block of that frame and an even
    # falloff. Above it the box was not empty or the light is uneven.
    flat_max_deviation: float = 0.05
    # Share of a patch cut away on each side, to stay clear of its border.
    patch_inset: float = 0.25
    # Share of the darkest and of the brightest pixels of a patch left out of
    # its mean, so that dust and glare do not shift it.
    patch_trim: float = 0.1
    patch_min_pixels: int = 16
    # A patch whose pixels scatter more than this (8-bit steps) is not one
    # flat colour: the card is not where ``card_region`` says.
    patch_max_std: float = 10.0
    # Patches with a channel at or above this level are clipped and carry no
    # usable colour, so they are left out of the fit.
    saturation_level: float = 250.0
    # Form of the correction: "linear", "affine", "root" or "poly2". Chosen by
    # the residual on held-out patches, see docs/schnittstellen.md chapter 8.
    correction: str = "linear"
    # Fit the loss of light towards the frame edges together with the matrix.
    correct_falloff: bool = True
    # Starting value of the transfer curve exponent; the fit refines it.
    initial_gamma: float = 2.2
    # A calibration with a larger mean residual is refused: wrong card, wrong
    # place or wrong lighting.
    max_calibration_delta_e: float = 5.0
    # Number of groups for the residual on held-out patches.
    holdout_folds: int = 6

    # F12: frames are reduced to about this many pixels before the analysis.
    analysis_max_pixels: int = 60000
    # Side of the median filter that calms the pixel noise: 1 (off), 3 or 5.
    smoothing_px: int = 5
    # Width of the frame border that shows only the floor of the photo box, as
    # a share of the shorter frame side. Its colour is the background.
    border_share: float = 0.04
    # Pixels closer than this to the background colour are background.
    background_delta_e: float = 8.0
    # Below this share of the frame there is no object in the box.
    min_object_share: float = 0.005
    # k-means starts with this many clusters more than ``max_colours``, so that
    # edge pixels and noise get clusters of their own instead of pulling at
    # the real colours.
    extra_clusters: int = 3
    # Clusters closer than this are one colour and are merged.
    merge_delta_e: float = 5.0
    # Colours whose shares differ by less than this are ordered by lightness,
    # so that noise cannot swap them between two captures.
    share_tie: float = 0.02

    def __post_init__(self) -> None:
        for name in ("card_region", "patch_region"):
            left, top, right, bottom = getattr(self, name)
            if not (0.0 <= left < right <= 1.0 and 0.0 <= top < bottom <= 1.0):
                raise ConfigError(f"vision.{name} must be (left, top, right, bottom) within 0 to 1")
        if min(self.flat_grid) < 3:
            raise ConfigError("vision.flat_grid needs at least 3 columns and 3 rows")


@dataclass(frozen=True)
class ModelSettings:
    train_fraction: float = 0.8  # F20, T06: share of data points used for training
    repeat_mix_delta_e: float = 3.0  # T17 (vorläufig)
    # Not from the Pflichtenheft: everything below is our own choice.
    split_seed: int = 0  # which data points end up in the test part (T06)
    min_data_points: int = 10  # fewer points than this are not fitted
    mlp_hidden_units: int = 12  # F24: size of the one hidden layer
    mlp_alpha: float = 0.01  # F24: weight decay of the neural net


@dataclass(frozen=True)
class SelftestSettings:
    targets_per_run: int = 3  # F52


@dataclass(frozen=True)
class ControlSettings:
    """Values of the control layer. None is from the Pflichtenheft."""

    # F63: without a sign of life from the dashboard for this long, a running
    # flow is stopped safely. 0 switches the monitoring off (tests, demo).
    heartbeat_timeout_s: float = 5.0
    # Real seconds between two looks of the watchdog thread at the heartbeat.
    watchdog_interval_s: float = 0.2
    # Longest uninterrupted wait inside a flow. After each slice the flow
    # looks for a stop request and a lost connection.
    poll_interval_s: float = 0.5
    # Time one measurement (F40) is assumed to take when a correction round
    # is checked against the time limit of F44 before it starts.
    measure_time_estimate_s: float = 1.0
    # F51: size of the first random mix in an empty cup and of every further
    # random addition. A cup change is asked for once the next one no longer fits.
    data_capture_first_ml: float = 30.0
    data_capture_addition_ml: float = 12.0
    # F11, F53: which of the two guided camera calibrations the dashboard
    # offers first. "patches": single patches of a colour fan, one frame each.
    # "card": one frame of a grid card. Both stay available as commands.
    camera_calibration_default: str = "patches"

    def __post_init__(self) -> None:
        if self.camera_calibration_default not in ("patches", "card"):
            raise ConfigError("control.camera_calibration_default must be 'patches' or 'card'")


@dataclass(frozen=True)
class ProtocolSettings:
    """Counts and inputs of the test protocol runner (``klex.protokoll``, chapter 8).

    The counts are the ones the test plan names. The limits a test is judged
    by are not here: they stay with the function they belong to (for example
    ``dosing.tolerance`` for T03).
    """

    pump_check_run_s: float = 3.0  # T02: run time of each single pump
    pump_stop_run_s: float = 20.0  # T02: run that is stopped by command
    pump_stop_after_s: float = 2.0  # T02: when the stop command is given
    dose_repeats: int = 5  # T03: doses per channel
    sensor_repeats: int = 10  # T05: measurements of the same mix
    reference_colours: int = 5  # T07: reference colours to mix
    # T08: a colour no mix of the five liquids comes close to (L, a, b).
    unreachable_target: tuple[float, float, float] = (60.0, 100.0, -100.0)
    # T08: a Delta E limit no mix meets, so that the loop has to end at one
    # of the limits of F44.
    limit_test_delta_e: float = 0.02
    status_delay_s: float = 1.0  # T13, Q06: a change of state shows within this time
    full_runs: int = 3  # T14: complete runs
    capture_additions: int = 5  # T15: cumulative additions in one cup
    repeat_count: int = 3  # T17: repeats per recipe
    # T17, T09: recipes in ml per channel. The first one is also the mix of
    # T05. Our own choice until the team has picked recipes on the device.
    repeat_recipes: tuple[tuple[float, ...], ...] = (
        (5.0, 0.0, 5.0, 0.0, 40.0),
        (0.0, 6.0, 2.0, 0.0, 42.0),
        (3.0, 3.0, 3.0, 1.0, 40.0),
    )

    def __post_init__(self) -> None:
        if not self.repeat_recipes:
            raise ConfigError("protokoll.repeat_recipes must list at least one recipe")
        for recipe in self.repeat_recipes:
            if len(recipe) != N_CHANNELS or min(recipe) < 0 or sum(recipe) <= 0:
                raise ConfigError(
                    f"protokoll.repeat_recipes: every recipe needs {N_CHANNELS} amounts, "
                    "none negative, not all zero"
                )


@dataclass(frozen=True)
class ApiSettings:
    """Values of the web server and dashboard. None is from the Pflichtenheft."""

    # F02: the Pi serves the dashboard on its own access point, so the server
    # listens on every interface.
    host: str = "0.0.0.0"
    port: int = 8000
    # Seconds between two signs of life the open dashboard sends (F63). Must
    # stay well below ``control.heartbeat_timeout_s``.
    heartbeat_interval_s: float = 1.0
    # Simulator only: factor on real time when ``KLEX_SIM_SPEED`` is not set.
    # A first mix of about a minute then takes about eight seconds, which a
    # person can still follow in the browser.
    sim_default_speed: float = 8.0
    # F45: field separator of the CSV exports. A semicolon opens correctly in
    # a spreadsheet with Swiss regional settings.
    csv_delimiter: str = ";"
    # Longest lists the reading endpoints hand out in one answer.
    max_page_size: int = 500


@dataclass(frozen=True)
class WiringSettings:
    """Bus addresses, pins and signal values of the real device (chapter 4.3).

    GPIO numbers are BCM numbers. Everything here is an
    assumption until the wiring plan is final; ``docs/installation.md`` lists
    what has to be confirmed at the device.
    """

    i2c_bus: int = 1

    # PCA9685 (NXP data sheet rev. 4) driving the DFR0523 pumps.
    pca9685_address: int = 0x40
    pca9685_oscillator_hz: int = 25_000_000
    pump_pwm_channels: tuple[int, ...] = (0, 1, 2, 3, 4)
    # DFRobot drives the pump with the Arduino servo library: 50 frames per second.
    pump_frame_hz: float = 50.0
    # 500 us is full speed forward, 2500 us full speed in reverse. A pump whose
    # tube is laid in the other way round gets 2500 here.
    pump_run_pulse_us: tuple[int, ...] = (500, 500, 500, 500, 500)
    # DFR0523 stops between 1400 and 1600 us. The trim shifts the stop pulse of
    # one channel if its pump creeps, the PCA9685 oscillator is not exact.
    pump_stop_pulse_us: int = 1500
    pump_stop_trim_us: tuple[int, ...] = (0, 0, 0, 0, 0)
    # After a run the stop pulse is held this long, then the output goes fully
    # off. 0 skips the stop pulse.
    pump_stop_hold_s: float = 0.2

    # AS7341 (ams data sheet DS000504 v3-00).
    as7341_address: int = 0x39

    # Stirrer: a switched output for a relay module or MOSFET (F33). "gpio"
    # uses stirrer_gpio, "pca9685" uses stirrer_pca_channel at full duty.
    # Expected part: a 5 V mini stirrer (about 1 A) on the pump supply behind
    # the emergency stop, switched by a relay module that is on with HIGH.
    # That is the default below. The driver claims the pin at initialise() and
    # drives it low in the same step. Before that, during boot, the pin is an
    # input: the relay module needs its own pull-down on the signal input (or
    # must read an open input as off) so that the stirrer stays off (F06).
    stirrer_output: str = "gpio"
    stirrer_gpio: int = 17
    stirrer_pca_channel: int = 15
    stirrer_active_high: bool = True

    # Emergency stop signal contact (F60): normally closed to GND with the
    # internal pull-up, so a pressed button and a broken wire both read high.
    estop_gpio: int = 27
    estop_pressed_is_high: bool = True
    estop_pull_up: bool = True
    estop_poll_s: float = 0.01
    estop_debounce_samples: int = 3

    # Status display (F04). The exact part is not known; ST7789, 240 x 240.
    display_controller: str = "st7789"
    display_width: int = 240
    display_height: int = 240
    display_rotation: int = 0  # 0, 90, 180 or 270, turned in software
    display_x_offset: int = 0
    display_y_offset: int = 0
    display_invert: bool = True  # IPS panels need the inversion command
    display_spi_bus: int = 0
    display_spi_device: int = 0
    display_spi_mode: int = 0  # boards without a CS pin need mode 3
    display_spi_hz: int = 16_000_000
    display_dc_gpio: int = 25
    display_reset_gpio: int = 24
    display_backlight_gpio: int = 18
    display_backlight_active_high: bool = True

    # Camera Module 3 (IMX708). The tuning file is loaded and its adaptive
    # parts are switched off (F10).
    camera_index: int = 0
    camera_tuning_file: str = "imx708.json"

    def __post_init__(self) -> None:
        if self.stirrer_output not in ("gpio", "pca9685"):
            raise ConfigError("wiring.stirrer_output must be 'gpio' or 'pca9685'")
        if self.display_controller != "st7789":
            raise ConfigError("wiring.display_controller: only 'st7789' is supported")
        if self.display_rotation not in (0, 90, 180, 270):
            raise ConfigError("wiring.display_rotation must be 0, 90, 180 or 270")
        for name in ("pump_run_pulse_us", "pump_stop_trim_us"):
            if len(getattr(self, name)) != N_CHANNELS:
                raise ConfigError(f"wiring.{name} must list exactly {N_CHANNELS} entries")
        if self.stirrer_output == "pca9685" and self.stirrer_pca_channel in self.pump_pwm_channels:
            raise ConfigError("wiring.stirrer_pca_channel is already used by a pump")
        if len(set(self.pump_pwm_channels)) != len(self.pump_pwm_channels):
            raise ConfigError("wiring.pump_pwm_channels must not repeat a channel")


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
    protokoll: ProtocolSettings = field(default_factory=ProtocolSettings)
    api: ApiSettings = field(default_factory=ApiSettings)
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
