"""Candidate generation from strategy results."""

from __future__ import annotations

from datetime import datetime

from binary_bot.data.types import Direction
from binary_bot.signals.conflict_resolver import ConflictResolver
from binary_bot.signals.models import SignalCandidate
from binary_bot.strategies.base import StrategyResult
from binary_bot.utils.helpers import clamp


class SignalGenerator:
    def __init__(self, settings, resolver: ConflictResolver | None = None) -> None:
        self._settings = settings
        self._resolver = resolver or ConflictResolver(
            min_agreement=settings.signals.consensus_min_weight,
            min_ratio=settings.signals.consensus_min_ratio,
            conflict_suppress_ratio=settings.signals.conflict_suppress_ratio,
        )

    def generate(
        self,
        symbol: str,
        results: list[StrategyResult],
        *,
        regime: str,
        data_quality: float,
        prepared_at: datetime,
        cutoff: datetime,
    ) -> SignalCandidate | None:
        direction, resolution, aligned = self._resolver.select_candidate(
            symbol, results, regime=regime
        )
        if direction is Direction.NEUTRAL or not aligned:
            return None

        triggered = max(aligned, key=lambda r: r.strength * r.confidence)
        supporting = tuple(r.strategy for r in aligned if r.strategy != triggered.strategy)
        strength = clamp(
            0.6 * triggered.strength + 0.4 * (resolution.weights or {}).get(
                f"{triggered.strategy}:{direction.value}", triggered.strength
            ),
            0.0,
            1.0,
        )
        confidence = clamp(sum(r.confidence for r in aligned) / len(aligned), 0.0, 1.0)
        explanation = self._explain(triggered, supporting, regime, resolution)
        return SignalCandidate(
            symbol=symbol,
            direction=direction,
            triggered_strategy=triggered.strategy,
            supporting_strategies=supporting,
            strength=strength,
            confidence=confidence,
            regime=regime,
            explanation=explanation,
            data_quality=data_quality,
            results=aligned,
            prepared_at=prepared_at,
            cutoff=cutoff,
            evidence={
                "resolution_reason": resolution.reason,
                "call_score": resolution.call_score,
                "put_score": resolution.put_score,
                "weights": resolution.weights,
            },
        )

    @staticmethod
    def _explain(
        triggered: StrategyResult,
        supporting: tuple[str, ...],
        regime: str,
        resolution,
    ) -> str:
        direction = triggered.direction.value
        support_text = (
            f", supported by {', '.join(supporting)}" if supporting else ", no supporting strategies"
        )
        return (
            f"{direction} - {triggered.reason}{support_text}; "
            f"regime: {regime}. Research score, not a probability."
        )
