"""Demo of the controller: ``uv run python -m klex.control.demo [hex]``.

Runs the guided pump and sensor calibration and then a complete mixing run
against the simulator, and prints every state and round. The demo plays the
user: it "weighs" what a pump delivered and holds the card patches under the
sensor. Output is in German, as on the dashboard.
"""

from __future__ import annotations

import sys

from klex.api.db import Database
from klex.color.lab import Lab
from klex.config import N_CHANNELS, Settings
from klex.control.controller import Controller
from klex.control.state import State
from klex.control.status import Status
from klex.control.texts import END_REASON_TEXT
from klex.hal.sim import SimHardware, create_sim_hardware


def _ml(volumes) -> str:
    return "  ".join(f"{v:5.1f}" for v in volumes)


def _calibrate_pumps(controller: Controller, hw: SimHardware) -> None:
    for channel in range(N_CHANNELS):
        controller.start_pump_calibration(channel)
        for _ in range(2):  # one long and one short run
            hw.world.empty_cup()
            controller.run_pump_calibration()
            controller.wait_idle()
            controller.enter_pump_amount(hw.world.cup_volumes()[channel])
        info = controller.status().calibration
        label = controller.settings.channels.labels[channel]
        print(
            f"  Pumpe {label:8} {info.flow_ml_per_s:.3f} ml/s, Nachlauf {info.afterflow_ml:.2f} ml"
        )
        controller.save_calibration()
    hw.world.empty_cup()


def _calibrate_sensor(controller: Controller, hw: SimHardware) -> None:
    controller.start_sensor_calibration()
    hw.world.empty_cup()
    for _ in range(2):  # dark, then white ground
        controller.measure_sensor_step()
        controller.wait_idle()
    for patch in controller.card.patches:
        hw.world.place_under_sensor(patch.lab)
        controller.measure_sensor_step()
        controller.wait_idle()
    hw.world.place_under_sensor(None)
    controller.save_calibration()
    print(f"  Sensor mit {len(controller.card.patches)} Farbfeldern kalibriert")


class _Printer:
    """Prints state changes and finished rounds as they are pushed."""

    def __init__(self) -> None:
        self.state: State | None = None
        self.rounds = 0

    def __call__(self, status: Status) -> None:
        for info in status.history[self.rounds :]:
            delta = "   -" if info.delta_e is None else f"{info.delta_e:5.2f}"
            colour = "-" if info.measured is None else info.measured.to_hex()
            print(
                f"    Durchgang {info.number}/{status.max_rounds}: Becher "
                f"{sum(info.cup_ml):5.1f} ml, gemessen {colour}, Delta E {delta}"
            )
        self.rounds = len(status.history)
        if status.state is not self.state:
            self.state = status.state
            print(f"  [{status.state.value}]")


def main(argv: list[str]) -> int:
    # The demo has no dashboard that could send a sign of life.
    settings = Settings().with_overrides({"control": {"heartbeat_timeout_s": 0.0}})
    target = Lab.from_hex(argv[1] if len(argv) > 1 else "#f1c40f")
    hw = create_sim_hardware(settings)
    controller = Controller(settings, hw, Database(":memory:"))
    status = controller.startup()
    print("kleX Steuerung im Simulator")
    print(f"Zustand nach dem Start: {status.state.value}, Pumpe läuft: {hw.pumps.running()}")

    print("Kalibrierung")
    _calibrate_pumps(controller, hw)
    _calibrate_sensor(controller, hw)

    print(f"Zielfarbe {target.to_hex()}  L={target.L:.1f} a={target.a:.1f} b={target.b:.1f}")
    controller.subscribe(_Printer())
    controller.set_target(target, "hex")
    status = controller.wait_idle()
    recipe = status.recipe
    names = "  ".join(f"{label[:5]:>5}" for label in settings.channels.labels)
    print(f"             {names}")
    print(f"    Rezept   {_ml(recipe.volumes_ml)}   erwartet Delta E {recipe.expected_delta_e:.1f}")
    if not status.allows("start_mix"):
        print(f"  {status.message}. Der Vorgang wird nicht gestartet.")
        controller.shutdown()
        return 0

    started = hw.clock.now()
    controller.start_mix()
    status = controller.wait_idle(timeout=60.0)
    print(
        f"Ende: {END_REASON_TEXT[status.end_reason]}. Delta E {status.last_delta_e:.2f} nach "
        f"{len(status.history)} Durchgängen, {hw.clock.now() - started:.0f} s (simuliert)."
    )
    print(f"Becher laut Steuerung (ml): {_ml(status.cup_ml)}")
    print(f"Becher wirklich (ml):       {_ml(hw.world.cup_volumes())}")
    controller.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
