"""CIELAB value type, conversions and Delta E 2000 (F42).

White point and observer, used everywhere in kleX: **D65, CIE 1931 2 degree
standard observer**. D65 is the white point of sRGB, so hex and RGB input
from the dashboard (F13) converts without chromatic adaptation. Reference card
values that the manufacturer states for D50 must be converted once with
``adapt_d50_to_d65`` before they are stored.

sRGB values are floats from 0 to 1 unless a name says ``srgb8`` (0 to 255).
"""

from __future__ import annotations

import warnings
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

with warnings.catch_warnings():
    # colour-science warns at import that Matplotlib is missing; kleX never plots.
    warnings.simplefilter("ignore")
    import colour

OBSERVER = "CIE 1931 2 Degree Standard Observer"
ILLUMINANT = "D65"
WHITE_XY = np.array(colour.CCS_ILLUMINANTS[OBSERVER][ILLUMINANT])
WHITE_XYZ = colour.xy_to_XYZ(WHITE_XY)
_D50_XYZ = colour.xy_to_XYZ(np.array(colour.CCS_ILLUMINANTS[OBSERVER]["D50"]))

ArrayLike = Sequence[float] | np.ndarray


def xyz_to_lab(xyz: ArrayLike) -> np.ndarray:
    """XYZ (Y of white = 1) to CIELAB. Works on (..., 3) arrays."""
    return np.asarray(colour.XYZ_to_Lab(np.asarray(xyz, dtype=float), illuminant=WHITE_XY))


def lab_to_xyz(lab: ArrayLike) -> np.ndarray:
    return np.asarray(colour.Lab_to_XYZ(np.asarray(lab, dtype=float), illuminant=WHITE_XY))


def linear_srgb_to_lab(rgb: ArrayLike) -> np.ndarray:
    """Linear-light sRGB (no transfer curve) to CIELAB."""
    xyz = colour.sRGB_to_XYZ(
        np.asarray(rgb, dtype=float),
        illuminant=WHITE_XY,
        chromatic_adaptation_transform=None,
        apply_cctf_decoding=False,
    )
    return xyz_to_lab(xyz)


def lab_to_linear_srgb(lab: ArrayLike) -> np.ndarray:
    """CIELAB to linear-light sRGB. Not clipped: out-of-gamut colours leave 0 to 1."""
    return np.asarray(
        colour.XYZ_to_sRGB(
            lab_to_xyz(lab),
            illuminant=WHITE_XY,
            chromatic_adaptation_transform=None,
            apply_cctf_encoding=False,
        )
    )


def srgb_to_lab(rgb: ArrayLike) -> np.ndarray:
    """Encoded sRGB (0 to 1) to CIELAB. Works on (..., 3) arrays."""
    xyz = colour.sRGB_to_XYZ(
        np.asarray(rgb, dtype=float), illuminant=WHITE_XY, chromatic_adaptation_transform=None
    )
    return xyz_to_lab(xyz)


def lab_to_srgb(lab: ArrayLike, clip: bool = True) -> np.ndarray:
    """CIELAB to encoded sRGB. With ``clip`` the result is forced into 0 to 1."""
    linear = lab_to_linear_srgb(lab)
    if clip:
        linear = np.clip(linear, 0.0, 1.0)
    return np.asarray(colour.cctf_encoding(linear, function="sRGB"))


def adapt_d50_to_d65(lab_d50: ArrayLike) -> np.ndarray:
    """Convert CIELAB values stated for D50 to the kleX white point (Bradford)."""
    d50_xy = np.array(colour.CCS_ILLUMINANTS[OBSERVER]["D50"])
    xyz = colour.Lab_to_XYZ(np.asarray(lab_d50, dtype=float), illuminant=d50_xy)
    adapted = colour.adaptation.chromatic_adaptation_VonKries(
        xyz, _D50_XYZ, WHITE_XYZ, transform="Bradford"
    )
    return xyz_to_lab(adapted)


def delta_e_2000_many(lab1: ArrayLike, lab2: ArrayLike) -> np.ndarray:
    """CIEDE2000 between (..., 3) arrays, broadcasting."""
    a = np.asarray(lab1, dtype=float)
    b = np.asarray(lab2, dtype=float)
    return np.asarray(colour.delta_E(a, b, method="CIE 2000"))


@dataclass(frozen=True)
class Lab:
    """One CIELAB colour (D65, 2 degree observer)."""

    L: float
    a: float
    b: float

    def as_array(self) -> np.ndarray:
        return np.array([self.L, self.a, self.b], dtype=float)

    def as_tuple(self) -> tuple[float, float, float]:
        return (self.L, self.a, self.b)

    @classmethod
    def from_array(cls, values: ArrayLike) -> Lab:
        L, a, b = (float(v) for v in np.asarray(values, dtype=float).reshape(3))
        return cls(L, a, b)

    @classmethod
    def from_srgb(cls, rgb: ArrayLike) -> Lab:
        """From encoded sRGB, components 0 to 1."""
        return cls.from_array(srgb_to_lab(rgb))

    @classmethod
    def from_srgb8(cls, rgb: Sequence[int]) -> Lab:
        """From encoded sRGB, components 0 to 255."""
        values = [int(v) for v in rgb]
        if len(values) != 3 or any(not 0 <= v <= 255 for v in values):
            raise ValueError(f"not an 8-bit RGB triple: {rgb!r}")
        return cls.from_srgb([v / 255 for v in values])

    @classmethod
    def from_hex(cls, text: str) -> Lab:
        """From ``#rrggbb``, ``rrggbb`` or the short form ``#rgb``."""
        digits = text.strip().removeprefix("#")
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        if len(digits) != 6:
            raise ValueError(f"not a hex colour: {text!r}")
        try:
            rgb = [int(digits[i : i + 2], 16) for i in (0, 2, 4)]
        except ValueError:
            raise ValueError(f"not a hex colour: {text!r}") from None
        return cls.from_srgb8(rgb)

    def to_srgb(self) -> tuple[float, float, float]:
        """Encoded sRGB, 0 to 1, clipped into the gamut."""
        r, g, b = (float(v) for v in lab_to_srgb(self.as_array()))
        return (r, g, b)

    def to_srgb8(self) -> tuple[int, int, int]:
        r, g, b = (round(v * 255) for v in self.to_srgb())
        return (r, g, b)

    def to_hex(self) -> str:
        """``#rrggbb`` of the nearest displayable colour, for the dashboard."""
        return "#{:02x}{:02x}{:02x}".format(*self.to_srgb8())

    def in_srgb_gamut(self, tolerance: float = 1e-3) -> bool:
        linear = lab_to_linear_srgb(self.as_array())
        return bool(np.all(linear >= -tolerance) and np.all(linear <= 1 + tolerance))

    def lighter(self, offset: float) -> Lab:
        """Same colour with L raised by ``offset``, at most 100 (F23)."""
        return Lab(min(100.0, max(0.0, self.L + offset)), self.a, self.b)

    def delta_e(self, other: Lab) -> float:
        return delta_e_2000(self, other)


def delta_e_2000(lab1: Lab, lab2: Lab) -> float:
    """Colour difference CIEDE2000 between two colours (F42)."""
    return float(delta_e_2000_many(lab1.as_array(), lab2.as_array()))
