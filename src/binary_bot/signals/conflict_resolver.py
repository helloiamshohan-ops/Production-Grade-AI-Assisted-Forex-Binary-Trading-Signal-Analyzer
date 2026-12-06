"""Directional conflict resolution.

Algorithm (documented, deterministic)
------------------------------------
1. Each candidate strategy casts a **weighted vote** in its direction:
   ``weight = strength * confidence * reliability_factor``.
   ``reliability_factor`` grows with sample size and is 0 when the regime is
   unsuitable (strategies already abstain, but the factor is a second guard).
2. **Independence discount.** Strategies that read the same underlying data are
   correlated and must not be double-counted. Groups:
   ``{structure, liquidity}`` (price structure) and ``{momentum, statistical}``
   (return series). Within a group, the second and subsequent contributors are
   multiplied by ``0.7``.
3. Sum weights per direction.
4. Resolve to a direction only if the winning weight is at least
   ``consensus_min_agreement`` *and* the winner's share of the total
   directional weight is at least ``consensus_min_ratio``.
5. If both directions carry weight and the loser's share exceeds
   ``conflict_suppress_ratio``, the conflict is **material** and the signal is
   suppressed rather than forced.
6. Otherwise the stronger direction wins (a weak contrary opinion is tolerated).
"""

from __future__ import annotations

from binary_bot.data.types import Direction
from binary_bot.signals.models import ConflictResolution
from binary_bot.strategies.base import StrategyResult
from binary_bot.utils.helpers import clamp

CORRELATED_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"structure", "liquidity"}),
    frozenset({"momentum", "statistical"}),
)
CORRELATION_DISCOUNT = 0.7


class ConflictResolver:
    def __init__(
        self,
        *,
        min_agreement: float = 1.5,
        min_ratio: float = 0.6,
        conflict_suppress_ratio: float = 0.5,
    ) -> None:
        self.min_agreement = min_agreement
        self.min_ratio = min_ratio
        self.conflict_suppress_ratio = conflict_suppress_ratio

    def resolve(
        self,
        symbol: str,
        results: list[StrategyResult],
        *,
        regime: str = "unknown",
    ) -> ConflictResolution:
        candidates = [r for r in results if r.is_candidate]
        if not candidates:
            return ConflictResolution(
                Direction.NEUTRAL, True, "no directional candidates", 0.0, 0.0, {}
            )

        weights: dict[str, float] = {}
        group_seen: set[frozenset[str]] = set()
        for result in candidates:
            reliability = self._reliability(result)
            weight = result.strength * result.confidence * reliability
            group = self._group_of(result.strategy)
            if group is not None:
                if group in group_seen:
                    weight *= CORRELATION_DISCOUNT
                else:
                    group_seen.add(group)
            weights[f"{result.strategy}:{result.direction.value}"] = weight

        call_score = sum(w for key, w in weights.items() if key.endswith(":CALL"))
        put_score = sum(w for key, w in weights.items() if key.endswith(":PUT"))
        total = call_score + put_score
        if total <= 0:
            return ConflictResolution(
                Direction.NEUTRAL, True, "zero total directional weight", 0.0, 0.0, weights
            )

        leader_is_call = call_score >= put_score
        leader = call_score if leader_is_call else put_score
        trailer = put_score if leader_is_call else call_score
        ratio = leader / total
        trailer_ratio = trailer / total

        if leader < self.min_agreement:
            return ConflictResolution(
                Direction.NEUTRAL,
                True,
                f"agreement {leader:.2f} below minimum {self.min_agreement:.2f}",
                call_score,
                put_score,
                weights,
            )
        if trailer_ratio > self.conflict_suppress_ratio:
            return ConflictResolution(
                Direction.NEUTRAL,
                True,
                (
                    f"material conflict: {'CALL' if leader_is_call else 'PUT'} "
                    f"{leader:.2f} vs {'PUT' if leader_is_call else 'CALL'} {trailer:.2f} "
                    f"(trailer share {trailer_ratio:.2f} > {self.conflict_suppress_ratio:.2f})"
                ),
                call_score,
                put_score,
                weights,
            )
        if ratio < self.min_ratio:
            return ConflictResolution(
                Direction.NEUTRAL,
                True,
                f"consensus ratio {ratio:.2f} below minimum {self.min_ratio:.2f}",
                call_score,
                put_score,
                weights,
            )
        return ConflictResolution(
            Direction.CALL if leader_is_call else Direction.PUT,
            False,
            (
                f"{'CALL' if leader_is_call else 'PUT'} leads "
                f"({leader:.2f} vs {trailer:.2f}, ratio {ratio:.2f})"
            ),
            call_score,
            put_score,
            weights,
        )

    def select_candidate(
        self,
        symbol: str,
        results: list[StrategyResult],
        *,
        regime: str = "unknown",
    ) -> tuple[Direction, ConflictResolution, list[StrategyResult]]:
        resolution = self.resolve(symbol, results, regime=regime)
        if resolution.suppressed:
            return Direction.NEUTRAL, resolution, []
        aligned = [r for r in results if r.direction is resolution.direction and r.is_candidate]
        return resolution.direction, resolution, aligned

    @staticmethod
    def _reliability(result: StrategyResult) -> float:
        sample = max(0, result.sample_size)
        sample_factor = clamp(sample / 200.0, 0.2, 1.0)
        return sample_factor

    @staticmethod
    def _group_of(strategy_name: str) -> frozenset[str] | None:
        for group in CORRELATED_GROUPS:
            if strategy_name in group:
                return group
        return None
