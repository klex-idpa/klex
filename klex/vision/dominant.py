"""Dominant colours of the object in the photo box (F12).

The frame is converted to CIELAB with the camera calibration, the floor of the
box is removed, and the remaining pixels are clustered.
"""

from __future__ import annotations

import cv2
import numpy as np
from sklearn.cluster import KMeans

from klex.color.lab import Lab, delta_e_2000_many
from klex.config import VisionSettings
from klex.vision.api import DominantColour
from klex.vision.calibration import Correction, check_frame, position_squares


def frame_to_lab(frame: np.ndarray, correction: Correction) -> np.ndarray:
    """A whole frame to CIELAB, with the falloff removed at every position."""
    check_frame(frame)
    u2, v2 = position_squares(*frame.shape[:2])
    return correction.to_lab(frame, u2[None, :], v2[:, None])


def _reduce(frame: np.ndarray, max_pixels: int) -> np.ndarray:
    height, width = frame.shape[:2]
    scale = np.sqrt(max_pixels / (height * width))
    if scale >= 1.0:
        return frame
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    # Area averaging also lowers the noise of the full-size frame.
    return cv2.resize(frame, size, interpolation=cv2.INTER_AREA)


def object_mask(lab: np.ndarray, vision: VisionSettings) -> np.ndarray:
    """True where the frame shows the object and not the floor of the box.

    The object lies in the middle and is smaller than the frame, so the frame
    border shows only floor. Its median colour is the background, and every
    pixel close to that colour is background, wherever it lies. A part of the
    object that has the colour of the floor is therefore lost; it could not be
    told apart from the floor anyway.
    """
    height, width = lab.shape[:2]
    margin = max(1, round(min(height, width) * vision.border_share))
    border = np.ones((height, width), dtype=bool)
    border[margin:-margin, margin:-margin] = False
    background = np.median(lab[border], axis=0)

    mask = delta_e_2000_many(lab, background) > vision.background_delta_e
    kernel = np.ones((3, 3), dtype=np.uint8)
    # Opening removes single noise pixels. The erosion after it removes the
    # rim of the object, where pixels mix object and floor.
    cleaned = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, kernel)
    cleaned = cv2.erode(cleaned, kernel)
    return cleaned.astype(bool)


def _merge_close(centres: np.ndarray, counts: np.ndarray, limit: float):
    """Join the two closest clusters until no two are closer than ``limit``."""
    centres = [c for c, n in zip(centres, counts, strict=True) if n > 0]
    counts = [float(n) for n in counts if n > 0]
    while len(centres) > 1:
        stacked = np.array(centres)
        distance = delta_e_2000_many(stacked[:, None, :], stacked[None, :, :])
        np.fill_diagonal(distance, np.inf)
        i, j = np.unravel_index(np.argmin(distance), distance.shape)
        if distance[i, j] >= limit:
            break
        total = counts[i] + counts[j]
        centres[i] = (centres[i] * counts[i] + centres[j] * counts[j]) / total
        counts[i] = total
        del centres[j], counts[j]
    return centres, counts


def _stable_order(colours: list[DominantColour], tie: float) -> list[DominantColour]:
    """Largest share first; colours of nearly the same share by lightness.

    Two areas of the same size trade places with every bit of noise if the
    share alone decides. Their colours differ much more than their shares, so
    within a run of nearly equal shares the lighter colour comes first.
    """
    by_share = sorted(colours, key=lambda c: -c.share)
    ordered: list[DominantColour] = []
    run: list[DominantColour] = []
    for colour in by_share:
        if run and run[-1].share - colour.share >= tie:
            ordered.extend(sorted(run, key=lambda c: (-c.lab.L, c.lab.a, c.lab.b)))
            run = []
        run.append(colour)
    ordered.extend(sorted(run, key=lambda c: (-c.lab.L, c.lab.a, c.lab.b)))
    return ordered


def dominant_colours(
    frame: np.ndarray, correction: Correction, vision: VisionSettings
) -> list[DominantColour]:
    """Up to ``max_colours`` colours of the object, shares relative to the object.

    An empty box gives an empty list.
    """
    check_frame(frame)
    small = _reduce(frame, vision.analysis_max_pixels)
    if vision.smoothing_px > 1:
        # Pixel noise is large in CIELAB for dark colours and would split one
        # flat colour into several. A median keeps the edges between colours.
        small = cv2.medianBlur(small, vision.smoothing_px)
    lab = frame_to_lab(small, correction)
    mask = object_mask(lab, vision)
    if mask.mean() < vision.min_object_share:
        return []
    pixels = lab[mask]

    clusters = min(vision.max_colours + vision.extra_clusters, len(pixels))
    kmeans = KMeans(n_clusters=clusters, n_init=3, random_state=0).fit(pixels)
    counts = np.bincount(kmeans.labels_, minlength=clusters)
    centres, counts = _merge_close(kmeans.cluster_centers_, counts, vision.merge_delta_e)

    total = float(len(pixels))
    colours = [
        DominantColour(Lab.from_array(centre), count / total)
        for centre, count in zip(centres, counts, strict=True)
        if count / total >= vision.min_share
    ]
    colours.sort(key=lambda c: -c.share)
    return _stable_order(colours[: vision.max_colours], vision.share_tie)
