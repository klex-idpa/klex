"""Reference colour card: the common scale of camera and sensor (F11, F41).

A reference is a set of patches with CIELAB values from the manufacturer:
either a card with a grid of patches or a plain list of single patches. The
values of the reference that is really used are stored as JSON at
``Settings.paths.reference_card``. Until that file exists the nominal values of
the ColorChecker Classic are used, which is enough for simulation and tests.

The file holds the values as the manufacturer states them, together with the
illuminant and the observer they are stated for. ``ReferenceCard.patches``
always holds them at the kleX white point (D65, see ``klex.color.lab``):

- Values stated for D50 are adapted to D65 when the file is read.
- Values stated for the 10 degree observer cannot be converted to the 2 degree
  observer without the spectra of the patches. They are used as they are, and
  ``observer`` and ``observer_matches`` say so, for documents and dashboard.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from klex.color.lab import ILLUMINANT, Lab, adapt_d50_to_d65, colour
from klex.config import Settings

ILLUMINANTS = ("D65", "D50")
OBSERVERS = ("2", "10")
WORKING_OBSERVER = "2"
_CIE_OBSERVER = {
    "2": "CIE 1931 2 Degree Standard Observer",
    "10": "CIE 1964 10 Degree Standard Observer",
}


def to_working_white(lab, illuminant: str, observer: str) -> np.ndarray:
    """Bring stated CIELAB values, shape (..., 3), to the working white point.

    The observer is never converted. For the 10 degree observer the white
    points of that observer are used, so the result is CIELAB for D65 and
    10 degrees.
    """
    values = np.asarray(lab, dtype=float)
    if illuminant == ILLUMINANT:
        return values
    if observer == WORKING_OBSERVER:
        return adapt_d50_to_d65(values)
    whites = colour.CCS_ILLUMINANTS[_CIE_OBSERVER[observer]]
    source_xy, target_xy = np.array(whites[illuminant]), np.array(whites[ILLUMINANT])
    adapted = colour.adaptation.chromatic_adaptation_VonKries(
        colour.Lab_to_XYZ(values, illuminant=source_xy),
        colour.xy_to_XYZ(source_xy),
        colour.xy_to_XYZ(target_xy),
        transform="Bradford",
    )
    return np.asarray(colour.XYZ_to_Lab(adapted, illuminant=target_xy))


@dataclass(frozen=True)
class Patch:
    name: str
    lab: Lab


@dataclass(frozen=True)
class ReferenceCard:
    """Patches row by row, left to right, top to bottom.

    ``patches`` are at the working white point (D65) and are what the rest of
    the software uses. ``illuminant`` and ``observer`` name what the
    manufacturer stated the values for. If that illuminant is not D65,
    ``stated_patches`` keeps the stated values, so that the file can be
    written back unchanged; build such a card with ``from_stated``.
    """

    name: str
    rows: int
    columns: int
    patches: tuple[Patch, ...]
    illuminant: str = ILLUMINANT
    observer: str = WORKING_OBSERVER
    stated_patches: tuple[Patch, ...] | None = None

    def __post_init__(self) -> None:
        if len(self.patches) != self.rows * self.columns:
            raise ValueError("number of patches does not match rows x columns")
        if self.illuminant not in ILLUMINANTS:
            raise ValueError(f"illuminant must be one of {ILLUMINANTS}, not {self.illuminant!r}")
        if self.observer not in OBSERVERS:
            raise ValueError(f"observer must be one of {OBSERVERS}, not {self.observer!r}")
        if self.illuminant == ILLUMINANT:
            if self.stated_patches is not None and self.stated_patches != self.patches:
                raise ValueError("values stated for D65 need no separate stated_patches")
        elif self.stated_patches is None or len(self.stated_patches) != len(self.patches):
            # Without the stated values nobody could tell whether ``patches``
            # were already adapted, and they might be adapted twice.
            raise ValueError(
                f"values stated for {self.illuminant} must be given through "
                "ReferenceCard.from_stated()"
            )

    @classmethod
    def from_stated(
        cls,
        name: str,
        rows: int,
        columns: int,
        stated: tuple[Patch, ...],
        illuminant: str = ILLUMINANT,
        observer: str = WORKING_OBSERVER,
    ) -> ReferenceCard:
        """Build a reference from the values exactly as the manufacturer states them."""
        stated = tuple(stated)
        if illuminant not in ILLUMINANTS:
            raise ValueError(f"illuminant must be one of {ILLUMINANTS}, not {illuminant!r}")
        if observer not in OBSERVERS:
            raise ValueError(f"observer must be one of {OBSERVERS}, not {observer!r}")
        if illuminant == ILLUMINANT or not stated:
            return cls(name, rows, columns, stated, illuminant, observer)
        working = to_working_white([p.lab.as_tuple() for p in stated], illuminant, observer)
        patches = tuple(
            Patch(p.name, Lab.from_array(v)) for p, v in zip(stated, working, strict=True)
        )
        return cls(name, rows, columns, patches, illuminant, observer, stated)

    @property
    def observer_matches(self) -> bool:
        """False if the values are stated for another observer than the one

        kleX works with (2 degrees). They are then used unconverted, and every
        Delta E against this reference carries that difference.
        """
        return self.observer == WORKING_OBSERVER

    @property
    def stated_for(self) -> str:
        """What the manufacturer stated the values for, for example "D50, 10°"."""
        return f"{self.illuminant}, {self.observer}°"

    @property
    def is_list(self) -> bool:
        """True for a plain list of single patches (one row) instead of a card

        with a grid. A list has no layout: where a patch lies is not known.
        """
        return self.rows == 1

    def labs(self) -> np.ndarray:
        """All patch colours as (n, 3) array."""
        return np.array([p.lab.as_tuple() for p in self.patches], dtype=float)

    def cell_box(
        self, index: int, width: int, height: int, inset: float = 0.25
    ) -> tuple[int, int, int, int]:
        """Pixel box (x0, y0, x1, y1) inside patch ``index`` of an image in

        which the card fills the whole frame. ``inset`` is the share of the
        cell cut away on each side, to stay clear of borders.

        Raises ``ValueError`` for a plain list of patches (``is_list``), which
        has no layout.
        """
        if self.is_list:
            raise ValueError(
                f"reference {self.name!r} is a plain list of patches and has no layout: "
                "there is no box for a patch"
            )
        if not 0 <= index < len(self.patches):
            raise ValueError(f"reference {self.name!r} has no patch {index!r}")
        row, column = divmod(index, self.columns)
        cell_w = width / self.columns
        cell_h = height / self.rows
        x0 = round((column + inset) * cell_w)
        x1 = round((column + 1 - inset) * cell_w)
        y0 = round((row + inset) * cell_h)
        y1 = round((row + 1 - inset) * cell_h)
        return (x0, y0, max(x1, x0 + 1), max(y1, y0 + 1))

    def to_dict(self) -> dict:
        """The file format: the values as stated, with what they are stated for."""
        stated = self.patches if self.stated_patches is None else self.stated_patches
        return {
            "name": self.name,
            "rows": self.rows,
            "columns": self.columns,
            "illuminant": self.illuminant,
            "observer": self.observer,
            "patches": [{"name": p.name, "lab": list(p.lab.as_tuple())} for p in stated],
        }

    @classmethod
    def from_dict(cls, data: dict) -> ReferenceCard:
        """Read the file format. Files without ``illuminant`` and ``observer``

        are taken as D65 and 2 degrees, as before these fields existed.
        """
        return cls.from_stated(
            name=str(data["name"]),
            rows=int(data["rows"]),
            columns=int(data["columns"]),
            stated=tuple(Patch(str(p["name"]), Lab.from_array(p["lab"])) for p in data["patches"]),
            illuminant=str(data.get("illuminant", ILLUMINANT)).strip().upper(),
            # 10 and "10" and "10°" all mean the same in a hand-written file.
            observer=str(data.get("observer", WORKING_OBSERVER)).strip().rstrip("°").strip(),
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
    # The published values are stated for D50. They are converted here and
    # the card is marked D65, because the rounded D65 values are its content.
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
