"""Strategy framework and shared result types.

A strategy returns a **research strength score** in [0, 1]. It is explicitly not
a probability of winning. Only the calibration subsystem may convert scores
into probabilities, and only with out-of-sample evidence.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from binary_bot.data.types import Candle, DataQuality, Direction, SymbolInfo, Tick
from binary_bot.utils.helpers import clamp


@dataclass(slots=True)
class StrategyContext:
    """Point-in-time data available to a strategy.

    ``candles`` contains only **completed** candles with open time <= cutoff.
    ``ticks`` contains only ticks with time <= cutoff. A strategy that respects
    this context cannot see the future.
    """

    symbol: str
    candles: list[Candle]
    ticks: list[Tick]
    cutoff: datetime
    regime: str = "unknown"
    regime_reasons: tuple[str, ...] = ()
    data_quality: DataQuality | None = None
    symbol_info: SymbolInfo | None = None
    params: dict[str, Any] = field(default_factory=dict)

    @property
    def closes(self) -> list[float]:
        return [c.close for c in self.candles]

    @property
    def last(self) -> Candle | None:
        return self.candles[-1] if self.candles else None


@dataclass(slots=True)
class StrategyResult:
    strategy: str
    symbol: str
    direction: Direction
    strength: float  # 0..1 research score (not a probability)
    confidence: float  # 0..1 evidence quality
    passed: bool
    reason: str
    regime: str
    sample_size: int
    hypothesis: str
    evidence: dict[str, Any] = field(default_factory=dict)
    invalidating_conditions: list[str] = field(default_factory=list)
    evaluated_at: datetime | None = None

    @property
    def is_candidate(self) -> bool:
        return self.passed and self.direction is not Direction.NEUTRAL


class Strategy(ABC):
    """Base class for all strategies."""

    name: str = "base"
    version: str = "1.0"
    hypothesis: str = ""
    min_candles: int = 60
    suitable_regimes: tuple[str, ...] = (
        "trending",
        "ranging",
        "volatility_expansion",
        "volatility_contraction",
    )

    @abstractmethod
    def evaluate(self, context: StrategyContext) -> StrategyResult: ...

    def regime_suitable(self, regime: str) -> bool:
        return regime in self.suitable_regimes

    def regime_unsuitable_reason(self, context: StrategyContext) -> str:
        """Precise abstention reason: what this strategy supports and why
        the classifier rejected the current regime."""
        requirement = "/".join(self.suitable_regimes)
        detail = "; ".join(context.regime_reasons) if context.regime_reasons else "classifier reported no reason"
        return f"regime {context.regime} unsuitable for {self.name} (requires {requirement}; classifier: {detail})"

    def _neutral(
        self,
        context: StrategyContext,
        reason: str,
        *,
        confidence: float = 0.0,
        evidence: dict[str, Any] | None = None,
    ) -> StrategyResult:
        return StrategyResult(
            strategy=self.name,
            symbol=context.symbol,
            direction=Direction.NEUTRAL,
            strength=0.0,
            confidence=clamp(confidence, 0.0, 1.0),
            passed=False,
            reason=reason,
            regime=context.regime,
            sample_size=len(context.candles),
            hypothesis=self.hypothesis,
            evidence=evidence or {},
            evaluated_at=context.cutoff,
        )

    def _result(
        self,
        context: StrategyContext,
        *,
        direction: Direction,
        strength: float,
        confidence: float,
        reason: str,
        evidence: dict[str, Any] | None = None,
        invalidating: list[str] | None = None,
    ) -> StrategyResult:
        passed = bool(direction is not Direction.NEUTRAL and strength > 0.0)
        return StrategyResult(
            strategy=self.name,
            symbol=context.symbol,
            direction=direction,
            strength=clamp(strength, 0.0, 1.0),
            confidence=clamp(confidence, 0.0, 1.0),
            passed=passed,
            reason=reason,
            regime=context.regime,
            sample_size=len(context.candles),
            hypothesis=self.hypothesis,
            evidence=evidence or {},
            invalidating_conditions=invalidating or [],
            evaluated_at=context.cutoff,
        )


def strength_from_signals(*signals: float) -> float:
    """Combine normalised signal components into a bounded research score."""
    valid = [s for s in signals if s is not None]
    if not valid:
        return 0.0
    return clamp(sum(valid) / len(valid), 0.0, 1.0)
