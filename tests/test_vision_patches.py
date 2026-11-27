"""F11 with single patches: one frame per colour of a fan, all at one place."""

from __future__ import annotations

import numpy as np
import pytest

from klex.color import Lab, default_card
from klex.color.lab import lab_to_linear_srgb
from klex.color.reference import ReferenceCard
from klex.control import texts
from klex.hal.sim import CardScene, ObjectScene
from klex.vision import CameraCalibration, create_vision
from klex.vision.calibration import REASONS, CalibrationError, PatchCapture
from klex.vision.repeatability import measure_repeatability

REFERENCE = "RAL K7 (Test)"
RED, BLUE, YELLOW = Lab.from_hex("#c0392b"), Lab.from_hex("#2980b9"), Lab.from_hex("#f1c40f")


def _in_gamut(lab: Lab) -> bool:
    linear = lab_to_linear_srgb(lab.as_array())
    return bool(linear.min() >= 0.0 and linear.max() <= 1.0)


@pytest.fixture
def patches():
    """A list of named colours, as a colour fan gives them. No grid."""
    return [(p.name, p.lab) for p in default_card().patches]


@pytest.fixture
def vision(settings):
    return create_vision(settings)


@pytest.fixture
def shoot(hw):
    """Lay one flat patch at the place where objects go and capture it."""

    def capture(lab: Lab | None, coverage: float = 0.3) -> np.ndarray:
        colours = () if lab is None else ((lab, 1.0),)
        hw.world.scene = ObjectScene(colours, coverage=coverage)
        return hw.camera.capture()

    return capture


@pytest.fixture
def calibrator(vision, shoot, patches):
    """All patches captured, with the frame of the empty floor."""
    calibrator = vision.start_patch_calibration(REFERENCE)
    calibrator.set_flat(shoot(None))
    for name, lab in patches:
        calibrator.add_patch(shoot(lab), name, lab)
    return calibrator


def test_calibration_from_single_patches(vision, shoot, calibrator, patches):
    report = calibrator.finish()
    calibration = report.calibration
    assert calibration.method == "klex-rgb-xyz-linear"
    assert calibration.card == REFERENCE and calibration.n_patches == len(patches)
    assert calibration.residual_delta_e < 1.0
    assert CameraCalibration.from_dict(calibration.to_dict()) == calibration

    # Residual per patch, also from fits that did not see the patch.
    assert [p.name for p in report.patches] == [name for name, _ in patches]
    assert all(p.delta_e is not None and p.holdout_delta_e is not None for p in report.patches)
    assert report.holdout_mean_delta_e < 1.0
    held = [p.holdout_delta_e for p in report.patches if _in_gamut(p.nominal)]
    assert max(held) < 2.0

    # Colours that were never part of the calibration.
    for lab in (RED, BLUE, YELLOW, Lab(55.0, 0.0, 0.0), Lab(70.0, -30.0, 30.0)):
        assert vision.patch_colour(shoot(lab), calibration).delta_e(lab) < 2.0


def test_falloff_comes_from_the_flat_frame_or_stays_zero(vision, shoot, patches):
    plain = vision.start_patch_calibration(REFERENCE)
    for name, lab in patches:
        plain.add_patch(shoot(lab), name, lab)
    assert not plain.has_flat
    without = plain.finish()
    # One place says nothing about the falloff, so nothing is made up.
    assert without.falloff == (0.0, 0.0)

    empty = shoot(None)
    plain.set_flat(empty)
    assert plain.has_flat
    with_flat = plain.finish()
    assert all(0.03 < f < 0.12 for f in with_flat.falloff)
    # The flat frame changes nothing at the place of the patches ...
    assert with_flat.gamma == pytest.approx(without.gamma, abs=1e-3)
    frame = shoot(RED)
    a = vision.patch_colour(frame, with_flat.calibration)
    assert a.delta_e(vision.patch_colour(frame, without.calibration)) < 0.2

    # ... and evens out the floor from the centre to the corner.
    def centre_to_corner(calibration):
        lab = vision.frame_to_lab(empty, calibration)
        return abs(lab[:8, :8, 0].mean() - lab[60:68, 92:100, 0].mean())

    assert centre_to_corner(without.calibration) > 3.0
    assert centre_to_corner(with_flat.calibration) < 0.5

    # With the falloff switched off in the settings the flat frame is ignored.
    off = create_vision(vision.settings.with_overrides({"vision": {"correct_falloff": False}}))
    ignoring = off.start_patch_calibration(REFERENCE)
    ignoring.set_flat(empty)
    for name, lab in patches:
        ignoring.add_patch(shoot(lab), name, lab)
    assert ignoring.finish(holdout=False).falloff == (0.0, 0.0)


