"""Signal domain objects and validation/resolution outcomes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from binary_bot.data.types import Direction
from binary_bot.strategies.base import StrategyResult


@dataclass(slots=True)
class SignalCandidate:
    symbol: str
    direction: Direction
    triggered_strategy: str
    supporting_strategies: tuple[str, ...]
    strength: float
    confidence: float
    regime: str
    explanation: str
    data_quality: float
    results: list[StrategyResult] = field(default_factory=list)
    prepared_at: datetime | None = None
    cutoff: datetime | None = None
    evidence: dict[str, object] = field(default_factory=dict)

    @property
    def is_candidate(self) -> bool:
        return self.direction is not Direction.NEUTRAL


@dataclass(slots=True)
class ValidationDecision:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    score: float = 0.0

    @property
    def summary(self) -> str:
        return "; ".join(self.reasons) if self.reasons else "ok"


@dataclass(slots=True)
class ConflictResolution:
    direction: Direction
    suppressed: bool
    reason: str
    call_score: float = 0.0
    put_score: float = 0.0
    weights: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class PublishedSignal:
    """Domain representation of a published signal."""

    id: str
    symbol: str
    direction: Direction
    signal_time: datetime
    candle_time: datetime
    candle_id: str
    entry_price: float | None
    entry_time: datetime | None
    expiry_time: datetime | None
    triggered_strategy: str
    supporting_strategies: tuple[str, ...]
    regime: str
    data_quality: float
    strength: float
    explanation: str
    publication_latency_ms: float
    validity: str = "valid"
    source: str = "mt5"
    strategy_results: list[StrategyResult] = field(default_factory=list)
