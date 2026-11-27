"""Optimizer interface: first recipe and corrections (F21 to F23, F43, F44).

Implementation: ``klex.color.recipe``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from klex.color.lab import Lab
from klex.color.mix import Volumes, total_ml
from klex.color.model import MixingModel
from klex.config import Settings


@dataclass(frozen=True)
class Recipe:
    """The first mix for a target colour."""

    target: Lab  # what the user asked for
    aimed_at: Lab  # the lightened target the recipe was computed for (F23)
    volumes_ml: Volumes  # per channel, sums to Settings.mixing.first_mix_ml
    predicted: Lab  # model prediction for these volumes
    # The "expected deviation" shown before the start (F22): the smallest
    # Delta E to the real target that the model can reach with any mix. It
    # says whether the colour is within reach of the five liquids and does not
    # contain the deliberate lightening of the first mix.
    expected_delta_e: float
    # Delta E between the prediction for the first mix and the real target.
    # Contains the lightening of F23, so it is what the first measurement
    # should show, not a measure of reachability.
    delta_e_to_target: float
    reachable: bool  # expected_delta_e <= Settings.mixing.unreachable_delta_e
    # Delta E between the prediction for the first mix and aimed_at: how well
    # the first mix hits the lightened colour it was computed for.
    first_mix_delta_e: float = 0.0

    @property
    def total_ml(self) -> float:
        return total_ml(self.volumes_ml)


@dataclass(frozen=True)
class Correction:
    """What to add to the cup to get closer to the target (F43)."""

    additions_ml: Volumes  # per channel, all 0 if improves is False
    predicted: Lab  # expected colour after the addition
    expected_delta_e: float  # expected Delta E to the target after the addition
    current_delta_e: float  # Delta E to the target before the addition
    # False: according to the model no addition within the volume limit brings
    # the mix closer. The correction loop ends with that reason (F44).
    improves: bool

    @property
    def total_ml(self) -> float:
        return total_ml(self.additions_ml)


class Optimizer(Protocol):
    def first_recipe(self, target: Lab) -> Recipe:
        """Recipe for the first mix.

        Computed for the lightened target (F23). Shares are not negative and
        sum to 100 %, the total is the first mix volume (F21, F32). The recipe
        is returned even if the target is not reachable, so that the dashboard
        can show the expected deviation (F22).
        """
        ...

    def correction(
        self, target: Lab, cup_ml: Sequence[float], measured: Lab | None = None
    ) -> Correction:
        """Addition for the current cup content.

        ``cup_ml`` is the dosed content so far, ``measured`` the last
        measurement of it (lets the optimizer account for the gap between model
        and reality). Only adds, and never beyond the maximum volume (F43).
        """
        ...


def create_optimizer(model: MixingModel, settings: Settings) -> Optimizer:
    """The optimizer used in operation."""
    from klex.color.recipe import ModelOptimizer

    return ModelOptimizer(model, settings)