def test_list_form_gives_the_same_calibration(vision, shoot, patches):
    hw_frames = [PatchCapture(shoot(lab), lab, name) for name, lab in patches]
    flat = shoot(None)
    from_list = vision.calibrate_patches(hw_frames, REFERENCE, flat=flat)

    step_by_step = vision.start_patch_calibration(REFERENCE)
    step_by_step.set_flat(flat)
    for capture in hw_frames:
        step_by_step.add_patch(capture.frame, capture.name, capture.lab)
    assert step_by_step.finish(holdout=False).calibration == from_list

    # Names are optional in the list form.
    unnamed = vision.calibrate_patches([PatchCapture(c.frame, c.lab) for c in hw_frames], "x")
    assert unnamed.n_patches == len(patches)


def test_objects_are_found_with_a_patch_calibration(hw, vision, calibrator):
    calibration = calibrator.finish(holdout=False).calibration
    colours = (RED, BLUE, YELLOW)
    hw.world.scene = ObjectScene(tuple(zip(colours, (3.0, 2.0, 1.0), strict=True)), coverage=0.6)
    found = vision.dominant_colours(hw.camera.capture(), calibration)
    assert len(found) == 3
    for colour, expected in zip(found, colours, strict=True):
        assert colour.lab.delta_e(expected) < 2.5


def test_minimum_number_of_patches(vision, shoot, patches):
    calibrator = vision.start_patch_calibration(REFERENCE)
    assert calibrator.needed == 7 and not calibrator.can_finish
    for name, lab in patches[:6]:
        calibrator.add_patch(shoot(lab), name, lab)
    assert calibrator.usable == 6 and not calibrator.can_finish
    with pytest.raises(CalibrationError, match="usable patches") as caught:
        calibrator.finish()
    assert caught.value.reason == "too_few_patches" and caught.value.patch is None

    name, lab = patches[6]
    calibrator.add_patch(shoot(lab), name, lab)
    assert calibrator.can_finish
    report = calibrator.finish()
    assert report.calibration.n_patches == 7
    # Too few to leave any out: no held-out values, and no made-up ones.
    assert report.holdout_mean_delta_e is None


def test_patches_must_spread_over_the_colour_space(vision, shoot):
    calibrator = vision.start_patch_calibration(REFERENCE)
    for lightness in range(20, 100, 8):
        lab = Lab(float(lightness), 0.0, 0.0)
        calibrator.add_patch(shoot(lab), f"grey {lightness}", lab)
    assert calibrator.can_finish
    with pytest.raises(CalibrationError, match="too alike") as caught:
        calibrator.finish()
    assert caught.value.reason == "too_few_patches"


def test_a_patch_added_again_is_replaced(vision, shoot, patches, calibrator):
    count = len(patches)
    name, lab = patches[3]
    wrong = calibrator.add_patch(shoot(patches[14][1]), name, lab)
    assert wrong.index == 3 and len(calibrator.samples) == count
    spoiled = calibrator.finish(holdout=False)
    assert spoiled.patches[3].delta_e > 10

    calibrator.add_patch(shoot(lab), name, lab)
    assert calibrator.finish(holdout=False).patches[3].delta_e < 2.0
    assert [s.name for s in calibrator.samples] == [n for n, _ in patches]

    calibrator.remove_patch(name)
    calibrator.remove_patch("never added")
    assert len(calibrator.samples) == count - 1
    assert [s.index for s in calibrator.samples] == list(range(count - 1))


def test_burnt_out_patch_is_kept_out_of_the_fit(shoot, patches, calibrator):
    white = Lab.from_hex("#ffffff")
    sample = calibrator.add_patch(shoot(white), "RAL 9016", white)
    assert sample.saturated
    assert calibrator.usable == len(patches)
    report = calibrator.finish(holdout=False)
    assert report.calibration.n_patches == len(patches)
    assert report.patches[-1].name == "RAL 9016" and report.patches[-1].delta_e is None
    assert report.mean_delta_e < 1.0


def test_unusable_patch_frames_are_refused_with_a_reason(vision, shoot, patches, calibrator):
    count = len(calibrator.samples)
    # A strip that does not cover its place shows floor next to the colour.
    with pytest.raises(CalibrationError, match="not one flat colour") as caught:
        calibrator.add_patch(shoot(RED, coverage=0.02), "RAL 3020", RED)
    assert caught.value.reason == "not_flat" and caught.value.patch == count + 1

    with pytest.raises(CalibrationError, match="expected a uint8") as caught:
        calibrator.add_patch(shoot(RED).astype(float), "RAL 3020", RED)
    assert caught.value.reason == "bad_frame" and caught.value.patch is None

    with pytest.raises(CalibrationError, match="covers only") as caught:
        calibrator.add_patch(shoot(RED)[:12, :12], "RAL 3020", RED)
    assert caught.value.reason == "too_small" and caught.value.patch == count + 1

    # Replacing a patch reports the number that patch already has.
    with pytest.raises(CalibrationError) as caught:
        calibrator.add_patch(shoot(RED, coverage=0.02), patches[4][0], patches[4][1])
    assert caught.value.patch == 5
    # Nothing was added by any of the refused captures.
    assert len(calibrator.samples) == count


