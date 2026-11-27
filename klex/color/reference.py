"""Reference colour card: the common scale of camera and sensor (F11, F41).

A card is a grid of patches with CIELAB values from the manufacturer, converted
to the kleX white point (D65, see ``klex.color.lab``). The values of the card
that is really used are stored as JSON at ``Settings.paths.reference_card``.
Until that file exists the nominal values of the ColorChecker Classic are used,
which is enough for simulation and tests.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from klex.color.lab import Lab, adapt_d50_to_d65, colour
from klex.config import Settings


@dataclass(frozen=True)
class Patch:
    name: str
    lab: Lab


@dataclass(frozen=True)
class ReferenceCard:
    """Patches row by row, left to right, top to bottom."""

    name: str
    rows: int
    columns: int
    patches: tuple[Patch, ...]

    def __post_init__(self) -> None:
        if len(self.patches) != self.rows * self.columns:
            raise ValueError("number of patches does not match rows x columns")

    def labs(self) -> np.ndarray:
        """All patch colours as (n, 3) array."""
        return np.array([p.lab.as_tuple() for p in self.patches], dtype=float)

    def cell_box(
        self, index: int, width: int, height: int, inset: float = 0.25
    ) -> tuple[int, int, int, int]:
        """Pixel box (x0, y0, x1, y1) inside patch ``index`` of an image in

        which the card fills the whole frame. ``inset`` is the share of the
        cell cut away on each side, to stay clear of borders.
        """
        row, column = divmod(index, self.columns)
        cell_w = width / self.columns
        cell_h = height / self.rows
        x0 = round((column + inset) * cell_w)
        x1 = round((column + 1 - inset) * cell_w)
        y0 = round((row + inset) * cell_h)
        y1 = round((row + 1 - inset) * cell_h)
        return (x0, y0, max(x1, x0 + 1), max(y1, y0 + 1))

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "rows": self.rows,
            "columns": self.columns,
            "patches": [{"name": p.name, "lab": list(p.lab.as_tuple())} for p in self.patches],
        }

    @classmethod
    def from_dict(cls, data: dict) -> ReferenceCard:
        return cls(
            name=str(data["name"]),
            rows=int(data["rows"]),
            columns=int(data["columns"]),
            patches=tuple(Patch(str(p["name"]), Lab.from_array(p["lab"])) for p in data["patches"]),
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> ReferenceCard:
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def default_card() -> ReferenceCard:
    """ColorChecker Classic (24 patches), nominal values from colour-science."""
    checker = colour.CCS_COLOURCHECKERS["ColorChecker24 - After November 2014"]
    names = list(checker.data.keys())
    xyy = np.array([checker.data[name] for name in names], dtype=float)
    # The published values are stated for D50.
    lab_d50 = colour.XYZ_to_Lab(colour.xyY_to_XYZ(xyy), illuminant=checker.illuminant)
    lab = adapt_d50_to_d65(lab_d50)
    return ReferenceCard(
        name="ColorChecker Classic (nominal)",
        rows=int(checker.rows),
        columns=int(checker.columns),
        patches=tuple(
            Patch(name, Lab.from_array(np.round(v, 2))) for name, v in zip(names, lab, strict=True)
        ),
    )


def load_reference_card(settings: Settings) -> ReferenceCard:
    """The card stored in the data directory, or the default card."""
    path = settings.paths.reference_card
    return ReferenceCard.load(path) if path.is_file() else default_card()
