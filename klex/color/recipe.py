"""Recipe and correction optimizer on top of a mixing model (F21 to F23, F43, F44).

Both questions are the same search: which amounts of the five liquids bring
the predicted colour closest to the target, in Delta E 2000? The search runs
with ``scipy.optimize`` (SLSQP). The problem is not convex, so a few thousand
random mixes are tried first and the best of them are the starting points.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
from scipy.optimize import minimize

from klex.color.lab import Lab, delta_e_2000_many
from klex.color.mix import as_volumes
from klex.color.model import MixingModel
from klex.color.optimizer import Correction, Recipe
from klex.config import N_CHANNELS, Settings

# Step of the numerical gradient in ml. Far below what a pump can dose and
# far above the rounding noise of the colour difference.
_GRADIENT_STEP_ML = 1e-3
# A start that gets this close has found the target; no need for the others.
_GOOD_ENOUGH_DELTA_E = 0.05
# Starting points must differ by this share of the volume in play.
_START_DISTANCE = 0.1

# A liquid is left out of a recipe if that costs less than this in Delta E.
_LEAVE_OUT_DELTA_E = 0.02

CostFunction = Callable[[np.ndarray], np.ndarray]


class ModelOptimizer:
    def __init__(self, model: MixingModel, settings: Settings, seed: int = 0) -> None:
        self.model = model
        self.settings = settings
        self.seed = seed
        self._unit_mixes = self._random_mixes(settings.mixing.optimizer_candidates)

    def _random_mixes(self, n: int) -> np.ndarray:
        """Shares to start from.

        Single liquids, mixes of few, even mixes, and thin mixes that are
        mostly the last liquid (water) with a little dye. The same for every
        question, so the same question gets the same answer.
        """
        rng = np.random.default_rng(self.seed)
        third = max(1, n // 3)
        sparse = rng.dirichlet(np.full(N_CHANNELS, 0.3), third)
        even = rng.dirichlet(np.ones(N_CHANNELS), third)
        dye_share = 10.0 ** rng.uniform(-2.5, 0.0, (third, 1))
        thin = rng.dirichlet(np.full(N_CHANNELS - 1, 0.5), third) * dye_share
        thin = np.hstack([thin, 1.0 - dye_share])
        return np.vstack([np.eye(N_CHANNELS), sparse, even, thin])

    # Search -----------------------------------------------------------------

    def _slsqp(
        self, cost: CostFunction, start: np.ndarray, lower: np.ndarray, upper: np.ndarray, sum_rule
    ) -> np.ndarray:
        """One local search. The gradient comes from one batched model call."""

        def value_and_gradient(x: np.ndarray) -> tuple[float, np.ndarray]:
            x = np.clip(x, lower, upper)
            steps = np.where(x + _GRADIENT_STEP_ML <= upper, _GRADIENT_STEP_ML, -_GRADIENT_STEP_ML)
            values = cost(np.vstack([x, np.clip(x + np.diag(steps), 0.0, None)]))
            return float(values[0]), (values[1:] - values[0]) / steps

        result = minimize(
            value_and_gradient,
            np.clip(start, lower, upper),
            jac=True,
            method="SLSQP",
            bounds=list(zip(lower, upper, strict=True)),
            constraints=[sum_rule],
            options={"maxiter": 60, "ftol": 1e-7},
        )
        return np.clip(result.x, lower, upper)

    def _starts(self, candidates: np.ndarray, costs: np.ndarray, scale: float) -> list[np.ndarray]:
        """The best candidates that are not near-copies of each other."""
        starts: list[np.ndarray] = []
        for index in np.argsort(costs):
            candidate = candidates[index]
            if all(np.abs(candidate - s).sum() > _START_DISTANCE * scale for s in starts):
                starts.append(candidate)
            if len(starts) >= self.settings.mixing.optimizer_starts:
                break
        return starts

    def _search(
        self,
        cost: CostFunction,
        candidates: np.ndarray,
        upper_ml: float,
        sum_rule_for: Callable[[], dict],
        repair: Callable[[np.ndarray], np.ndarray],
    ) -> np.ndarray:
        """Best amounts over all starts, with undosable amounts removed.

        ``repair`` restores the volume rule after rounding. A liquid is either
        left out or dosed with at least the minimum amount (the pump cannot
        deliver less reproducibly), so the best free solution is searched once
        more with exactly these two choices per liquid.
        """
        minimum = self.settings.mixing.min_dose_ml
        zeros, full = np.zeros(N_CHANNELS), np.full(N_CHANNELS, upper_ml)
        best, best_cost = None, np.inf
        for start in self._starts(candidates, cost(candidates), upper_ml):
            found = self._slsqp(cost, start, zeros, full, sum_rule_for())
            found_cost = float(cost(found[None])[0])
            if found_cost < best_cost:
                best, best_cost = found, found_cost
            if best_cost < _GOOD_ENOUGH_DELTA_E:
                break

        used = best >= minimum / 2
        if not used.any():
            return zeros

        def solve(used: np.ndarray, start: np.ndarray) -> tuple[np.ndarray, float]:
            lower = np.where(used, min(minimum, upper_ml), 0.0)
            upper = np.where(used, upper_ml, 0.0)
            found = repair(self._slsqp(cost, start, lower, upper, sum_rule_for()))
            return found, float(cost(found[None])[0])

        best, best_cost = solve(used, best)
        # Every pump run has its own error, and the search often ends with a
        # liquid in the mix that does next to nothing. Liquids are left out as
        # long as the result stays as good.
        dropped = True
        while dropped and used.sum() > 1:
            dropped = False
            for channel in np.argsort(best):
                if not used[channel]:
                    continue
                fewer = used.copy()
                fewer[channel] = False
                trial, trial_cost = solve(fewer, np.where(fewer, best, 0.0))
                if trial_cost <= best_cost + _LEAVE_OUT_DELTA_E:
                    used, best, best_cost, dropped = fewer, trial, trial_cost, True
                    break
        return best

    # First mix --------------------------------------------------------------

    def _best_mix(self, target: Lab, total_ml: float) -> np.ndarray:
        """Amounts with the given total whose predicted colour is closest."""
        aim = target.as_array()

        def cost(volumes: np.ndarray) -> np.ndarray:
            return delta_e_2000_many(self.model.predict_volumes_many(volumes), aim)

        def repair(volumes: np.ndarray) -> np.ndarray:
            # Put the rounding rest on the largest amount: the sum is exact
            # and no amount drops below the minimum.
            volumes = volumes.copy()
            volumes[np.argmax(volumes)] += total_ml - volumes.sum()
            return volumes

        def sum_rule() -> dict:
            return {
                "type": "eq",
                "fun": lambda x: x.sum() - total_ml,
                "jac": lambda x: np.ones(N_CHANNELS),
            }

        return self._search(cost, self._unit_mixes * total_ml, total_ml, sum_rule, repair)

    def first_recipe(self, target: Lab) -> Recipe:
        mixing = self.settings.mixing
        # F23: aim lighter, so that the corrections can get there by adding.
        aimed = target.lighter(mixing.lightness_offset)
        volumes = as_volumes(self._best_mix(aimed, mixing.first_mix_ml))
        predicted = self.model.predict_volumes(volumes)
        # F22: reachability is a property of the target itself, so it is judged
        # with the best mix the model knows for the real target.
        closest = self.model.predict_volumes(self._best_mix(target, mixing.first_mix_ml))
        expected = closest.delta_e(target)
        return Recipe(
            target=target,
            aimed_at=aimed,
            volumes_ml=volumes,
            predicted=predicted,
            expected_delta_e=expected,
            delta_e_to_target=predicted.delta_e(target),
            reachable=expected <= mixing.unreachable_delta_e,
            first_mix_delta_e=predicted.delta_e(aimed),
        )

    # Correction -------------------------------------------------------------

    def correction(
        self, target: Lab, cup_ml: Sequence[float], measured: Lab | None = None
    ) -> Correction:
        mixing = self.settings.mixing
        cup = np.array(as_volumes(cup_ml))
        modelled = self.model.predict_volumes(cup) if cup.sum() > 0 else Lab(100.0, 0.0, 0.0)
        current = measured or modelled
        # The model is never exact. What it got wrong for this cup it will get
        # wrong for the same cup with a little more in it, so the gap between
        # prediction and measurement is carried over to the prediction.
        gap = current.as_array() - modelled.as_array()
        current_delta_e = current.delta_e(target)
        nothing = Correction(
            additions_ml=as_volumes(np.zeros(N_CHANNELS)),
            predicted=current,
            expected_delta_e=current_delta_e,
            current_delta_e=current_delta_e,
            improves=False,
        )
        room = mixing.max_volume_ml - cup.sum()
        if room < mixing.min_dose_ml:
            return nothing
        aim = target.as_array()

        def predict(additions: np.ndarray) -> np.ndarray:
            return self.model.predict_volumes_many(cup + additions) + gap

        def cost(additions: np.ndarray) -> np.ndarray:
            used = additions.sum(axis=1) / mixing.max_volume_ml
            return delta_e_2000_many(predict(additions), aim) + mixing.volume_penalty_delta_e * used

        def repair(additions: np.ndarray) -> np.ndarray:
            # Never beyond the cup (F32). Shrinking the largest addition keeps
            # the others at or above the minimum dose.
            additions = additions.copy()
            excess = additions.sum() - room
            if excess > 0:
                additions[np.argmax(additions)] -= excess
            return np.clip(additions, 0.0, None)

        def sum_rule() -> dict:
            return {
                "type": "ineq",
                "fun": lambda x: room - x.sum(),
                "jac": lambda x: -np.ones(N_CHANNELS),
            }

        # Small additions are tried far more often than large ones.
        sizes = room * np.linspace(0.0, 1.0, len(self._unit_mixes))[:, None] ** 2
        rng = np.random.default_rng(self.seed)
        candidates = self._unit_mixes * rng.permutation(sizes)
        additions = self._search(cost, candidates, room, sum_rule, repair)

        if additions.sum() < mixing.min_dose_ml or np.any(
            (additions > 0) & (additions < mixing.min_dose_ml * (1 - 1e-9))
        ):
            return nothing
        predicted = Lab.from_array(predict(additions[None])[0])
        expected = predicted.delta_e(target)
        # F44: if nothing that can be added helps, only taking liquid out would.
        if expected > current_delta_e - mixing.min_improvement_delta_e:
            return nothing
        return Correction(
            additions_ml=as_volumes(additions),
            predicted=predicted,
            expected_delta_e=expected,
            current_delta_e=current_delta_e,
            improves=True,
        )
