"""Reference card: stated illuminant and observer, grid or plain list."""

from __future__ import annotations

import json

import numpy as np
import pytest

from klex.color import Lab, Patch, ReferenceCard, adapt_d50_to_d65, default_card
from klex.color.reference import load_reference_card, to_working_white
from klex.config import Settings

STATED = (
    Patch("rot", Lab(50.0, 40.0, 30.0)),
    Patch("grün", Lab(70.0, -20.0, 10.0)),
    Patch("grau", Lab(60.0, 0.0, 0.0)),
)


def test_defaults_are_d65_and_2_degrees():
    card = ReferenceCard("k", 1, 3, STATED)
    assert (card.illuminant, card.observer) == ("D65", "2")
    assert card.observer_matches and card.stated_for == "D65, 2°"
    assert card.patches == STATED and card.stated_patches is None
    assert default_card().illuminant == "D65" and default_card().observer == "2"


def test_old_files_without_the_new_fields_stay_valid(tmp_path):
    old = {
        "name": "alt",
        "rows": 1,
        "columns": 3,
        "patches": [{"name": p.name, "lab": list(p.lab.as_tuple())} for p in STATED],
    }
    file = tmp_path / "referenzkarte.json"
    file.write_text(json.dumps(old), encoding="utf-8")
    card = ReferenceCard.load(file)
    assert (card.illuminant, card.observer) == ("D65", "2")
    assert card.patches == STATED
    # Written back, the file names what it holds.
    assert card.to_dict() == {**old, "illuminant": "D65", "observer": "2"}


def test_d50_values_are_adapted_once_and_the_file_keeps_the_stated_values(tmp_path):
    card = ReferenceCard.from_stated("k", 1, 3, STATED, illuminant="D50")
    expected = adapt_d50_to_d65([p.lab.as_tuple() for p in STATED])
    assert card.labs() == pytest.approx(expected)
    assert [p.name for p in card.patches] == ["rot", "grün", "grau"]
    assert card.patches[0].lab != STATED[0].lab
    assert card.patches[2].lab.as_tuple() == pytest.approx((60.0, 0.0, 0.0), abs=0.05)
    assert card.stated_patches == STATED and card.stated_for == "D50, 2°"

    data = card.to_dict()
    assert data["illuminant"] == "D50"
    assert data["patches"][0]["lab"] == [50.0, 40.0, 30.0]
    # However often the file is read and written, nothing is adapted twice.
    file = tmp_path / "karte.json"
    card.save(file)
    again = ReferenceCard.load(file)
    again.save(file)
    assert ReferenceCard.load(file) == card
    assert json.loads(file.read_text(encoding="utf-8")) == data


def test_10_degree_values_are_accepted_and_not_converted():
    card = ReferenceCard.from_stated("k", 1, 3, STATED, observer="10")
    assert card.patches == STATED  # used as stated
    assert card.observer == "10" and not card.observer_matches
    assert card.stated_for == "D65, 10°"
    assert ReferenceCard.from_dict(card.to_dict()) == card
    assert card.to_dict()["observer"] == "10"


def test_d50_and_10_degrees_adapts_the_white_point_only():
    card = ReferenceCard.from_stated("k", 1, 3, STATED, illuminant="D50", observer="10")
    assert not card.observer_matches and card.stated_for == "D50, 10°"
    two_degrees = ReferenceCard.from_stated("k", 1, 3, STATED, illuminant="D50")
    # Adapted with the white points of the 10 degree observer: close to the
    # 2 degree result, not identical, and neutral stays neutral.
    difference = np.abs(card.labs() - two_degrees.labs()).max()
    assert 0.0 < difference < 0.5
    assert card.patches[2].lab.as_tuple() == pytest.approx((60.0, 0.0, 0.0), abs=0.05)
    assert ReferenceCard.from_dict(card.to_dict()) == card


def test_file_spellings_of_illuminant_and_observer():
    data = ReferenceCard.from_stated("k", 1, 3, STATED, "D50", "10").to_dict()
    for illuminant, observer in ((" d50 ", 10), ("D50", "10°"), ("D50", " 10 ")):
        card = ReferenceCard.from_dict({**data, "illuminant": illuminant, "observer": observer})
        assert (card.illuminant, card.observer) == ("D50", "10")


@pytest.mark.parametrize(
    "change",
    [{"illuminant": "A"}, {"illuminant": "D55"}, {"observer": "4"}, {"observer": "zwei"}],
)
def test_unknown_illuminant_or_observer_is_rejected(change):
    data = {**ReferenceCard("k", 1, 3, STATED).to_dict(), **change}
    with pytest.raises(ValueError):
        ReferenceCard.from_dict(data)
    with pytest.raises(ValueError):
        ReferenceCard("k", 1, 3, STATED, **change)


def test_d50_values_cannot_slip_in_unadapted():
    # Passed straight to the constructor nobody could tell stated from adapted.
    with pytest.raises(ValueError, match="from_stated"):
        ReferenceCard("k", 1, 3, STATED, illuminant="D50")
    with pytest.raises(ValueError):
        ReferenceCard("k", 1, 3, STATED, stated_patches=STATED[::-1])


def test_to_working_white():
    values = [p.lab.as_tuple() for p in STATED]
    assert to_working_white(values, "D65", "2") == pytest.approx(np.array(values))
    assert to_working_white(values, "D65", "10") == pytest.approx(np.array(values))
    assert to_working_white(values, "D50", "2") == pytest.approx(adapt_d50_to_d65(values))


def test_grid_card_has_boxes_and_is_not_a_list():
    card = default_card()
    assert not card.is_list
    assert card.cell_box(0, 600, 400) == (25, 25, 75, 75)
    assert card.cell_box(23, 600, 400) == (525, 325, 575, 375)
    for index in (-1, 24):
        with pytest.raises(ValueError):
            card.cell_box(index, 600, 400)


def test_plain_list_has_no_boxes():
    reference = ReferenceCard("Farbfächer", 1, 3, STATED)
    assert reference.is_list
    with pytest.raises(ValueError, match="plain list"):
        reference.cell_box(0, 600, 400)
    # Everything that does not need a layout still works.
    assert reference.labs().shape == (3, 3)
    assert ReferenceCard.from_dict(reference.to_dict()) == reference


def test_simulated_camera_cannot_show_a_list_as_a_card(hw):
    from klex.hal.sim import CardScene

    hw.world.scene = CardScene(ReferenceCard("Farbfächer", 1, 3, STATED))
    with pytest.raises(ValueError, match="plain list"):
        hw.camera.capture()


def test_load_reference_card_reads_the_new_fields(tmp_path):
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    assert load_reference_card(settings) == default_card()
    ReferenceCard.from_stated("Fächer", 1, 3, STATED, "D50", "10").save(
        settings.paths.reference_card
    )
    card = load_reference_card(settings)
    assert card.is_list and card.stated_for == "D50, 10°" and not card.observer_matches
