"""Repeatability of the colour capture (F14, T04).

The reference card lies in the photo box. The same patches are captured
several times; for every patch the report states how far the captures scatter
and how far their mean lies from the manufacturer value.

Run it as ``uv run python -m klex.vision.repeatability``. With ``KLEX_HW=sim``
the simulated card is used, on the device the card has to be in the box.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from klex.color.lab import Lab, delta_e_2000_many
from klex.color.reference import ReferenceCard
from klex.config import Settings
from klex.vision.api import CameraCalibration, Vision


@dataclass(frozen=True)
class PatchRepeatability:
    index: int
    name: str
    nominal: Lab
    captures: tuple[Lab, ...]
    mean: Lab
    spread_delta_e: float  # largest Delta E between any two captures
    deviation_delta_e: float  # Delta E between the mean and the nominal value


@dataclass(frozen=True)
class RepeatabilityReport:
    patches: tuple[PatchRepeatability, ...]
    captures: int
    limit_delta_e: float

    @property
    def max_spread_delta_e(self) -> float:
        return max(p.spread_delta_e for p in self.patches)

    @property
    def mean_deviation_delta_e(self) -> float:
        return float(np.mean([p.deviation_delta_e for p in self.patches]))

    @property
    def passed(self) -> bool:
        """T04: every patch scatters by less than the limit."""
        return self.max_spread_delta_e < self.limit_delta_e

    def rows(self) -> list[dict[str, object]]:
        """One row per patch, for the test protocol and the CSV export."""
        return [
            {
                "Feld": p.index + 1,
                "Name": p.name,
                "Soll L": round(p.nominal.L, 2),
                "Soll a": round(p.nominal.a, 2),
                "Soll b": round(p.nominal.b, 2),
                "Ist L": round(p.mean.L, 2),
                "Ist a": round(p.mean.a, 2),
                "Ist b": round(p.mean.b, 2),
                "Streuung Delta E": round(p.spread_delta_e, 2),
                "Abweichung Delta E": round(p.deviation_delta_e, 2),
            }
            for p in self.patches
        ]

    def to_markdown(self) -> str:
        rows = self.rows()
        header = list(rows[0])
        lines = [
            "| " + " | ".join(header) + " |",
            "|" + "---|" * len(header),
            *("| " + " | ".join(str(row[key]) for key in header) + " |" for row in rows),
            "",
            f"Aufnahmen pro Feld: {self.captures}",
            f"Grösste Streuung: Delta E {self.max_spread_delta_e:.2f} "
            f"(Grenzwert {self.limit_delta_e:.1f})",
            f"Mittlere Abweichung vom Sollwert: Delta E {self.mean_deviation_delta_e:.2f}",
            f"Ergebnis T04: {'erfüllt' if self.passed else 'nicht erfüllt'}",
        ]
        return "\n".join(lines)

    def write_csv(self, path: Path) -> None:
        rows = self.rows()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def default_patches(card: ReferenceCard, count: int) -> tuple[int, ...]:
    """``count`` patches spread evenly over the card."""
    count = min(count, len(card.patches))
    return tuple(int(i) for i in np.linspace(0, len(card.patches) - 1, count).round())


def measure_repeatability(
    capture: Callable[[], np.ndarray],
    vision: Vision,
    calibration: CameraCalibration,
    card: ReferenceCard,
    settings: Settings,
    patches: Sequence[int] | None = None,
    captures: int | None = None,
) -> RepeatabilityReport:
    """Capture the card ``captures`` times and compare the chosen patches.

    ``capture`` returns one frame, usually ``hw.camera.capture``. ``vision``
    must offer ``patch_colours``, as the vision from ``create_vision`` does.
    """
    captures = settings.camera.repeat_captures if captures is None else captures
    if captures < 2:
        raise ValueError("repeatability needs at least two captures")
    chosen = (
        default_patches(card, settings.camera.repeat_patches) if patches is None else tuple(patches)
    )
    if not chosen or any(not 0 <= i < len(card.patches) for i in chosen):
        raise ValueError("patch numbers outside the card")

    # Shape (captures, chosen patches, 3).
    measured = np.array(
        [vision.patch_colours(capture(), card, calibration)[list(chosen)] for _ in range(captures)]
    )
    results = []
    for column, index in enumerate(chosen):
        labs = measured[:, column, :]
        mean = labs.mean(axis=0)
        nominal = card.patches[index].lab
        results.append(
            PatchRepeatability(
                index=index,
                name=card.patches[index].name,
                nominal=nominal,
                captures=tuple(Lab.from_array(v) for v in labs),
                mean=Lab.from_array(mean),
                spread_delta_e=float(delta_e_2000_many(labs[:, None, :], labs[None, :, :]).max()),
                deviation_delta_e=float(delta_e_2000_many(mean, nominal.as_array())),
            )
        )
    return RepeatabilityReport(tuple(results), captures, settings.camera.repeat_delta_e)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="T04: Wiederholbarkeit der Farberfassung")
    parser.add_argument(
        "--kalibrierung",
        type=Path,
        help="gespeicherte Kamerakalibrierung als JSON; ohne Angabe wird neu kalibriert",
    )
    parser.add_argument("--felder", type=int, nargs="+", help="Feldnummern ab 1")
    parser.add_argument("--aufnahmen", type=int, help="Aufnahmen pro Feld")
    parser.add_argument("--csv", type=Path, help="Tabelle zusätzlich als CSV speichern")
    args = parser.parse_args(argv)

    # Imported here: the measurement itself needs no hardware layer.
    from klex.color.reference import load_reference_card
    from klex.config import load_settings
    from klex.hal import create_hardware
    from klex.vision.api import create_vision

    settings = load_settings()
    card = load_reference_card(settings)
    vision = create_vision(settings)
    hw = create_hardware(settings)
    try:
        faults = hw.initialise()
        if faults:
            print("Störung: " + "; ".join(str(fault) for fault in faults), file=sys.stderr)
            return 2
        if hw.simulated:
            from klex.hal.sim import CardScene

            hw.world.scene = CardScene(card)
        if args.kalibrierung:
            calibration = CameraCalibration.from_dict(
                json.loads(args.kalibrierung.read_text(encoding="utf-8"))
            )
        else:
            calibration = vision.calibrate(hw.camera.capture(), card)
            print(
                "Neu kalibriert, mittlere Restabweichung "
                f"Delta E {calibration.residual_delta_e:.2f}\n"
            )
        report = measure_repeatability(
            hw.camera.capture,
            vision,
            calibration,
            card,
            settings,
            patches=[n - 1 for n in args.felder] if args.felder else None,
            captures=args.aufnahmen,
        )
    finally:
        hw.close()

    print(report.to_markdown())
    if args.csv:
        report.write_csv(args.csv)
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
