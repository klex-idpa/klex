"""What the simulated camera looks at inside the photo box."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from klex.color.lab import Lab
from klex.color.reference import ReferenceCard
from klex.hal.sim.optics import CAMERA_VIGNETTE, camera_response

_BOX_FLOOR = Lab(90.0, 0.0, 2.0)
_CARD_FRAME = Lab(18.0, 0.0, 0.0)


@dataclass(frozen=True)
class ObjectScene:
    """An object with a few flat colours on the floor of the box.

    ``colours`` are (colour, share) pairs; the shares are relative sizes of
    the coloured areas of the object. ``coverage`` is the part of the frame
    the object fills. An empty tuple is the empty box.
    """

    colours: tuple[tuple[Lab, float], ...] = ()
    coverage: float = 0.5
    background: Lab = _BOX_FLOOR


@dataclass(frozen=True)
class CardScene:
    """The reference colour card, filling the whole frame (F11)."""

    card: ReferenceCard


Scene = ObjectScene | CardScene


def _paint(image: np.ndarray, box: tuple[int, int, int, int], lab: Lab) -> None:
    x0, y0, x1, y1 = box
    image[y0:y1, x0:x1] = camera_response(lab.as_array())


def render(scene: Scene, width: int, height: int, noise: float, rng: np.random.Generator):
    """Frame as uint8 array (height, width, 3) in RGB order."""
    image = np.empty((height, width, 3), dtype=float)
    if isinstance(scene, CardScene):
        _paint(image, (0, 0, width, height), _CARD_FRAME)
        for index, patch in enumerate(scene.card.patches):
            _paint(image, scene.card.cell_box(index, width, height, inset=0.08), patch.lab)
    else:
        _paint(image, (0, 0, width, height), scene.background)
        total = sum(share for _, share in scene.colours)
        if total > 0:
            side = float(np.sqrt(np.clip(scene.coverage, 0.01, 1.0)))
            obj_w, obj_h = round(width * side), round(height * side)
            left, top = (width - obj_w) // 2, (height - obj_h) // 2
            x = float(left)
            for lab, share in scene.colours:
                stripe = obj_w * share / total
                _paint(image, (round(x), top, round(x + stripe), top + obj_h), lab)
                x += stripe

    # Light falls off towards the corners, as with any real lens and lamp.
    ys, xs = np.mgrid[0:height, 0:width]
    r2 = ((xs - width / 2) / (width / 2)) ** 2 + ((ys - height / 2) / (height / 2)) ** 2
    image *= (1.0 - CAMERA_VIGNETTE * r2 / 2.0)[:, :, None]
    image = image * 255.0 + rng.normal(0.0, noise, image.shape)
    return np.clip(np.round(image), 0, 255).astype(np.uint8)
