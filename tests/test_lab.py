from __future__ import annotations

import numpy as np
import pytest

from klex.color import Lab, adapt_d50_to_d65, default_card, delta_e_2000, delta_e_2000_many
from klex.color.reference import ReferenceCard

# Test data of Sharma, Wu and Dalal, "The CIEDE2000 Color-Difference Formula:
# Implementation Notes, Supplementary Test Data, and Mathematical
# Observations", Color Research and Application 30 (2005), table 1.
SHARMA_PAIRS = [
    ((50.0000, 2.6772, -79.7751), (50.0000, 0.0000, -82.7485), 2.0425),
    ((50.0000, 3.1571, -77.2803), (50.0000, 0.0000, -82.7485), 2.8615),
    ((50.0000, 2.8361, -74.0200), (50.0000, 0.0000, -82.7485), 3.4412),
    ((50.0000, -1.3802, -84.2814), (50.0000, 0.0000, -82.7485), 1.0000),
    ((50.0000, -1.1848, -84.8006), (50.0000, 0.0000, -82.7485), 1.0000),
    ((50.0000, -0.9009, -85.5211), (50.0000, 0.0000, -82.7485), 1.0000),
    ((50.0000, 0.0000, 0.0000), (50.0000, -1.0000, 2.0000), 2.3669),
    ((50.0000, -1.0000, 2.0000), (50.0000, 0.0000, 0.0000), 2.3669),
    ((50.0000, 2.4900, -0.0010), (50.0000, -2.4900, 0.0009), 7.1792),
    ((50.0000, 2.4900, -0.0010), (50.0000, -2.4900, 0.0010), 7.1792),
    ((50.0000, 2.4900, -0.0010), (50.0000, -2.4900, 0.0011), 7.2195),
    ((50.0000, 2.4900, -0.0010), (50.0000, -2.4900, 0.0012), 7.2195),
    ((50.0000, -0.0010, 2.4900), (50.0000, 0.0009, -2.4900), 4.8045),
    ((50.0000, -0.0010, 2.4900), (50.0000, 0.0010, -2.4900), 4.8045),
    ((50.0000, -0.0010, 2.4900), (50.0000, 0.0011, -2.4900), 4.7461),
    ((50.0000, 2.5000, 0.0000), (50.0000, 0.0000, -2.5000), 4.3065),
    ((50.0000, 2.5000, 0.0000), (73.0000, 25.0000, -18.0000), 27.1492),
    ((50.0000, 2.5000, 0.0000), (61.0000, -5.0000, 29.0000), 22.8977),
    ((50.0000, 2.5000, 0.0000), (56.0000, -27.0000, -3.0000), 31.9030),
    ((50.0000, 2.5000, 0.0000), (58.0000, 24.0000, 15.0000), 19.4535),
    ((50.0000, 2.5000, 0.0000), (50.0000, 3.1736, 0.5854), 1.0000),
    ((50.0000, 2.5000, 0.0000), (50.0000, 3.2972, 0.0000), 1.0000),
    ((50.0000, 2.5000, 0.0000), (50.0000, 1.8634, 0.5757), 1.0000),
    ((50.0000, 2.5000, 0.0000), (50.0000, 3.2592, 0.3350), 1.0000),
    ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
    ((63.0109, -31.0961, -5.8663), (62.8187, -29.7946, -4.0864), 1.2630),
    ((61.2901, 3.7196, -5.3901), (61.4292, 2.2480, -4.9620), 1.8731),
    ((35.0831, -44.1164, 3.7933), (35.0232, -40.0716, 1.5901), 1.8645),
    ((22.7233, 20.0904, -46.6940), (23.0331, 14.9730, -42.5619), 2.0373),
    ((36.4612, 47.8580, 18.3852), (36.2715, 50.5065, 21.2231), 1.4146),
    ((90.8027, -2.0831, 1.4410), (91.1528, -1.6435, 0.0447), 1.4441),
    ((90.9257, -0.5406, -0.9208), (88.6381, -0.8985, -0.7239), 1.5381),
    ((6.7747, -0.2908, -2.4247), (5.8714, -0.0985, -2.2286), 0.6377),
    ((2.0776, 0.0795, -1.1350), (0.9033, -0.0636, -0.5514), 0.9082),
]