def test_wrong_reference_values_are_refused(vision, shoot, patches):
    calibrator = vision.start_patch_calibration(REFERENCE)
    labs = [lab for _, lab in patches]
    for (name, shown), stated in zip(patches, labs[5:] + labs[:5], strict=True):
        calibrator.add_patch(shoot(shown), name, stated)
    with pytest.raises(CalibrationError, match="mean residual") as caught:
        calibrator.finish()
    assert caught.value.reason == "residual_too_high" and caught.value.patch is None


def test_flat_frame_must_show_one_flat_surface(hw, vision, shoot):
    calibrator = vision.start_patch_calibration(REFERENCE)
    with pytest.raises(CalibrationError, match="flat frame is not one flat colour") as caught:
        calibrator.set_flat(shoot(RED))  # something still lies in the box
    assert caught.value.reason == "not_flat" and caught.value.patch is None
    with pytest.raises(CalibrationError, match="overexposed") as caught:
        calibrator.set_flat(np.full((128, 192, 3), 255, dtype=np.uint8))
    assert caught.value.reason == "bad_frame"
    with pytest.raises(CalibrationError) as caught:
        calibrator.set_flat(shoot(None)[:5, :5])
    assert caught.value.reason == "too_small"
    assert not calibrator.has_flat

    # A white sheet instead of the floor works the same way.
    hw.world.scene = ObjectScene((), background=Lab(94.0, 0.0, 0.0))
    calibrator.set_flat(hw.camera.capture())
    assert calibrator.has_flat


def test_forms_can_be_compared_on_single_patches(calibrator):
    results = calibrator.compare_forms()
    assert {r.form for r in results} == {"linear", "affine", "root", "poly2"}
    by_form = {r.form: r for r in results}
    assert by_form["linear"].holdout_mean_delta_e < results[0].holdout_mean_delta_e + 0.1
    assert by_form["poly2"].holdout_mean_delta_e > by_form["linear"].holdout_mean_delta_e


def test_card_errors_carry_reasons_and_keep_their_texts(hw, settings, vision):
    """S4 still reads the English texts; the reason attribute replaces that."""
    card = default_card()
    hw.world.scene = CardScene(card)
    frame = hw.camera.capture()
    hw.world.scene = ObjectScene()
    empty = hw.camera.capture()
    large = np.full((256, 384, 3), 230, dtype=np.uint8)
    large[64:192, 96:288] = frame
    cases = [
        (frame[:, :, 0], "bad_frame", None, "Format"),
        (frame[:12, :18], "too_small", 1, "Farbfeld 1 ist im Bild zu klein"),
        (large, "not_flat", 8, "Farbfeld 8 ist nicht einfarbig"),
        (np.full_like(frame, 255), "too_few_patches", None, "zu wenige Farbfelder"),
        (empty, "residual_too_high", None, "passen nicht zur Referenzkarte"),
    ]
    assert {reason for _, reason, _, _ in cases} == set(REASONS) - {"no_layout"}
    for bad, reason, patch, german in cases:
        with pytest.raises(CalibrationError) as caught:
            vision.calibrate(bad, card)
        assert isinstance(caught.value, ValueError)
        assert (caught.value.reason, caught.value.patch) == (reason, patch)
        assert german in texts.card_problem(str(caught.value))


def test_card_route_refuses_a_plain_list(hw, settings, vision, shoot, patches):
    """A colour fan is no card: one frame cannot show it."""
    grid = default_card()
    fan = ReferenceCard("RAL K7 (Test)", 1, len(grid.patches), grid.patches)
    assert fan.is_list and not grid.is_list
    hw.world.scene = CardScene(grid)
    frame = hw.camera.capture()

    refused = [
        lambda: vision.calibrate(frame, fan),
        lambda: vision.calibration_report(frame, fan),
        lambda: vision.compare_forms(frame, fan),
        lambda: vision.patch_colours(frame, fan, vision.calibrate(frame, grid)),
        lambda: measure_repeatability(
            hw.camera.capture, vision, vision.calibrate(frame, grid), fan, settings
        ),
    ]
    for call in refused:
        with pytest.raises(CalibrationError, match="single patches") as caught:
            call()
        assert caught.value.reason == "no_layout" and caught.value.patch is None
        assert isinstance(caught.value, ValueError)
    # Control explains the new reason and points to the single-patch route.
    assert texts.card_problem(caught.value) == (
        "Die Referenzkarte ist nicht auswertbar: die geladene Referenz ist eine Liste "
        "einzelner Farbfelder ohne Raster, bitte die Kamerakalibrierung mit Einzelfeldern "
        "verwenden."
    )

    # The single-patch route takes the patches of either kind of reference.
    for reference in (fan, grid):
        calibrator = vision.start_patch_calibration(reference.name)
        for patch in reference.patches:
            calibrator.add_patch(shoot(patch.lab), patch.name, patch.lab)
        assert calibrator.finish(holdout=False).calibration.residual_delta_e < 1.0
