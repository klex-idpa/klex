"""F12: dominant colours of the object, without the floor of the photo box."""

from __future__ import annotations

import numpy as np
import pytest

from klex.color import Lab, default_card
from klex.hal.sim import ObjectScene
from klex.hal.sim.bench import calibrate_camera
from klex.vision import create_vision

FLOOR = Lab(90.0, 0.0, 2.0)
RED, BLUE, YELLOW = Lab.from_hex("#c0392b"), Lab.from_hex("#2980b9"), Lab.from_hex("#f1c40f")
GREEN, PURPLE = Lab.from_hex("#27ae60"), Lab.from_hex("#8e44ad")


@pytest.fixture
def vision(settings):
    return create_vision(settings)


@pytest.fixture
def calibration(hw, vision):
    return calibrate_camera(hw, vision, default_card())


def _capture(hw, colours, shares, coverage=0.5):
    hw.world.scene = ObjectScene(tuple(zip(colours, shares, strict=True)), coverage=coverage)
    return hw.camera.capture()


def test_flat_colours_come_back_without_the_background(hw, settings, vision, calibration):
    frame = _capture(hw, (RED, BLUE, YELLOW), (3.0, 2.0, 1.0), coverage=0.6)
    found = vision.dominant_colours(frame, calibration)

    assert len(found) == 3
    assert settings.vision.min_colours <= len(found) <= settings.vision.max_colours
    # Largest first, and the shares are those of the object alone.
    for colour, expected, share in zip(
        found, (RED, BLUE, YELLOW), (1 / 2, 1 / 3, 1 / 6), strict=True
    ):
        assert colour.lab.delta_e(expected) < 2.5
        assert colour.share == pytest.approx(share, abs=0.02)
    assert sum(c.share for c in found) == pytest.approx(1.0, abs=0.02)
    assert all(c.lab.delta_e(FLOOR) > 20 for c in found)


def test_object_size_does_not_change_the_answer(hw, vision, calibration):
    for coverage in (0.1, 0.35, 0.75):
        found = vision.dominant_colours(
            _capture(hw, (BLUE, RED), (2.0, 1.0), coverage), calibration
        )
        assert [round(c.share, 1) for c in found] == [0.7, 0.3]
        assert found[0].lab.delta_e(BLUE) < 2.5 and found[1].lab.delta_e(RED) < 2.5


def test_five_colours_and_a_stable_order_between_captures(hw, vision, calibration):
    colours = (RED, BLUE, YELLOW, GREEN, PURPLE)
    # Equal areas: only noise separates the shares, the order must not follow it.
    orders = set()
    for _ in range(6):
        found = vision.dominant_colours(_capture(hw, colours, (1.0,) * 5), calibration)
        assert len(found) == 5
        assert all(min(c.lab.delta_e(k) for c in found) < 2.5 for k in colours)
        orders.add(tuple(min(range(5), key=lambda i: c.lab.delta_e(colours[i])) for c in found))
    assert len(orders) == 1


def test_never_more_than_the_configured_number(hw, settings, calibration):
    few = settings.with_overrides({"vision": {"max_colours": 3}})
    colours = (RED, BLUE, YELLOW, GREEN, PURPLE)
    found = create_vision(few).dominant_colours(
        _capture(hw, colours, (5.0, 4.0, 3.0, 2.0, 1.0)), calibration
    )
    assert len(found) == 3
    assert [min(range(5), key=lambda i: c.lab.delta_e(colours[i])) for c in found] == [0, 1, 2]


def test_close_colours_merge_and_one_colour_stays_one(hw, vision, calibration):
    near_red = Lab(RED.L + 1.5, RED.a, RED.b + 1.5)
    assert near_red.delta_e(RED) < 3
    found = vision.dominant_colours(_capture(hw, (RED, near_red), (1.0, 1.0)), calibration)
    assert len(found) == 1 and found[0].share == pytest.approx(1.0)
    assert found[0].lab.delta_e(RED) < 3

    # Dark colours carry the most noise in CIELAB; still one colour.
    dark = Lab.from_hex("#222222")
    for _ in range(5):
        found = vision.dominant_colours(_capture(hw, (dark,), (1.0,), 0.3), calibration)
        assert len(found) == 1 and found[0].lab.delta_e(dark) < 2.5


def test_small_specks_are_not_colours(hw, vision, calibration):
    frame = _capture(hw, (RED, BLUE), (1.0, 1.0))
    height, width = frame.shape[:2]
    frame[height // 2 : height // 2 + 4, width // 2 - 20 : width // 2 - 16] = (20, 200, 40)
    frame[3:5, 3:5] = (0, 0, 0)  # dirt on the floor
    found = vision.dominant_colours(frame, calibration)
    assert len(found) == 2


def test_empty_box_has_no_colours(hw, vision, calibration):
    hw.world.scene = ObjectScene()
    assert vision.dominant_colours(hw.camera.capture(), calibration) == []


def test_frame_size_is_not_assumed(hw, vision, calibration):
    frame = _capture(hw, (RED, BLUE, YELLOW), (3.0, 2.0, 1.0))
    large = np.kron(frame, np.ones((7, 8, 1), dtype=np.uint8))  # 1536 x 896
    found = vision.dominant_colours(large, calibration)
    assert [min((RED, BLUE, YELLOW), key=c.lab.delta_e) for c in found] == [RED, BLUE, YELLOW]
    assert all(min(c.lab.delta_e(k) for k in (RED, BLUE, YELLOW)) < 2.5 for c in found)


def test_bad_input_is_refused(hw, vision, calibration):
    frame = _capture(hw, (RED,), (1.0,))
    with pytest.raises(ValueError):
        vision.dominant_colours(frame.astype(float), calibration)
    with pytest.raises(ValueError):
        vision.dominant_colours(frame[:, :, 0], calibration)
