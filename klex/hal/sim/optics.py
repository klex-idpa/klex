"""Colour behaviour of the simulated liquids, sensor and camera.

None of this is measured Ecoline data. The numbers are chosen so that the
simulated device behaves plausibly: cyan, magenta, yellow and black absorb in
the right bands and darken the mix, water only dilutes.
"""

from __future__ import annotations

import numpy as np

from klex.color.lab import (
    ILLUMINANT,
    OBSERVER,
    WHITE_XYZ,
    colour,
    lab_to_linear_srgb,
    lab_to_xyz,
    xyz_to_lab,
)
from klex.hal.interfaces import SPECTRAL_WAVELENGTHS_NM

_WAVELENGTHS = np.array(SPECTRAL_WAVELENGTHS_NM, dtype=float)

# Absorbance per channel for a cup filled with one liquid only. Rows: cyan,
# magenta, yellow, black, water. Columns: F1 to F8.
LIQUID_ABSORBANCE = np.array(
    [
        [0.05, 0.05, 0.10, 0.20, 0.55, 1.20, 1.80, 1.60],
        [0.20, 0.30, 0.70, 1.50, 1.70, 0.80, 0.10, 0.05],
        [1.60, 1.70, 1.00, 0.20, 0.05, 0.02, 0.02, 0.02],
        [2.20, 2.20, 2.10, 2.10, 2.00, 2.00, 1.90, 1.80],
        [0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00],
    ]
)
LIQUID_ABSORBANCE_NIR = np.array([0.03, 0.02, 0.01, 0.40, 0.00])


def _xyz_weights() -> np.ndarray:
    """(3, 8) matrix from the eight band values to XYZ, white maps to white."""
    cmfs = colour.MSDS_CMFS[OBSERVER]
    illuminant = colour.SDS_ILLUMINANTS[ILLUMINANT]
    weights = np.array([np.asarray(cmfs[w]) * float(illuminant[w]) for w in _WAVELENGTHS]).T
    return weights * (WHITE_XYZ / weights.sum(axis=1))[:, None]


_XYZ_WEIGHTS = _xyz_weights()
_XYZ_WEIGHTS_PINV = np.linalg.pinv(_XYZ_WEIGHTS)


def _rgb_basis() -> np.ndarray:
    """(8, 3) smooth spectra for red, green and blue that add up to 1."""
    centres = np.array([610.0, 540.0, 455.0])
    widths = np.array([45.0, 40.0, 40.0])
    basis = np.exp(-0.5 * ((_WAVELENGTHS[:, None] - centres) / widths) ** 2)
    return basis / basis.sum(axis=1, keepdims=True)


_RGB_BASIS = _rgb_basis()


OPTICS_SHARES = "shares"
OPTICS_PATH = "path"
OPTICS_MODES = (OPTICS_SHARES, OPTICS_PATH)


def liquid_transmittance(
    volumes_ml: np.ndarray, mode: str = OPTICS_SHARES, reference_ml: float = 50.0
) -> tuple[np.ndarray, float]:
    """Band transmittance (8 values) and NIR transmittance of a mix.

    Absorbance adds up over the liquids (Beer-Lambert). What counts as the
    concentration depends on ``mode``:

    ``shares``: the share of each liquid in the cup. Colour depends on the
    composition only, water lightens the mix.

    ``path``: the amount of each liquid in the light path. The sensor looks
    from above through the whole depth of a cylindrical cup onto a white
    floor, so more liquid means a longer path. Water makes the cup deeper
    without removing any dye from the path, and the reading stays the same.
    The absorbance table applies to ``reference_ml`` of one liquid, so both
    modes agree for a cup holding exactly ``reference_ml``.

    An empty cup shows the white ground in both modes.
    """
    if mode not in OPTICS_MODES:
        raise ValueError(f"unknown optics mode: {mode!r}")
    volumes = np.asarray(volumes_ml, dtype=float)
    total = float(np.sum(volumes))
    if total <= 0:
        return np.ones(len(_WAVELENGTHS)), 1.0
    amounts = volumes / (total if mode == OPTICS_SHARES else reference_ml)
    spectral = 10.0 ** -(amounts @ LIQUID_ABSORBANCE)
    nir = float(10.0 ** -(amounts @ LIQUID_ABSORBANCE_NIR))
    return spectral, nir


def surface_reflectance(lab: np.ndarray) -> tuple[np.ndarray, float]:
    """Band reflectance and NIR reflectance of an opaque surface, for example

    a patch of the reference card under the sensor.

    Many spectra have the same colour. A smooth one is guessed from the RGB
    values and then shifted so that its colour under D65 is exactly ``lab``:
    the card then really has the colours its manufacturer states.
    """
    rgb = np.clip(lab_to_linear_srgb(lab), 0.01, 1.0)
    guess = np.exp(_RGB_BASIS @ np.log(rgb))
    spectral = guess + _XYZ_WEIGHTS_PINV @ (lab_to_xyz(lab) - _XYZ_WEIGHTS @ guess)
    return np.clip(spectral, 0.005, 1.2), float(np.mean(rgb))


def bands_to_lab(spectral: np.ndarray) -> np.ndarray:
    """The CIELAB colour a band spectrum has under D65."""
    return xyz_to_lab(_XYZ_WEIGHTS @ np.asarray(spectral, dtype=float))


def mix_lab(
    volumes_ml: np.ndarray, mode: str = OPTICS_SHARES, reference_ml: float = 50.0
) -> np.ndarray:
    """Ground truth colour of a perfectly stirred mix."""
    spectral, _ = liquid_transmittance(np.asarray(volumes_ml, dtype=float), mode, reference_ml)
    return bands_to_lab(spectral)


# Camera: crosstalk between the colour channels, a white balance that is
# slightly off and a transfer curve that is not the sRGB one. The calibration
# matrix of F11 has to undo all of it.
CAMERA_MATRIX = np.array(
    [
        [0.84, 0.13, 0.03],
        [0.09, 0.80, 0.11],
        [0.03, 0.16, 0.81],
    ]
) * np.array([[0.94], [1.00], [0.86]])
CAMERA_GAMMA = 2.2
CAMERA_VIGNETTE = 0.06


def camera_response(lab: np.ndarray) -> np.ndarray:
    """Encoded camera RGB (0 to 1) the simulated camera sees for a colour."""
    linear = np.clip(lab_to_linear_srgb(lab), 0.0, 1.0)
    return np.clip(linear @ CAMERA_MATRIX.T, 0.0, 1.0) ** (1.0 / CAMERA_GAMMA)
