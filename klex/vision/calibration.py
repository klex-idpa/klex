"""Camera calibration against reference colours (F11).

Two ways lead to the mean camera value of every reference patch: one frame of
a card with a grid of patches (``calibrate``), or one frame per patch, each
patch laid at the place where objects go (``PatchCalibrator``). A least
squares fit then finds the correction from camera values to CIELAB:

1. undo the transfer curve: ``linear = (value / 255) ** gamma``
2. undo the loss of light towards the frame edges:
   ``linear / (1 - fx * u**2 - fy * v**2)``, with u and v running from -1 to 1
   across the frame
3. expand to the terms of the chosen form (plain R, G, B for "linear")
4. a matrix takes the terms to XYZ, and XYZ converts to CIELAB

The matrix and gamma are fitted together, with the residual measured in
CIELAB, because that is the scale every later step of kleX judges colours on.
The two falloff factors are fitted along with them when the patches lie at
different places (card). Single patches all lie at one place, which says
nothing about the falloff; there it comes from a frame of the empty floor or
of a white sheet, or stays zero.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Sequence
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
# Smallest ratio between the weakest and the strongest direction of the patch
# colours in linear RGB. Below it the patches are close to one line (greys
# only, say), and the matrix would be a guess in every other direction.
_MIN_COLOUR_SPREAD = 0.03

REASONS = (
    "not_flat",
    "too_small",
    "too_few_patches",
    "residual_too_high",
    "bad_frame",
    "no_layout",
)


class CalibrationError(ValueError):
    """A calibration that cannot be computed, with the cause for the caller.

    ``reason`` is one of ``REASONS``. ``patch`` is the number of the patch at
    fault, counted from 1, or None if no single patch is to blame.
    """

    def __init__(self, message: str, reason: str, patch: int | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.patch = patch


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
    """A calibration with the residual of every patch (F11).

    The held-out values are None if there were too few patches to leave any
    out.
    """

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
    def holdout_mean_delta_e(self) -> float | None:
        held = self._holdout()
        return float(np.mean(held)) if held else None

    @property
    def holdout_median_delta_e(self) -> float | None:
        held = self._holdout()
        return float(np.median(held)) if held else None

    @property
    def holdout_max_delta_e(self) -> float | None:
        held = self._holdout()
        return float(np.max(held)) if held else None

    def _holdout(self) -> list[float]:
        return [p.holdout_delta_e for p in self.patches if p.holdout_delta_e is not None]


def check_frame(frame: np.ndarray) -> None:
    if (
        not isinstance(frame, np.ndarray)
        or frame.ndim != 3
        or frame.shape[2] != 3
        or frame.dtype != np.uint8
    ):
        raise CalibrationError(
            "expected a uint8 RGB frame of shape (height, width, 3)", "bad_frame"
        )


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


def patch_box(width: int, height: int, vision: VisionSettings) -> tuple[int, int, int, int]:
    """Pixel box of the place where a single patch lies (``vision.patch_region``)."""
    left, top, right, bottom = vision.patch_region
    return (round(left * width), round(top * height), round(right * width), round(bottom * height))


def _sample_box(
    frame: np.ndarray,
    box: tuple[int, int, int, int],
    index: int,
    name: str,
    vision: VisionSettings,
    misplaced: str,
) -> PatchSample:
    """Robust mean of one box. ``misplaced`` says what a patch that is not flat means."""
    x0, y0, x1, y1 = box
    height, width = frame.shape[:2]
    u2_columns, v2_rows = position_squares(height, width)
    pixels = frame[y0:y1, x0:x1].reshape(-1, 3).astype(float)
    if len(pixels) < vision.patch_min_pixels:
        raise CalibrationError(
            f"patch {index + 1} ({name}) covers only {len(pixels)} pixels", "too_small", index + 1
        )
    if pixels.std(axis=0).max() > vision.patch_max_std:
        raise CalibrationError(
            f"patch {index + 1} ({name}) is not one flat colour: {misplaced}",
            "not_flat",
            index + 1,
        )
    rgb = trim_mean(pixels, vision.patch_trim, axis=0)
    return PatchSample(
        index=index,
        name=name,
        box=box,
        rgb=tuple(float(v) for v in rgb),
        u2=float(u2_columns[x0:x1].mean()),
        v2=float(v2_rows[y0:y1].mean()),
        saturated=bool(rgb.max() >= vision.saturation_level),
    )


def sample_patches(
    frame: np.ndarray, card: ReferenceCard, vision: VisionSettings
) -> list[PatchSample]:
    """Robust mean camera value of the inner pixels of every patch of a card.

    Raises ``CalibrationError`` if a patch is too small or not one flat
    colour, which is what a card at the wrong place looks like, and if the
    reference is a plain list of patches.
    """
    if card.is_list:
        # A list would pass as a card of one row, and every "patch" would be
        # read from a place where nothing is known to lie.
        raise CalibrationError(
            f"reference {card.name!r} is a plain list of patches and has no layout: "
            "one frame cannot show it, use the calibration from single patches",
            "no_layout",
        )
    check_frame(frame)
    height, width = frame.shape[:2]
    return [
        _sample_box(
            frame,
            box,
            index,
            card.patches[index].name,
            vision,
            "the card is not at the configured place",
        )
        for index, box in enumerate(patch_boxes(card, width, height, vision))
    ]


def sample_patch(
    frame: np.ndarray, vision: VisionSettings, name: str = "", index: int = 0
) -> PatchSample:
    """Robust mean camera value of a single patch at ``vision.patch_region``."""
    check_frame(frame)
    height, width = frame.shape[:2]
    return _sample_box(
        frame,
        patch_box(width, height, vision),
        index,
        name,
        vision,
        "the patch does not cover the configured place",
    )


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
    """Smallest number of usable patches a fit of this form accepts.

    ``falloff`` says whether the two falloff factors are fitted from the
    patches too, as with a card.
    """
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
    fixed_falloff: tuple[float, float] = (0.0, 0.0),
) -> Correction:
    """Least squares fit of the correction to patch values and their CIELAB.

    With ``falloff`` the two falloff factors are fitted too. Without it they
    are held at ``fixed_falloff``.
    """
    if form not in FORMS:
        raise ValueError(f"unknown correction form {form!r}, expected one of {sorted(FORMS)}")
    terms = FORMS[form]

    def unpack(params: np.ndarray) -> Correction:
        fx, fy = (params[-2], params[-1]) if falloff else fixed_falloff
        return Correction(form, params[: 3 * terms].reshape(3, terms), params[3 * terms], (fx, fy))

    # A linear fit to XYZ at the starting gamma is a good first guess.
    start_falloff = (0.0, 0.0) if falloff else fixed_falloff
    start = Correction(form, np.zeros((3, terms)), initial_gamma, start_falloff)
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
    fixed_falloff: tuple[float, float],
    folds: int,
) -> np.ndarray:
    """Delta E of every patch from a fit that did not see it.

    The patches are dealt into ``folds`` groups, each group is left out once.
    The split is fixed, so that the same captures give the same numbers.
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
            rgb[used],
            u2[used],
            v2[used],
            nominal[used],
            form,
            falloff,
            initial_gamma,
            fixed_falloff,
        )
        residual[held] = delta_e_2000_many(
            correction.to_lab(rgb[held], u2[held], v2[held]), nominal[held]
        )
    return residual


