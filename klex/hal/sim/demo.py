"""Demo of the simulated device: ``uv run python -m klex.hal.sim.demo [hex]``.

Shows the hardware abstraction on its own, without the control layer:
calibrates the virtual pumps and sensor by hand, mixes a target colour with
the model in operation and corrects it in bounded rounds. The product flow
with states and safety is ``klex.control.demo``. Output is in German, as on
the dashboard.
"""

from __future__ import annotations

import sys

from klex.color import (
    Lab,
    add_volumes,
    create_mixing_model,
    create_optimizer,
    create_sensor_calibrator,
    default_card,
    total_ml,
)
from klex.color.mix import EMPTY
from klex.config import Settings
from klex.hal.sim import create_sim_hardware
from klex.hal.sim.bench import (
    calibrate_pumps,
    calibrate_sensor,
    dose,
    measure_lab,
    stir_and_settle,
)


def _ml(volumes) -> str:
    return "  ".join(f"{v:5.1f}" for v in volumes)


def main(argv: list[str]) -> int:
    settings = Settings()
    target = Lab.from_hex(argv[1] if len(argv) > 1 else "#6fa8dc")
    hw = create_sim_hardware(settings)
    faults = hw.initialise()
    if faults:
        print("Störung:", "; ".join(str(f) for f in faults))
        return 1

    print("kleX Simulator")
    print(f"Zielfarbe {target.to_hex()}  L={target.L:.1f} a={target.a:.1f} b={target.b:.1f}")

    pumps = calibrate_pumps(hw)
    print("Pumpen kalibriert (ml/s):", "  ".join(f"{f:.3f}" for f in pumps.flow_ml_per_s))
    calibrator = create_sensor_calibrator(settings)
    sensor = calibrate_sensor(hw, calibrator, default_card())
    print(f"Sensor kalibriert, Restfehler Delta E {sensor.residual_delta_e:.2f}")

    optimizer = create_optimizer(create_mixing_model(settings), settings)
    recipe = optimizer.first_recipe(target)
    names = "  ".join(f"{label[:5]:>5}" for label in settings.channels.labels)
    print(f"\n           {names}")
    print(f"Rezept     {_ml(recipe.volumes_ml)}   erwartet Delta E {recipe.expected_delta_e:.1f}")
    if not recipe.reachable:
        print("Zielfarbe nicht erreichbar, Vorgang wird nicht gestartet.")
        return 0

    start = hw.clock.now()
    cup = EMPTY
    additions = recipe.volumes_ml
    reason = "maximale Anzahl Durchgänge"
    for number in range(1, settings.mixing.max_rounds + 1):
        cup = add_volumes(cup, dose(hw, pumps, additions))
        stir_and_settle(hw)
        measured = measure_lab(hw, calibrator, sensor)
        delta_e = measured.delta_e(target)
        print(
            f"Durchgang {number}/{settings.mixing.max_rounds}: Becher {total_ml(cup):5.1f} ml, "
            f"gemessen {measured.to_hex()}, Delta E {delta_e:.2f}"
        )
        if delta_e <= settings.mixing.delta_e_limit:
            reason = "Zielfarbe erreicht"
            break
        correction = optimizer.correction(target, cup, measured)
        if not correction.improves:
            reason = "keine Verbesserung durch Zugabe möglich"
            break
        additions = correction.additions_ml
        print(f"Zugabe     {_ml(additions)}")

    print(f"\nEnde: {reason}. Dauer {hw.clock.now() - start:.0f} s (simuliert).")
    print(f"Wahrer Becherinhalt (ml): {_ml(hw.world.cup_volumes())}")
    hw.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
