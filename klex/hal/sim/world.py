"""The virtual device that all simulated components share.

The world holds the physical truth: what is in the cup, whether the pumps
have power, what lies under the sensor and in front of the camera. The
simulated drivers in ``devices.py`` only read and write this state, the same
way the real drivers only talk to real parts.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from klex.color.lab import Lab
from klex.config import N_CHANNELS, Settings
from klex.hal.interfaces import Component, FaultKind, SensorReading
from klex.hal.sim import optics
from klex.hal.sim.clock import SimClock
from klex.hal.sim.scene import ObjectScene, Scene, render


@dataclass(frozen=True)
class SimConfig:
    """Properties of the virtual device. None of them is known to the software

    under test: it has to find them by calibration, as on the real device.
    """

    seed: int = 1
    speed: float = 0.0  # 0: instant virtual time, otherwise factor on real time

    # How the cup content turns into colour, see optics.liquid_transmittance.
    # "shares": colour depends on the composition only (what the Pflichtenheft
    # assumes). "path": colour depends on the amount of dye under the sensor,
    # so water does not lighten. Which one the real cup follows is not known
    # before the first mixing trials, so the software can be tried on both.
    optics: str = optics.OPTICS_SHARES

    def __post_init__(self) -> None:
        if self.optics not in optics.OPTICS_MODES:
            raise ValueError(f"optics must be one of {optics.OPTICS_MODES}, not {self.optics!r}")

    # Pumps: the true flow differs from nominal per channel, every stop lets
    # a little more run out, and no two runs are exactly alike.
    flow_error: tuple[float, ...] = (0.04, -0.03, 0.06, -0.05, 0.02)
    afterflow_ml: tuple[float, ...] = (0.06, 0.05, 0.07, 0.05, 0.04)
    flow_noise: float = 0.008  # relative standard deviation per run

    # Mixing: liquid that was dosed but not stirred is seen wrongly by the
    # sensor, each liquid in its own way (some sink, some stay on top).
    unmixed_visibility: tuple[float, ...] = (1.6, 0.5, 1.3, 0.3, 1.0)
    mix_time_constant_s: float = 1.5
    settle_time_constant_s: float = 0.6

    # Sensor
    sensor_read_time_s: float = 0.05
    sensor_white_counts: tuple[float, ...] = (
        9000.0, 14000.0, 17000.0, 20000.0, 23000.0, 24000.0, 25000.0, 21000.0,
        52000.0, 6000.0,
    )  # fmt: skip
    sensor_dark_counts: float = 18.0
    sensor_noise: float = 0.003  # relative standard deviation of one reading
    sensor_noise_counts: float = 2.0
    turbulence_noise: float = 0.05  # extra relative noise while the liquid moves

    # Camera
    camera_resolution: tuple[int, int] = (192, 128)  # width, height
    camera_noise: float = 1.2  # standard deviation in 8-bit steps
    camera_capture_time_s: float = 0.1


@dataclass
class _Cup:
    mixed: np.ndarray = field(default_factory=lambda: np.zeros(N_CHANNELS))
    unmixed: np.ndarray = field(default_factory=lambda: np.zeros(N_CHANNELS))


class SimWorld:
    def __init__(self, settings: Settings | None = None, config: SimConfig | None = None) -> None:
        self.settings = settings or Settings()
        self.config = config or SimConfig()
        self.lock = threading.RLock()
        self.clock = SimClock(speed=self.config.speed, lock=self.lock)
        self.clock.on_step(self._step)
        self.rng = np.random.default_rng(self.config.seed)

        # In "path" mode the absorbance table applies to a cup holding the
        # first mix volume, so both modes show the same first mix.
        self._optics_reference_ml = self.settings.mixing.first_mix_ml
        nominal = self.settings.dosing.nominal_flow_ml_per_s
        self.true_flow_ml_per_s = nominal * (1.0 + np.array(self.config.flow_error))

        self._cup = _Cup()
        self._pump_signal: int | None = None  # channel the driver commands
        self._pump_flowing = False  # liquid is really moving
        self._pump_remaining_s = 0.0  # what is left of the commanded run
        self._pump_signal_s = 0.0  # how long the current signal has been on
        self._run_factor = 1.0
        self._stirrer_signal = False
        self._turbulence = 0.0
        self._estop_pressed = False
        self._estop_listeners: list[Callable[[bool], None]] = []
        self._faults: dict[Component, FaultKind] = {}
        self._jammed: set[Component] = set()
        self._sensor_target: Lab | None = None
        self.led_on = False
        self.scene: Scene = ObjectScene()

    # Test and demo controls -----------------------------------------------

    def press_estop(self) -> None:
        """Press the emergency stop: power to pumps and stirrer is cut (F60)."""
        self._set_estop(True)

    def release_estop(self) -> None:
        self._set_estop(False)

    def inject_fault(self, component: Component, kind: FaultKind = FaultKind.MISSING) -> None:
        """Make a component fail from now on (F63).

        ``FaultKind.STUCK`` cannot be injected: it is the consequence of a
        failed switch-off. Use ``jam_output`` to make that happen.
        """
        if kind is FaultKind.STUCK:
            raise ValueError("STUCK follows from a failed switch-off, use jam_output()")
        with self.lock:
            self._faults[component] = kind

    def clear_fault(self, component: Component) -> None:
        with self.lock:
            self._faults.pop(component, None)

    def fault_of(self, component: Component) -> FaultKind | None:
        with self.lock:
            return self._faults.get(component)

    def jam_output(self, component: Component) -> None:
        """The driver loses control of an actuator: its output stays as it is.

        The worst case of the real drivers (a dead bus or a stuck switch). A
        pump that runs keeps running beyond its commanded time and a stirrer
        that turns keeps turning, whatever the software commands. Only the
        emergency stop, which cuts the power, stops them. ``component`` is
        ``Component.PUMPS`` or ``Component.STIRRER``.
        """
        if component not in (Component.PUMPS, Component.STIRRER):
            raise ValueError("only the pumps and the stirrer have an output that can jam")
        with self.lock:
            self._jammed.add(component)
            if component is Component.PUMPS and self._pump_signal is not None:
                # The run timer lives in the driver, which no longer gets through.
                self._pump_remaining_s = float("inf")

    def free_output(self, component: Component) -> None:
        """Undo ``jam_output``. The output keeps its state until commanded."""
        with self.lock:
            self._jammed.discard(component)

    def output_jammed(self, component: Component) -> bool:
        with self.lock:
            return component in self._jammed

    def empty_cup(self) -> None:
        """Put a fresh, empty cup under the dosing head."""
        with self.lock:
            self._cup = _Cup()
            self._turbulence = 0.0

    def fill_cup(self, volumes_ml, stirred: bool = True) -> None:
        """Pour liquid into the cup by hand, bypassing the pumps."""
        volumes = np.asarray(volumes_ml, dtype=float)
        if volumes.shape != (N_CHANNELS,) or np.any(volumes < 0):
            raise ValueError("expected five volumes that are not negative")
        with self.lock:
            if stirred:
                self._cup.mixed = self._cup.mixed + self._cup.unmixed + volumes
                self._cup.unmixed = np.zeros(N_CHANNELS)
            else:
                self._cup.unmixed = self._cup.unmixed + volumes

    def place_under_sensor(self, target: Lab | None) -> None:
        """Put an opaque surface under the sensor, for example a card patch.

        ``None`` removes it, the sensor then sees the cup again. An empty cup
        is the white ground of F41.
        """
        with self.lock:
            self._sensor_target = target

    # Ground truth ---------------------------------------------------------

    def cup_volumes(self) -> tuple[float, ...]:
        """True volume of each liquid in the cup, in ml."""
        with self.lock:
            return tuple(float(v) for v in self._cup.mixed + self._cup.unmixed)

    def total_volume(self) -> float:
        return float(sum(self.cup_volumes()))

    def unmixed_share(self) -> float:
        """Part of the cup content that is not stirred in yet, 0 to 1."""
        with self.lock:
            total = float(np.sum(self._cup.mixed + self._cup.unmixed))
            return float(np.sum(self._cup.unmixed)) / total if total > 0 else 0.0

    def true_lab(self) -> Lab:
        """Colour the cup content has once it is perfectly stirred."""
        return Lab.from_array(
            optics.mix_lab(
                np.array(self.cup_volumes()), self.config.optics, self._optics_reference_ml
            )
        )

    def estop_pressed(self) -> bool:
        with self.lock:
            return self._estop_pressed

    def pump_flowing(self) -> int | None:
        """Channel through which liquid is really flowing right now."""
        with self.lock:
            return self._pump_signal if self._pump_flowing else None

    def stirrer_turning(self) -> bool:
        with self.lock:
            return self._stirrer_signal and not self._estop_pressed

    # Used by the simulated drivers ------------------------------------------

    def set_pump_signal(self, channel: int | None, seconds: float = float("inf")) -> bool:
        """Command one pump for ``seconds`` of virtual time, or all pumps off.

        The run ends by itself after exactly ``seconds``, like a timer in the
        driver. It does not depend on how punctually the caller comes back to
        switch the signal off, which on a busy host can be late.

        Returns ``False`` and changes nothing if the pump outputs are jammed.
        """
        with self.lock:
            if Component.PUMPS in self._jammed:
                return False
            self._end_flow()
            self._pump_signal = channel
            if channel is not None:
                self._pump_remaining_s = seconds
                self._pump_signal_s = 0.0
                self._run_factor = 1.0 + float(self.rng.normal(0.0, self.config.flow_noise))
                self._pump_flowing = seconds > 0 and not self._estop_pressed
            return True

    def pump_signal_seconds(self) -> float:
        """How long the current or last pump signal was on, in virtual seconds."""
        with self.lock:
            return self._pump_signal_s

    def set_stirrer_signal(self, on: bool) -> bool:
        """Returns ``False`` and changes nothing if the stirrer output is jammed."""
        with self.lock:
            if Component.STIRRER in self._jammed:
                return False
            self._stirrer_signal = on
            return True

    def subscribe_estop(self, listener: Callable[[bool], None]) -> Callable[[], None]:
        with self.lock:
            self._estop_listeners.append(listener)

        def unsubscribe() -> None:
            with self.lock:
                if listener in self._estop_listeners:
                    self._estop_listeners.remove(listener)

        return unsubscribe

    def read_sensor(self) -> SensorReading:
        with self.lock:
            cfg = self.config
            white = np.array(cfg.sensor_white_counts)
            if not self.led_on:
                signal = np.zeros_like(white)
            else:
                if self._sensor_target is not None:
                    spectral, nir = optics.surface_reflectance(self._sensor_target.as_array())
                else:
                    seen = self._cup.mixed + self._cup.unmixed * np.array(cfg.unmixed_visibility)
                    spectral, nir = optics.liquid_transmittance(
                        seen, cfg.optics, self._optics_reference_ml
                    )
                relative = np.array([*spectral, float(np.mean(spectral)), nir])
                signal = white * relative
            noise_rel = cfg.sensor_noise + cfg.turbulence_noise * self._turbulence
            counts = (
                cfg.sensor_dark_counts
                + signal * (1.0 + self.rng.normal(0.0, noise_rel, signal.shape))
                + self.rng.normal(0.0, cfg.sensor_noise_counts, signal.shape)
            )
            return SensorReading.from_array(np.clip(counts, 0.0, 65535.0), led_on=self.led_on)

    def render_camera(self):
        with self.lock:
            width, height = self.config.camera_resolution
            return render(self.scene, width, height, self.config.camera_noise, self.rng)

    # Physics --------------------------------------------------------------

    def _set_estop(self, pressed: bool) -> None:
        with self.lock:
            if pressed == self._estop_pressed:
                return
            self._estop_pressed = pressed
            if pressed:
                self._end_flow()
            elif self._pump_signal is not None and self._pump_remaining_s > 0:
                # A driver that still commands a pump lets it start again as
                # soon as power is back. Only the software can prevent that.
                self._pump_flowing = True
            # A broken signal wire cuts the message, not the power.
            wired = Component.ESTOP not in self._faults
            listeners = list(self._estop_listeners) if wired else []
        for listener in listeners:
            listener(pressed)

    def _end_flow(self) -> None:
        if self._pump_flowing and self._pump_signal is not None:
            channel = self._pump_signal
            self._cup.unmixed[channel] += self.config.afterflow_ml[channel] * self._run_factor
        self._pump_flowing = False

    def _step(self, dt: float) -> None:
        """Let ``dt`` seconds pass. Called by the clock with the lock held."""
        if self._pump_signal is not None and self._pump_remaining_s > 0:
            channel = self._pump_signal
            on = min(dt, self._pump_remaining_s)
            self._pump_remaining_s -= on
            self._pump_signal_s += on
            if self._pump_flowing:
                flow = self.true_flow_ml_per_s[channel] * self._run_factor
                self._cup.unmixed[channel] += flow * on
            if self._pump_remaining_s <= 0:
                self._end_flow()
        if self._stirrer_signal and not self._estop_pressed:
            moved = self._cup.unmixed * (1.0 - math.exp(-dt / self.config.mix_time_constant_s))
            self._cup.unmixed = self._cup.unmixed - moved
            self._cup.mixed = self._cup.mixed + moved
            self._turbulence = 1.0
        else:
            self._turbulence *= math.exp(-dt / self.config.settle_time_constant_s)
