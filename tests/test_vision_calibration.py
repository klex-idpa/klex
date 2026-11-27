"""F11: camera calibration against the reference card."""

from __future__ import annotations

import numpy as np
import pytest

from klex.api.db import CalibrationKind, Database
from klex.color import Lab, default_card
from klex.color.lab import delta_e_2000_many, lab_to_linear_srgb
from klex.config import ConfigError
from klex.hal.sim import CardScene, ObjectScene
from klex.hal.sim.bench import calibrate_camera
from klex.vision import CameraCalibration, create_vision
from klex.vision.calibration import Correction, patch_boxes, patches_needed, sample_patches


@pytest.fixture
def card():
    return default_card()


@pytest.fixture
def card_frame(hw, card):
    hw.world.scene = CardScene(card)
    return hw.camera.capture()


def _in_gamut(card):
    """Patches the simulated camera can show: it clips colours outside sRGB."""
    linear = lab_to_linear_srgb(card.labs())
    return (linear.min(axis=1) >= 0.0) & (linear.max(axis=1) <= 1.0)


def test_calibration_is_plain_data_with_a_small_residual(hw, settings, card, card_frame):
    vision = create_vision(settings)
    calibration = vision.calibrate(card_frame, card)
    assert calibration.method == "klex-rgb-xyz-linear"
    assert calibration.card == card.name and calibration.n_patches == 24
    assert calibration.residual_delta_e < 1.0
    assert CameraCalibration.from_dict(calibration.to_dict()) == calibration

    # F53: it goes through the database unchanged and stays usable.
    db = Database(":memory:")
    db.save_calibration(CalibrationKind.CAMERA, calibration.to_dict(), at=hw.clock.wall())
    stored = CameraCalibration.from_dict(db.latest_calibration(CalibrationKind.CAMERA).data)
    pixels = card_frame[10:12, 10:12]
    assert np.array_equal(vision.to_lab(pixels, stored), vision.to_lab(pixels, calibration))


def test_residual_on_held_out_patches_is_small(settings, card, card_frame):
    report = create_vision(settings).calibration_report(card_frame, card)
    assert len(report.patches) == 24
    assert all(p.delta_e is not None and p.holdout_delta_e is not None for p in report.patches)
    assert report.mean_delta_e == pytest.approx(np.mean([p.delta_e for p in report.patches]))

    assert report.holdout_mean_delta_e < 1.0
    held = np.array([p.holdout_delta_e for p in report.patches])
    # The simulated camera cannot show the one patch outside sRGB, so that
    # patch keeps a residual no correction can remove.
    assert held[_in_gamut(card)].max() < 2.0
    assert report.holdout_max_delta_e < 5.0

    # The fit recovers what the simulated camera does to the picture.
    assert report.gamma == pytest.approx(2.2, abs=0.15)
    assert all(0.03 < f < 0.12 for f in report.falloff)


def test_calibration_holds_on_a_new_frame_of_the_card(hw, settings, card, card_frame):
    vision = create_vision(settings)
    calibration = vision.calibrate(card_frame, card)
    measured = vision.patch_colours(hw.camera.capture(), card, calibration)
    residual = delta_e_2000_many(measured, card.labs())
    assert residual.mean() < 1.0
    assert residual[_in_gamut(card)].max() < 2.0


def test_calibration_is_repeatable(hw, settings, card):
    vision = create_vision(settings)
    first = calibrate_camera(hw, vision, card)
    second = calibrate_camera(hw, vision, card)
    assert first != second  # two frames, two noise patterns
    grey = np.full((1, 3), 128, dtype=np.uint8)
    assert delta_e_2000_many(vision.to_lab(grey, first), vision.to_lab(grey, second)) < 0.5


def test_the_chosen_form_is_justified_by_held_out_patches(settings, card, card_frame):
    results = create_vision(settings).compare_forms(card_frame, card)
    assert {r.form for r in results} == {"linear", "affine", "root", "poly2"}
    by_key = {(r.form, r.falloff): r for r in results}
    chosen = by_key[(settings.vision.correction, settings.vision.correct_falloff)]
    best = results[0]
    # No other form is better by more than noise, and the falloff term pays.
    assert chosen.holdout_mean_delta_e < best.holdout_mean_delta_e + 0.1
    assert chosen.holdout_mean_delta_e < by_key[("linear", False)].holdout_mean_delta_e
    # More terms fit the given patches better and unseen patches worse.
    assert by_key[("poly2", True)].fit_mean_delta_e < chosen.fit_mean_delta_e + 0.1
    assert by_key[("poly2", True)].holdout_mean_delta_e > chosen.holdout_mean_delta_e