@pytest.mark.parametrize(("first", "second", "expected"), SHARMA_PAIRS)
def test_delta_e_2000_matches_published_reference_pairs(first, second, expected):
    assert delta_e_2000(Lab(*first), Lab(*second)) == pytest.approx(expected, abs=1e-4)
    assert delta_e_2000(Lab(*second), Lab(*first)) == pytest.approx(expected, abs=1e-4)


def test_delta_e_many_broadcasts():
    firsts = np.array([p[0] for p in SHARMA_PAIRS])
    seconds = np.array([p[1] for p in SHARMA_PAIRS])
    expected = np.array([p[2] for p in SHARMA_PAIRS])
    assert np.allclose(delta_e_2000_many(firsts, seconds), expected, atol=1e-4)
    one_to_many = delta_e_2000_many(firsts, firsts[0])
    assert one_to_many.shape == (len(SHARMA_PAIRS),)
    assert one_to_many[0] == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("hex_colour", "expected"),
    [
        # D65, 2 degree observer.
        ("#ffffff", (100.0, 0.0, 0.0)),
        ("#000000", (0.0, 0.0, 0.0)),
        ("#ff0000", (53.24, 80.09, 67.20)),
        ("#00ff00", (87.73, -86.18, 83.18)),
        ("#0000ff", (32.30, 79.19, -107.86)),
        ("#777777", (50.03, 0.0, 0.0)),
    ],
)
def test_hex_to_lab_known_values(hex_colour, expected):
    assert Lab.from_hex(hex_colour).as_tuple() == pytest.approx(expected, abs=0.05)


@pytest.mark.parametrize("hex_colour", ["#6fa8dc", "#c0392b", "#123456", "#fefefe", "#010203"])
def test_hex_round_trip(hex_colour):
    assert Lab.from_hex(hex_colour).to_hex() == hex_colour


def test_hex_input_forms():
    assert Lab.from_hex("abc") == Lab.from_hex("#AABBCC")
    assert Lab.from_srgb8((170, 187, 204)) == Lab.from_hex("#aabbcc")
    for bad in ("", "#12", "#ggeeff", "#1234567"):
        with pytest.raises(ValueError):
            Lab.from_hex(bad)
    with pytest.raises(ValueError):
        Lab.from_srgb8((0, 0, 256))


def test_gamut_and_lighter():
    assert Lab.from_hex("#336699").in_srgb_gamut()
    assert not Lab(50.0, 120.0, -120.0).in_srgb_gamut()
    assert Lab(50.0, 120.0, -120.0).to_hex().startswith("#")
    assert Lab(40.0, 1.0, 2.0).lighter(5.0) == Lab(45.0, 1.0, 2.0)
    assert Lab(98.0, 1.0, 2.0).lighter(5.0).L == 100.0


def test_d50_values_are_adapted_to_d65():
    # A neutral colour stays neutral, a coloured one moves a little.
    assert adapt_d50_to_d65([50.0, 0.0, 0.0]) == pytest.approx([50.0, 0.0, 0.0], abs=0.05)
    moved = adapt_d50_to_d65([50.0, 40.0, 30.0])
    assert 0.2 < np.linalg.norm(moved - [50.0, 40.0, 30.0]) < 6.0


def test_default_card_and_round_trip(tmp_path):
    card = default_card()
    assert (card.rows, card.columns, len(card.patches)) == (4, 6, 24)
    white = next(p for p in card.patches if p.name == "white 9.5 (.05 D)")
    assert white.lab.L > 94 and abs(white.lab.a) < 2 and abs(white.lab.b) < 4
    file = tmp_path / "card.json"
    card.save(file)
    assert ReferenceCard.load(file) == card
    boxes = [card.cell_box(i, 600, 400) for i in range(24)]
    assert boxes[0] == (25, 25, 75, 75)
    assert boxes[23] == (525, 325, 575, 375)