def _report(
    samples: Sequence[PatchSample],
    nominals: Sequence[Lab],
    reference: str,
    vision: VisionSettings,
    *,
    form: str,
    falloff: bool,
    fixed_falloff: tuple[float, float],
    holdout: bool,
    check_residual: bool,
    mismatch: str,
) -> CalibrationReport:
    """The fit and its residuals from patch samples, however they were taken."""
    usable = [i for i, sample in enumerate(samples) if not sample.saturated]
    needed = patches_needed(form, falloff)
    if len(usable) < needed:
        raise CalibrationError(
            f"only {len(usable)} usable patches, the {form!r} correction needs {needed}",
            "too_few_patches",
        )
    rgb = np.array([samples[i].rgb for i in usable])
    u2 = np.array([samples[i].u2 for i in usable])
    v2 = np.array([samples[i].v2 for i in usable])
    nominal = np.array([nominals[i].as_tuple() for i in usable], dtype=float)

    correction = fit_correction(
        rgb, u2, v2, nominal, form, falloff, vision.initial_gamma, fixed_falloff
    )
    measured = correction.to_lab(rgb, u2, v2)
    residual = delta_e_2000_many(measured, nominal)
    mean = float(residual.mean())
    if check_residual and mean > vision.max_calibration_delta_e:
        raise CalibrationError(
            f"mean residual Delta E {mean:.1f} is above {vision.max_calibration_delta_e:.1f}: "
            + mismatch,
            "residual_too_high",
        )
    # Checked after the residual: patches on one line (greys only, say) fit
    # well and still leave the matrix a guess in every other direction.
    spread = np.linalg.svd((rgb / 255.0) ** vision.initial_gamma, compute_uv=False)
    if spread[-1] < _MIN_COLOUR_SPREAD * spread[0]:
        raise CalibrationError(
            "the usable patches are too alike: they must spread over the colour space",
            "too_few_patches",
        )

    held = (
        _holdout_residuals(
            rgb,
            u2,
            v2,
            nominal,
            form,
            falloff,
            vision.initial_gamma,
            fixed_falloff,
            vision.holdout_folds,
        )
        if holdout
        else np.full(len(usable), np.nan)
    )

    position = {index: i for i, index in enumerate(usable)}
    patches = []
    for index, sample in enumerate(samples):
        i = position.get(index)
        patches.append(
            PatchResidual(
                index=index,
                name=sample.name,
                nominal=nominals[index],
                measured=None if i is None else Lab.from_array(measured[i]),
                delta_e=None if i is None else float(residual[i]),
                holdout_delta_e=None if i is None or np.isnan(held[i]) else float(held[i]),
            )
        )
    return CalibrationReport(
        calibration=correction.to_calibration(reference, len(usable), mean),
        patches=tuple(patches),
        gamma=correction.gamma,
        falloff=correction.falloff,
    )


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
    ``CalibrationError`` if the card cannot be evaluated.
    """
    return _report(
        sample_patches(frame, card, vision),
        [patch.lab for patch in card.patches],
        card.name,
        vision,
        form=vision.correction if form is None else form,
        falloff=vision.correct_falloff if falloff is None else falloff,
        fixed_falloff=(0.0, 0.0),
        holdout=holdout,
        check_residual=check_residual,
        mismatch="this is not the reference card at the configured place",
    )


@dataclass(frozen=True)
class FormResult:
    form: str
    falloff: bool  # card: fitted from the patches; single patches: taken from the flat frame
    fit_mean_delta_e: float
    holdout_mean_delta_e: float
    holdout_median_delta_e: float
    holdout_max_delta_e: float


def _form_result(form: str, falloff: bool, report: CalibrationReport) -> FormResult:
    return FormResult(
        form=form,
        falloff=falloff,
        fit_mean_delta_e=report.mean_delta_e,
        holdout_mean_delta_e=report.holdout_mean_delta_e,
        holdout_median_delta_e=report.holdout_median_delta_e,
        holdout_max_delta_e=report.holdout_max_delta_e,
    )


def _enough_for_holdout(usable: int, form: str, falloff: bool, folds: int) -> bool:
    """Each held-out group must still leave enough patches for the fit."""
    return usable - int(np.ceil(usable / folds)) >= patches_needed(form, falloff)


def compare_forms(
    frame: np.ndarray, card: ReferenceCard, vision: VisionSettings
) -> list[FormResult]:
    """Every correction form on the same frame, best held-out residual first.

    This is the measurement behind the choice of ``vision.correction``. It is
    to be repeated with the real reference once the device is built.
    """
    usable = sum(not s.saturated for s in sample_patches(frame, card, vision))
    results = []
    for form in FORMS:
        for falloff in (False, True):
            if not _enough_for_holdout(usable, form, falloff, vision.holdout_folds):
                continue
            report = calibrate(
                frame, card, vision, form=form, falloff=falloff, check_residual=False
            )
            results.append(_form_result(form, falloff, report))
    return sorted(results, key=lambda r: r.holdout_mean_delta_e)


# Single patches ---------------------------------------------------------------


@dataclass(frozen=True)
class FlatField:
    """Brightness of a frame that shows one flat surface, block by block."""

    rgb: np.ndarray  # (blocks, 3) robust mean camera values
    u2: np.ndarray  # (blocks,)
    v2: np.ndarray

    def falloff(self, gamma: float) -> tuple[tuple[float, float], float]:
        """The falloff factors (fx, fy) and the largest relative misfit.

        Brightness in linear light is fitted with ``c * (1 - fx u² - fy v²)``.
        The misfit tells whether the surface really was flat and evenly lit
        apart from that.
        """
        light = ((self.rgb / 255.0) ** gamma).mean(axis=1)
        design = np.stack([np.ones_like(self.u2), self.u2, self.v2], axis=1)
        (centre, du, dv), *_ = np.linalg.lstsq(design, light, rcond=None)
        misfit = float(np.abs(design @ np.array([centre, du, dv]) - light).max() / centre)
        return (float(-du / centre), float(-dv / centre)), misfit


def sample_flat(frame: np.ndarray, vision: VisionSettings) -> FlatField:
    """Evaluate a frame of the empty floor or of a white sheet.

    Raises ``CalibrationError`` if the frame is burnt out or does not show
    one flat surface (something still lies in the box).
    """
    check_frame(frame)
    height, width = frame.shape[:2]
    columns, rows = vision.flat_grid
    if width < columns or height < rows:
        raise CalibrationError("the flat frame is smaller than the flat grid", "too_small")
    u2_columns, v2_rows = position_squares(height, width)
    xs = np.linspace(0, width, columns + 1).round().astype(int)
    ys = np.linspace(0, height, rows + 1).round().astype(int)
    rgb, u2, v2 = [], [], []
    for y0, y1 in itertools.pairwise(ys):
        for x0, x1 in itertools.pairwise(xs):
            mean = trim_mean(
                frame[y0:y1, x0:x1].reshape(-1, 3).astype(float), vision.patch_trim, axis=0
            )
            if mean.max() < vision.saturation_level:
                rgb.append(mean)
                u2.append(u2_columns[x0:x1].mean())
                v2.append(v2_rows[y0:y1].mean())
    if len(rgb) < columns * rows / 2:
        raise CalibrationError("the flat frame is overexposed", "bad_frame")
    flat = FlatField(np.array(rgb), np.array(u2), np.array(v2))
    # The check hardly depends on gamma, so the starting value will do here;
    # the factors themselves are computed later with the fitted gamma.
    (fx, fy), misfit = flat.falloff(vision.initial_gamma)
    if (
        misfit > vision.flat_max_deviation
        or not _FALLOFF_BOUNDS[0] <= fx <= _FALLOFF_BOUNDS[1]
        or not _FALLOFF_BOUNDS[0] <= fy <= _FALLOFF_BOUNDS[1]
    ):
        raise CalibrationError(
            "the flat frame is not one flat colour: the box is not empty or unevenly lit",
            "not_flat",
        )
    return flat


@dataclass(frozen=True)
class PatchCapture:
    """One frame of a single reference patch with its known colour."""

    frame: np.ndarray
    lab: Lab
    name: str = ""


class PatchCalibrator:
    """Builds a camera calibration from single patches, one frame each.

    The patches come from a colour fan, for example: every strip is laid at
    the place where objects go (``vision.patch_region``) and captured. Frames
    are evaluated at once and not kept, so an unusable capture is refused
    while the patch still lies in the box.

    Usage: ``set_flat`` (optional, any time), ``add_patch`` for every patch,
    ``finish``.
    """

    def __init__(self, vision: VisionSettings, reference: str) -> None:
        self._vision = vision
        self.reference = reference
        self._flat: FlatField | None = None
        self._patches: dict[str, tuple[PatchSample, Lab]] = {}

    def set_flat(self, frame: np.ndarray) -> None:
        """Take the light falloff from a frame of the empty floor or a white sheet.

        All patches lie at one place, so they cannot show how the light falls
        off towards the edges. Without this frame the falloff stays zero:
        colours are right at the patch place and drift towards the edges.
        """
        self._flat = sample_flat(frame, self._vision)

    @property
    def has_flat(self) -> bool:
        return self._flat is not None

    def add_patch(self, frame: np.ndarray, name: str, lab: Lab) -> PatchSample:
        """Evaluate the frame of one patch. A patch added again is replaced.

        Raises ``CalibrationError`` if the patch does not cover its place or
        the frame is unusable; nothing is added then. A burnt-out patch is
        kept, marked ``saturated`` and left out of the fit.
        """
        number = list(self._patches).index(name) if name in self._patches else len(self._patches)
        sample = sample_patch(frame, self._vision, name, number)
        self._patches[name] = (sample, lab)
        return sample

    def remove_patch(self, name: str) -> None:
        self._patches.pop(name, None)

    @property
    def samples(self) -> tuple[PatchSample, ...]:
        """The patches so far, numbered in the order they were first added."""
        return tuple(
            PatchSample(i, s.name, s.box, s.rgb, s.u2, s.v2, s.saturated)
            for i, (s, _) in enumerate(self._patches.values())
        )

    @property
    def usable(self) -> int:
        return sum(not sample.saturated for sample, _ in self._patches.values())

    @property
    def needed(self) -> int:
        """Smallest number of usable patches ``finish`` accepts."""
        return patches_needed(self._vision.correction, False)

    @property
    def can_finish(self) -> bool:
        return self.usable >= self.needed

    def _fixed_falloff(self, form: str, with_flat: bool) -> tuple[float, float]:
        if self._flat is None or not with_flat:
            return (0.0, 0.0)
        # Where the patches lie the falloff is one constant factor, which the
        # matrix takes up. Gamma therefore does not depend on the falloff and
        # can be fitted first, to bring the flat frame to linear light.
        samples = [s for s in self.samples if not s.saturated]
        nominal = np.array(
            [lab.as_tuple() for s, lab in self._patches.values() if not s.saturated], dtype=float
        )
        first = fit_correction(
            np.array([s.rgb for s in samples]),
            np.array([s.u2 for s in samples]),
            np.array([s.v2 for s in samples]),
            nominal,
            form,
            False,
            self._vision.initial_gamma,
        )
        return self._flat.falloff(first.gamma)[0]

    def _calibrate(
        self, form: str, with_flat: bool, holdout: bool, check_residual: bool
    ) -> CalibrationReport:
        if self.usable < patches_needed(form, False):
            raise CalibrationError(
                f"only {self.usable} usable patches, "
                f"the {form!r} correction needs {patches_needed(form, False)}",
                "too_few_patches",
            )
        return _report(
            self.samples,
            [lab for _, lab in self._patches.values()],
            self.reference,
            self._vision,
            form=form,
            falloff=False,
            fixed_falloff=self._fixed_falloff(form, with_flat),
            holdout=holdout,
            check_residual=check_residual,
            mismatch="the captures do not match the reference values",
        )

    def finish(self, holdout: bool = True) -> CalibrationReport:
        """The calibration from all patches so far, with the residual per patch.

        Raises ``CalibrationError`` with too few usable patches, patches that
        do not spread over the colour space, or a residual that is too high.
        The calibrator stays usable: add or replace patches and finish again.
        """
        vision = self._vision
        return self._calibrate(vision.correction, vision.correct_falloff, holdout, True)

    def compare_forms(self) -> list[FormResult]:
        """Every correction form on the patches so far, best held-out residual first."""
        results = []
        for form in FORMS:
            if _enough_for_holdout(self.usable, form, False, self._vision.holdout_folds):
                report = self._calibrate(form, True, True, False)
                results.append(_form_result(form, self.has_flat, report))
        return sorted(results, key=lambda r: r.holdout_mean_delta_e)


def calibrate_patches(
    captures: Iterable[PatchCapture],
    vision: VisionSettings,
    reference: str,
    flat: np.ndarray | None = None,
    holdout: bool = True,
) -> CalibrationReport:
    """Calibration from a list of single-patch captures, in one call.

    ``flat`` is an optional frame of the empty floor or a white sheet for the
    light falloff. Patches without a name are named by their number.
    """
    calibrator = PatchCalibrator(vision, reference)
    if flat is not None:
        calibrator.set_flat(flat)
    for number, capture in enumerate(captures, start=1):
        calibrator.add_patch(capture.frame, capture.name or f"patch {number}", capture.lab)
    return calibrator.finish(holdout=holdout)
