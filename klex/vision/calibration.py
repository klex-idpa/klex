"""Camera calibration against the reference card (F11).

One frame of the card gives one mean camera value per patch. A least squares
fit then finds the correction from camera values to CIELAB:

1. undo the transfer curve: ``linear = (value / 255) ** gamma``
2. undo the loss of light towards the frame edges:
   ``linear / (1 - fx * u**2 - fy * v**2)``, with u and v running from -1 to 1
   across the frame
3. expand to the terms of the chosen form (plain R, G, B for "linear")
4. a matrix takes the terms to XYZ, and XYZ converts to CIELAB

The matrix, gamma and the two falloff factors are fitted together, with the
residual measured in CIELAB, because that is the scale every later step of
kleX judges colours on.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import trim_mean

from klex.color.lab import Lab, delta_e_2000_many, lab_to_xyz, xyz_to_lab
from klex.color.reference import ReferenceCard
from klex.config import VisionSettings
from klex.vision.api import CameraCalibration

METHOD_PREFIX = "klex-rgb-xyz-"
# Number of terms per form. The first three terms are always R, G, B.
FORMS = {"linear": 3, "affine": 4, "root": 6, "poly2": 9}

_GAMMA_BOUNDS = (1.0, 4.0)
_FALLOFF_BOUNDS = (-0.5, 0.5)
# Twice as many equations as unknowns, so that a fit cannot simply pass
# through the patches it was given.
_EQUATIONS_PER_UNKNOWN = 2.0


@dataclass(frozen=True)
class Correction:
    """The fitted correction in working form. Stored as ``CameraCalibration``."""

    form: str
    matrix: np.ndarray  # (3, terms): terms to XYZ
    gamma: float
    falloff: tuple[float, float]  # fx, fy

    def linear(self, values: np.ndarray, u2: np.ndarray | float, v2: np.ndarray | float):
        """Camera values (0 to 255) to linear light, falloff removed.

        ``u2`` and ``v2`` are the squared frame positions of the values, zero
        for the frame centre.
        """
        linear = (np.clip(np.asarray(values, dtype=float), 0.0, None) / 255.0) ** self.gamma
        gain = 1.0 - self.falloff[0] * np.asarray(u2) - self.falloff[1] * np.asarray(v2)
        return linear / gain[..., None]

    def to_lab(
        self, values: np.ndarray, u2: np.ndarray | float = 0.0, v2: np.ndarray | float = 0.0
    ):
        xyz = _terms(self.linear(values, u2, v2), self.form) @ self.matrix.T
        # CIELAB is not defined below zero; noise in a black area can get there.
        return xyz_to_lab(np.clip(xyz, 1e-6, None))

    def to_calibration(self, card: str, n_patches: int, residual: float) -> CameraCalibration:
        terms = FORMS[self.form]
        extra = [self.gamma, *self.falloff] + [0.0] * (terms - 3)
        rows = [*self.matrix.tolist(), extra]
        return CameraCalibration(
            method=METHOD_PREFIX + self.form,
            matrix=tuple(tuple(float(v) for v in row) for row in rows),
            card=card,
            n_patches=n_patches,
            residual_delta_e=residual,
        )

    @classmethod
    def from_calibration(cls, calibration: CameraCalibration) -> Correction:
        form = calibration.method.removeprefix(METHOD_PREFIX)
        if not calibration.method.startswith(METHOD_PREFIX) or form not in FORMS:
            raise ValueError(f"calibration was made by {calibration.method!r}")
        rows = calibration.matrix_array()
        if rows.shape != (4, FORMS[form]):
            raise ValueError(f"calibration matrix has the wrong shape {rows.shape}")
        return cls(form, rows[:3], float(rows[3, 0]), (float(rows[3, 1]), float(rows[3, 2])))


@dataclass(frozen=True)
class PatchSample:
    """What the camera saw of one patch of the card."""

    index: int
    name: str
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in the frame
    rgb: tuple[float, float, float]  # robust mean camera value, 0 to 255
    u2: float  # mean squared frame position of the box, for the falloff
    v2: float
    saturated: bool


@dataclass(frozen=True)
class PatchResidual:
    index: int
    name: str
    nominal: Lab
    measured: Lab | None  # None: the patch was clipped and left out
    delta_e: float | None  # after the fit on all usable patches
    holdout_delta_e: float | None  # from a fit that did not see this patch


@dataclass(frozen=True)
class CalibrationReport:
    """A calibration with the residual of every patch (F11)."""

    calibration: CameraCalibration
    patches: tuple[PatchResidual, ...]
    gamma: float
    falloff: tuple[float, float]

    @property
    def mean_delta_e(self) -> float:
        return self.calibration.residual_delta_e

    @property
    def max_delta_e(self) -> float:
        return max(p.delta_e for p in self.patches if p.delta_e is not None)

    @property
    def holdout_mean_delta_e(self) -> float:
        return float(np.mean(self._holdout()))

    @property
    def holdout_median_delta_e(self) -> float:
        return float(np.median(self._holdout()))

    @property
    def holdout_max_delta_e(self) -> float:
        return float(np.max(self._holdout()))

    def _holdout(self) -> list[float]:
        return [p.holdout_delta_e for p in self.patches if p.holdout_delta_e is not None]


def check_frame(frame: np.ndarray) -> None:
    if (
        not isinstance(frame, np.ndarray)
        or frame.ndim != 3
        or frame.shape[2] != 3
        or frame.dtype != np.uint8
    ):
        raise ValueError("expected a uint8 RGB frame of shape (height, width, 3)")


def position_squares(height: int, width: int) -> tuple[np.ndarray, np.ndarray]:
    """Squared frame position of every column (u) and row (v), -1 to 1 squared."""
    u = (np.arange(width) + 0.5 - width / 2) / (width / 2)
    v = (np.arange(height) + 0.5 - height / 2) / (height / 2)
    return u**2, v**2


def patch_boxes(
    card: ReferenceCard, width: int, height: int, vision: VisionSettings
) -> list[tuple[int, int, int, int]]:
    """Inner pixel box of every patch, from the configured place of the card."""
    left, top, right, bottom = vision.card_region
    if not (0.0 <= left < right <= 1.0 and 0.0 <= top < bottom <= 1.0):
        raise ValueError("vision.card_region must be (left, top, right, bottom) within 0 to 1")
    cell_w = (right - left) * width / card.columns
    cell_h = (bottom - top) * height / card.rows
    inset = vision.patch_inset
    boxes = []
    for index in range(len(card.patches)):
        row, column = divmod(index, card.columns)
        x0 = round(left * width + (column + inset) * cell_w)
        x1 = round(left * width + (column + 1 - inset) * cell_w)
        y0 = round(top * height + (row + inset) * cell_h)
        y1 = round(top * height + (row + 1 - inset) * cell_h)
        boxes.append((x0, y0, x1, y1))
    return boxes


def sample_patches(
    frame: np.ndarray, card: ReferenceCard, vision: VisionSettings
) -> list[PatchSample]:
    """Robust mean camera value of the inner pixels of every patch.

    Raises ``ValueError`` if a patch is too small or not one flat colour,
    which is what a card at the wrong place looks like.
    """
    check_frame(frame)
    height, width = frame.shape[:2]
    u2_columns, v2_rows = position_squares(height, width)
    samples = []
    for index, (x0, y0, x1, y1) in enumerate(patch_boxes(card, width, height, vision)):
        name = card.patches[index].name
        pixels = frame[y0:y1, x0:x1].reshape(-1, 3).astype(float)
        if len(pixels) < vision.patch_min_pixels:
            raise ValueError(f"patch {index + 1} ({name}) covers only {len(pixels)} pixels")
        if pixels.std(axis=0).max() > vision.patch_max_std:
            raise ValueError(
                f"patch {index + 1} ({name}) is not one flat colour: "
                "the card is not at the configured place"
            )
        rgb = trim_mean(pixels, vision.patch_trim, axis=0)
        samples.append(
            PatchSample(
                index=index,
                name=name,
                box=(x0, y0, x1, y1),
                rgb=tuple(float(v) for v in rgb),
                u2=float(u2_columns[x0:x1].mean()),
                v2=float(v2_rows[y0:y1].mean()),
                saturated=bool(rgb.max() >= vision.saturation_level),
            )
        )
    return samples


def _terms(linear: np.ndarray, form: str) -> np.ndarray:
    if form == "linear":
        return linear
    r, g, b = linear[..., 0], linear[..., 1], linear[..., 2]
    if form == "affine":
        return np.stack([r, g, b, np.ones_like(r)], axis=-1)
    if form == "root":
        # Root polynomial: the extra terms scale with exposure like R, G, B do.
        positive = np.clip(linear, 0.0, None)
        pr, pg, pb = positive[..., 0], positive[..., 1], positive[..., 2]
        return np.stack([r, g, b, np.sqrt(pr * pg), np.sqrt(pg * pb), np.sqrt(pr * pb)], axis=-1)
    if form == "poly2":
        return np.stack([r, g, b, r * g, g * b, r * b, r * r, g * g, b * b], axis=-1)
    raise ValueError(f"unknown correction form {form!r}, expected one of {sorted(FORMS)}")


def patches_needed(form: str, falloff: bool) -> int:
    """Smallest number of usable patches a fit of this form accepts."""
    unknowns = 3 * FORMS[form] + 1 + (2 if falloff else 0)
    return int(np.ceil(_EQUATIONS_PER_UNKNOWN * unknowns / 3))


def fit_correction(
    rgb: np.ndarray,
    u2: np.ndarray,
    v2: np.ndarray,
    nominal: np.ndarray,
    form: str,
    falloff: bool,
    initial_gamma: float,
) -> Correction:
    """Least squares fit of the correction to patch values and their CIELAB."""
    if form not in FORMS:
        raise ValueError(f"unknown correction form {form!r}, expected one of {sorted(FORMS)}")
    terms = FORMS[form]

    def unpack(params: np.ndarray) -> Correction:
        fx, fy = (params[-2], params[-1]) if falloff else (0.0, 0.0)
        return Correction(form, params[: 3 * terms].reshape(3, terms), params[3 * terms], (fx, fy))

    # A linear fit to XYZ at the starting gamma is a good first guess.
    start = Correction(form, np.zeros((3, terms)), initial_gamma, (0.0, 0.0))
    solution, *_ = np.linalg.lstsq(
        _terms(start.linear(rgb, u2, v2), form), lab_to_xyz(nominal), rcond=None
    )
    first = [*solution.T.ravel(), initial_gamma] + ([0.0, 0.0] if falloff else [])
    lower = [-np.inf] * (3 * terms) + [_GAMMA_BOUNDS[0]] + ([_FALLOFF_BOUNDS[0]] * 2) * falloff
    upper = [np.inf] * (3 * terms) + [_GAMMA_BOUNDS[1]] + ([_FALLOFF_BOUNDS[1]] * 2) * falloff
    result = least_squares(
        lambda params: (unpack(params).to_lab(rgb, u2, v2) - nominal).ravel(),
        first,
        bounds=(lower, upper),
    )
    return unpack(result.x)


def _holdout_residuals(
    rgb: np.ndarray,
    u2: np.ndarray,
    v2: np.ndarray,
    nominal: np.ndarray,
    form: str,
    falloff: bool,
    initial_gamma: float,
    folds: int,
) -> np.ndarray:
    """Delta E of every patch from a fit that did not see it.

    The patches are dealt into ``folds`` groups, each group is left out once.
    The split is fixed, so that the same frame gives the same numbers.
    """
    count = len(rgb)
    order = np.random.default_rng(0).permutation(count)
    residual = np.full(count, np.nan)
    for held in np.array_split(order, min(folds, count)):
        used = np.ones(count, dtype=bool)
        used[held] = False
        if used.sum() < patches_needed(form, falloff):
            continue
        correction = fit_correction(
            rgb[used], u2[used], v2[used], nominal[used], form, falloff, initial_gamma
        )
        residual[held] = delta_e_2000_many(
            correction.to_lab(rgb[held], u2[held], v2[held]), nominal[held]
        )
    return residual


def calibrate(
    frame: np.ndarray,
    card: ReferenceCard,
    vision: VisionSettings,
    *,
    form: str | None = None,
    falloff: bool | None = None,
    holdout: bool = True,
    check_residual: bool = True,
) -> CalibrationReport:
    """Calibration from one frame of the card, with the residual per patch.

    ``form`` and ``falloff`` default to the configured ones. Raises
    ``ValueError`` if the card cannot be evaluated.
    """
    form = vision.correction if form is None else form
    falloff = vision.correct_falloff if falloff is None else falloff
    samples = sample_patches(frame, card, vision)
    usable = [s for s in samples if not s.saturated]
    needed = patches_needed(form, falloff)
    if len(usable) < needed:
        raise ValueError(
            f"only {len(usable)} usable patches, the {form!r} correction needs {needed}"
        )

    rgb = np.array([s.rgb for s in usable])
    u2 = np.array([s.u2 for s in usable])
    v2 = np.array([s.v2 for s in usable])
    nominal = card.labs()[[s.index for s in usable]]
    correction = fit_correction(rgb, u2, v2, nominal, form, falloff, vision.initial_gamma)
    measured = correction.to_lab(rgb, u2, v2)
    residual = delta_e_2000_many(measured, nominal)
    mean = float(residual.mean())
    if check_residual and mean > vision.max_calibration_delta_e:
        raise ValueError(
            f"mean residual Delta E {mean:.1f} is above {vision.max_calibration_delta_e:.1f}: "
            "this is not the reference card at the configured place"
        )
    held = (
        _holdout_residuals(
            rgb, u2, v2, nominal, form, falloff, vision.initial_gamma, vision.holdout_folds
        )
        if holdout
        else np.full(len(usable), np.nan)
    )

    by_index = {s.index: i for i, s in enumerate(usable)}
    patches = []
    for sample in samples:
        i = by_index.get(sample.index)
        patches.append(
            PatchResidual(
                index=sample.index,
                name=sample.name,
                nominal=card.patches[sample.index].lab,
                measured=None if i is None else Lab.from_array(measured[i]),
                delta_e=None if i is None else float(residual[i]),
                holdout_delta_e=None if i is None or np.isnan(held[i]) else float(held[i]),
            )
        )
    return CalibrationReport(
        calibration=correction.to_calibration(card.name, len(usable), mean),
        patches=tuple(patches),
        gamma=correction.gamma,
        falloff=correction.falloff,
    )


@dataclass(frozen=True)
class FormResult:
    form: str
    falloff: bool
    fit_mean_delta_e: float
    holdout_mean_delta_e: float
    holdout_median_delta_e: float
    holdout_max_delta_e: float


def compare_forms(
    frame: np.ndarray, card: ReferenceCard, vision: VisionSettings
) -> list[FormResult]:
    """Every correction form on the same frame, best held-out residual first.

    This is the measurement behind the choice of ``vision.correction``. It is
    to be repeated with a frame of the real card once the device is built.
    """
    usable = sum(not s.saturated for s in sample_patches(frame, card, vision))
    results = []
    for form in FORMS:
        for falloff in (False, True):
            # Each held-out group must still leave enough patches for the fit.
            if usable - int(np.ceil(usable / vision.holdout_folds)) < patches_needed(form, falloff):
                continue
            report = calibrate(
                frame, card, vision, form=form, falloff=falloff, check_residual=False
            )
            results.append(
                FormResult(
                    form=form,
                    falloff=falloff,
                    fit_mean_delta_e=report.mean_delta_e,
                    holdout_mean_delta_e=report.holdout_mean_delta_e,
                    holdout_median_delta_e=report.holdout_median_delta_e,
                    holdout_max_delta_e=report.holdout_max_delta_e,
                )
            )
    return sorted(results, key=lambda r: r.holdout_mean_delta_e)
