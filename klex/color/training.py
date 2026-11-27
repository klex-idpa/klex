"""Training, comparison and choice of the mixing model (F20, F24, T06).

Command: ``uv run python -m klex.color.training``. It reads the data points
from the database, trains both model variants on one part, checks them on the
rest, saves the better one as the model for operation and writes the
comparison report for the test protocol.

``refit_model`` does the same from code. The control layer calls it when new
correction rounds should flow into the model (risk table, chapter 7.3).
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from klex.color.absorption import AbsorptionModel
from klex.color.mix import Volumes, as_volumes
from klex.color.model import (
    MODEL_FILE_NAME,
    DataPoint,
    FitReport,
    MixingModel,
    evaluate_model,
)
from klex.color.neural import NeuralModel
from klex.color.sensor_calibration import SensorCalibration
from klex.color.spectral import METHOD as SENSOR_METHOD
from klex.config import N_CHANNELS, Settings, load_settings

if TYPE_CHECKING:
    # Only for type hints: ``klex.api`` sits above ``klex.color``.
    from klex.api.db import Database

REPORT_NAME = "modellvergleich"

SPLIT_BY_SERIES = "series"
SPLIT_BY_POINT = "points"
# With fewer cups than this a split by cup would leave too little to test on.
_MIN_SERIES_FOR_SPLIT = 5

_BEHAVIOUR_TEXT = {
    "shares": "Anteile (Wasser hellt auf)",
    "path": "Menge im Lichtweg (Wasser hellt nicht auf)",
    "both": "Anteile und Menge im Lichtweg",
}
_VARIANT_TEXT = {
    AbsorptionModel.name: "Lineares Absorptionsmodell",
    NeuralModel.name: "Neuronales Netz",
}


@dataclass(frozen=True)
class VariantResult:
    name: str
    train: FitReport
    test: FitReport
    note: str  # German, one line for the report


@dataclass(frozen=True)
class Comparison:
    """Result of one training run: the numbers of the test protocol (T06)."""

    created_at: str
    n_points: int
    n_train: int
    n_test: int
    n_without_channels: int
    split: str  # SPLIT_BY_SERIES or SPLIT_BY_POINT
    seed: int
    variants: tuple[VariantResult, ...]
    chosen: str

    def variant(self, name: str) -> VariantResult:
        return next(v for v in self.variants if v.name == name)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_markdown(self) -> str:
        split = (
            "nach Bechern (alle Datenpunkte eines Bechers liegen im selben Teil)"
            if self.split == SPLIT_BY_SERIES
            else "nach einzelnen Datenpunkten"
        )
        lines = [
            "# Vergleich der Mischmodelle (T06, F20, F24)",
            "",
            f"Erstellt: {self.created_at}",
            "",
            f"- Datenpunkte: {self.n_points}, davon {self.n_without_channels} ohne Spektralkanäle",
            f"- Training: {self.n_train}, Prüfung: {self.n_test}",
            f"- Aufteilung: {split}, Startwert {self.seed}",
            "",
            "| Variante | Training Mittel | Training Maximum | Prüfung Mittel | Prüfung Maximum |",
            "|---|---|---|---|---|",
        ]
        for v in self.variants:
            lines.append(
                f"| {_VARIANT_TEXT.get(v.name, v.name)} | {v.train.mean_delta_e:.2f} | "
                f"{v.train.max_delta_e:.2f} | {v.test.mean_delta_e:.2f} | "
                f"{v.test.max_delta_e:.2f} |"
            )
        lines += ["", "Alle Werte sind Delta E 2000 zwischen Vorhersage und Messung.", ""]
        lines += [f"- {_VARIANT_TEXT.get(v.name, v.name)}: {v.note}" for v in self.variants]
        lines += [
            "",
            f"**Im Betrieb verwendet: {_VARIANT_TEXT.get(self.chosen, self.chosen)}** "
            "(kleineres mittleres Delta E auf den Prüfdaten, F24). Das gespeicherte "
            "Modell wurde danach mit allen Datenpunkten neu angepasst; die Zahlen "
            "oben stammen aus der Aufteilung.",
            "",
        ]
        return "\n".join(lines)


def split_points(
    points: Sequence[DataPoint],
    series: Sequence[str] | None,
    train_fraction: float,
    seed: int,
) -> tuple[list[DataPoint], list[DataPoint], str]:
    """Training part, test part and how the split was made (F20).

    Data points collected in one cup build on each other (F51) and are much
    alike. Whole cups therefore go to one side, otherwise the test would be
    easier than reality. With too few cups the points are split one by one.
    """
    if not 0.0 < train_fraction < 1.0:
        raise ValueError("train_fraction must be between 0 and 1")
    if len(points) < 2:
        raise ValueError("at least two data points are needed for a split")
    rng = np.random.default_rng(seed)
    names = sorted(set(series)) if series is not None else []
    if series is not None and len(series) != len(points):
        raise ValueError("one series name per data point is needed")

    if len(names) >= _MIN_SERIES_FOR_SPLIT:
        order = [names[i] for i in rng.permutation(len(names))]
        n_test = min(len(order) - 1, max(1, round(len(order) * (1.0 - train_fraction))))
        test_names = set(order[:n_test])
        in_test = [s in test_names for s in series]
        how = SPLIT_BY_SERIES
    else:
        n_test = min(len(points) - 1, max(1, round(len(points) * (1.0 - train_fraction))))
        chosen = set(rng.permutation(len(points))[:n_test].tolist())
        in_test = [i in chosen for i in range(len(points))]
        how = SPLIT_BY_POINT
    train = [p for p, test in zip(points, in_test, strict=True) if not test]
    test = [p for p, test in zip(points, in_test, strict=True) if test]
    return train, test, how


def _fit_variants(
    points: Sequence[DataPoint], settings: Settings, calibration: SensorCalibration | None
) -> dict[str, MixingModel]:
    absorption = AbsorptionModel(settings)
    absorption.fit(points, calibration)
    neural = NeuralModel(settings, seed=settings.model.split_seed)
    neural.fit(points)
    return {absorption.name: absorption, neural.name: neural}


def compare_models(
    points: Sequence[DataPoint],
    settings: Settings,
    series: Sequence[str] | None = None,
    calibration: SensorCalibration | None = None,
    created_at: datetime | None = None,
) -> tuple[Comparison, MixingModel]:
    """Train both variants, check them on held-out points, pick the better one.

    Returns the comparison and the model for operation: the chosen variant,
    fitted again on all points (with so few points none should be wasted).
    """
    minimum = max(settings.model.min_data_points, 2 * N_CHANNELS)
    if len(points) < minimum:
        raise ValueError(f"at least {minimum} data points are needed, there are {len(points)}")
    seed = settings.model.split_seed
    train, test, how = split_points(points, series, settings.model.train_fraction, seed)
    fitted = _fit_variants(train, settings, calibration)

    results = []
    for name, model in fitted.items():
        if isinstance(model, AbsorptionModel):
            note = f"Die Anpassung wählte das Verhalten: {_BEHAVIOUR_TEXT[model.behaviour]}."
        else:
            note = (
                f"Eine verdeckte Schicht mit {settings.model.mlp_hidden_units} Neuronen, "
                f"Gewichtsdämpfung {settings.model.mlp_alpha:g}."
            )
        results.append(
            VariantResult(name, evaluate_model(model, train), evaluate_model(model, test), note)
        )
    # F24: the smaller mean Delta E on the test data wins.
    chosen = min(results, key=lambda r: r.test.mean_delta_e).name
    comparison = Comparison(
        created_at=(created_at or datetime.now(UTC)).isoformat(timespec="seconds"),
        n_points=len(points),
        n_train=len(train),
        n_test=len(test),
        n_without_channels=sum(p.channels is None for p in points),
        split=how,
        seed=seed,
        variants=tuple(results),
        chosen=chosen,
    )
    return comparison, _fit_variants(points, settings, calibration)[chosen]


def write_report(comparison: Comparison, directory: Path) -> tuple[Path, Path]:
    """Write the report as Markdown and the same numbers as JSON."""
    directory.mkdir(parents=True, exist_ok=True)
    markdown = directory / f"{REPORT_NAME}.md"
    data = directory / f"{REPORT_NAME}.json"
    markdown.write_text(comparison.to_markdown(), encoding="utf-8")
    data.write_text(json.dumps(comparison.to_dict(), indent=2), encoding="utf-8")
    return markdown, data


def collect_points(db: Database, include_runs: bool = True) -> tuple[list[DataPoint], list[str]]:
    """All data points of the device, each with the name of its cup.

    These are the points of the data collection mode (F51) and, with
    ``include_runs``, every measured round of a finished run: a correction
    round is a known cup content with a measured colour, which is exactly what
    a data point is. Rounds are stored without channel values.
    """
    points, series = [], []
    for record in db.list_data_points():
        points.append(record.point)
        series.append(record.series)
    if include_runs:
        offset, page = 0, 200
        while True:
            runs = db.list_runs(limit=page, offset=offset)
            for run in runs:
                if run.end_reason is None:
                    continue
                for round_ in db.list_rounds(run.id):
                    if round_.measured is None or sum(round_.cup_ml) <= 0:
                        continue
                    points.append(DataPoint(round_.cup_ml, round_.measured))
                    series.append(f"run-{run.id}")
            if len(runs) < page:
                break
            offset += page
    return points, series


def _sensor_calibration(db: Database) -> SensorCalibration | None:
    from klex.api.db import CalibrationKind

    record = db.latest_calibration(CalibrationKind.SENSOR)
    if record is None:
        return None
    calibration = SensorCalibration.from_dict(record.data)
    return calibration if calibration.method == SENSOR_METHOD else None


def refit_model(
    db: Database, settings: Settings, include_runs: bool = True, save: bool = True
) -> tuple[Comparison, MixingModel]:
    """Train on everything in the database and put the result into operation.

    Saves the model file and the report. Raises ``ValueError`` if there are
    too few data points. A running flow keeps the model object it
    already has; callers create the model again afterwards.
    """
    points, series = collect_points(db, include_runs)
    comparison, model = compare_models(points, settings, series, _sensor_calibration(db))
    if save:
        model.save(settings.paths.models_dir / MODEL_FILE_NAME)
        write_report(comparison, settings.paths.exports_dir)
    return comparison, model


def collection_plan(
    settings: Settings, cups: int = 10, steps: int = 5, seed: int = 0
) -> list[list[Volumes]]:
    """Recipes for the data collection mode (F51): per cup a list of additions.

    Chosen so that a model can be fitted from few points: every liquid appears
    alone and in mixes, cups are filled to different levels, and some steps add
    only water. Whether water lightens the mix is what tells the two optical
    behaviours apart.
    """
    if cups < 1 or steps < 1:
        raise ValueError("cups and steps must be at least 1")
    mixing = settings.mixing
    rng = np.random.default_rng(seed)
    water = N_CHANNELS - 1
    plan = []
    for cup in range(cups):
        # Step sizes that fill the cup to somewhere between half and full.
        sizes = rng.dirichlet(np.full(steps, 3.0)) * rng.uniform(0.6, 1.0) * mixing.max_volume_ml
        additions = []
        for step, size in enumerate(sizes):
            if step == 0:
                # Start thin: one or two dyes in a lot of water. The first cups
                # take the dyes in turn so that each is seen on its own.
                shares = np.zeros(N_CHANNELS)
                dyes = [cup % water] if cup < water else rng.choice(water, 2, replace=False)
                shares[dyes] = rng.uniform(0.03, 0.35, len(dyes))
                shares[water] = 1.0 - shares.sum()
            elif rng.random() < 0.25:
                shares = np.eye(N_CHANNELS)[water]
            else:
                shares = rng.dirichlet(np.full(N_CHANNELS, 0.4))
            volumes = shares * size
            volumes[volumes < mixing.min_dose_ml] = 0.0
            additions.append(as_volumes(volumes))
        plan.append(additions)
    return plan


def main(argv: Sequence[str] | None = None) -> int:
    from klex.api.db import Database

    arguments = list(sys.argv[1:] if argv is None else argv)
    include_runs = "--nur-datenpunkte" not in arguments
    settings = load_settings()
    if not settings.paths.database.is_file():
        print(f"Keine Datenbank gefunden: {settings.paths.database}")
        return 1
    db = Database(settings.paths.database)
    try:
        comparison, _ = refit_model(db, settings, include_runs)
    except ValueError as error:
        print(f"Kein Modell erstellt: {error}")
        return 1
    print(comparison.to_markdown())
    print(f"Modell gespeichert: {settings.paths.models_dir / MODEL_FILE_NAME}")
    print(f"Bericht gespeichert: {settings.paths.exports_dir / REPORT_NAME}.md und .json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