def test_to_lab_keeps_the_shape_and_corrects_the_camera(hw, settings, card, card_frame):
    vision = create_vision(settings)
    calibration = vision.calibrate(card_frame, card)
    red = Lab.from_hex("#c0392b")
    hw.world.scene = ObjectScene(((red, 1.0),), coverage=0.3)
    frame = hw.camera.capture()
    height, width = frame.shape[:2]

    lab = vision.to_lab(frame, calibration)
    assert lab.shape == frame.shape
    centre = frame[height // 2, width // 2]
    assert vision.to_lab(centre, calibration).shape == (3,)
    assert Lab.from_array(vision.to_lab(centre, calibration)).delta_e(red) < 2.5
    # Without calibration the same pixel is further off: F11 is needed.
    assert Lab.from_srgb8(centre).delta_e(red) > 4.0

    # The whole-frame conversion also removes the falloff: the floor keeps its
    # lightness from the centre to the corner, where no card patch reaches.
    hw.world.scene = ObjectScene()
    empty = hw.camera.capture()

    def centre_to_corner(lab):
        return abs(lab[:8, :8, 0].mean() - lab[60:68, 92:100, 0].mean())

    assert centre_to_corner(vision.to_lab(empty, calibration)) > 3.0
    assert centre_to_corner(vision.frame_to_lab(empty, calibration)) < 1.5

    with pytest.raises(ValueError):
        vision.to_lab(frame.astype(float), calibration)
    with pytest.raises(ValueError):
        vision.to_lab(frame, CameraCalibration("placeholder-linear-xyz", ((1.0,),), "x", 1, 0.0))


def test_patch_positions_follow_the_configured_card_region(settings, card):
    full = patch_boxes(card, 600, 400, settings.vision)
    assert full[0] == (25, 25, 75, 75) and len(full) == 24
    region = settings.with_overrides({"vision": {"card_region": [0.5, 0.5, 1.0, 1.0]}})
    assert patch_boxes(card, 600, 400, region.vision)[0] == (312, 212, 338, 238)
    for name in ("card_region", "patch_region"):
        with pytest.raises(ConfigError):
            settings.with_overrides({"vision": {name: [0.5, 0.0, 0.2, 1.0]}})


def test_card_in_a_part_of_the_frame(settings, card, card_frame):
    height, width = card_frame.shape[:2]
    frame = np.full((height * 2, width * 2, 3), 230, dtype=np.uint8)
    frame[height // 2 : height // 2 + height, width // 2 : width // 2 + width] = card_frame
    placed = settings.with_overrides({"vision": {"card_region": [0.25, 0.25, 0.75, 0.75]}})
    assert create_vision(placed).calibrate(frame, card).residual_delta_e < 1.0
    # With the wrong region the patches straddle borders: refused.
    with pytest.raises(ValueError, match="not one flat colour"):
        create_vision(settings).calibrate(frame, card)


def test_robust_mean_ignores_dust_and_glare(settings, card, card_frame):
    clean = sample_patches(card_frame, card, settings.vision)[5]
    dirty = card_frame.copy()
    x0, y0, _, y1 = clean.box
    dirty[y0, x0 : x0 + 3] = 255  # glare
    dirty[y1 - 1, x0 : x0 + 3] = 0  # dust
    loose = settings.with_overrides({"vision": {"patch_max_std": 100.0}})
    spoiled = sample_patches(dirty, card, loose.vision)[5]
    assert np.allclose(spoiled.rgb, clean.rgb, atol=0.5)


def test_frames_that_are_not_the_card_are_refused(hw, settings, card, card_frame):
    vision = create_vision(settings)
    with pytest.raises(ValueError):
        vision.calibrate(card_frame[:, :, 0], card)
    with pytest.raises(ValueError):
        vision.calibrate(card_frame.astype(float), card)
    with pytest.raises(ValueError, match="covers only"):
        vision.calibrate(card_frame[:12, :18], card)

    # The empty box is flat everywhere but has none of the card's colours.
    hw.world.scene = ObjectScene()
    with pytest.raises(ValueError, match="not the reference card"):
        vision.calibrate(hw.camera.capture(), card)

    # The card turned by 180 degrees: every patch is flat, the colours are wrong.
    with pytest.raises(ValueError, match="not the reference card"):
        vision.calibrate(np.ascontiguousarray(card_frame[::-1, ::-1]), card)


def test_clipped_patches_are_left_out(settings, card, card_frame):
    vision = create_vision(settings)
    frame = card_frame.copy()
    x0, y0, x1, y1 = card.cell_box(18, frame.shape[1], frame.shape[0], inset=0.0)
    frame[y0:y1, x0:x1] = 255  # the white patch burnt out
    report = vision.calibration_report(frame, card)
    assert report.calibration.n_patches == 23
    assert report.patches[18].measured is None and report.patches[18].delta_e is None
    assert report.mean_delta_e < 1.0

    overexposed = np.full_like(card_frame, 255)
    with pytest.raises(ValueError, match="usable patches"):
        vision.calibrate(overexposed, card)
    assert patches_needed("linear", True) == 8


def test_stored_layout_round_trips(settings, card, card_frame):
    calibration = create_vision(settings).calibrate(card_frame, card)
    correction = Correction.from_calibration(calibration)
    assert correction.matrix.shape == (3, 3)
    again = correction.to_calibration(card.name, 24, calibration.residual_delta_e)
    assert again == calibration
