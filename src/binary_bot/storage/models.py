"""Persistence records (DTOs) shared by repositories and callers.

These are storage-shaped, not domain-shaped. Domain objects in
``signals.models`` / ``strategies.base`` convert to these at the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# Controlled-beta event lifecycle statuses (``signal_events.status``).
EVENT_CANDIDATE = "CANDIDATE"
EVENT_REJECTED = "REJECTED"
EVENT_SUPPRESSED = "SUPPRESSED"
EVENT_PUBLISHED = "PUBLISHED"
EVENT_RESOLVED = "RESOLVED"
EVENT_UNRESOLVED = "UNRESOLVED"
PUBLISHED_STATUSES = (EVENT_PUBLISHED, EVENT_RESOLVED, EVENT_UNRESOLVED)
RESOLVED_STATUSES = (EVENT_RESOLVED,)


@dataclass(slots=True)
class SignalRecord:
    id: str
    pair: str
    direction: str  # "CALL" | "PUT"
    status: str
    signal_time: datetime
    candle_time: datetime
    candle_id: str
    entry_price: float | None = None
    entry_time: datetime | None = None
    expiry_time: datetime | None = None
    triggered_strategy: str | None = None
    supporting_strategies: tuple[str, ...] = ()
    regime: str | None = None
    data_quality: float | None = None
    strength: float | None = None
    explanation: str | None = None
    publication_latency_ms: float | None = None
    validity: str = "valid"
    source: str = "mt5"
    created_at: datetime = field(default_factory=lambda: datetime.now())


@dataclass(slots=True)
class StrategyEvaluationRecord:
    id: str
    signal_id: str | None
    pair: str
    strategy: str
    candle_id: str
    evaluated_at: datetime
    direction: str | None = None
    strength: float | None = None
    confidence: float | None = None
    regime: str | None = None
    passed: bool = False
    reason: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MarketSnapshotRecord:
    pair: str
    candle_id: str
    captured_at: datetime
    bid: float | None = None
    ask: float | None = None
    price: float | None = None
    regime: str | None = None
    data_quality: float | None = None


@dataclass(slots=True)
class PerformanceRecord:
    id: str
    scope: str
    created_at: datetime
    period_start: datetime | None = None
    period_end: datetime | None = None
    pair: str | None = None
    strategy: str | None = None
    total: int = 0
    calls: int = 0
    puts: int = 0
    wins: int = 0
    losses: int = 0
    ties: int = 0
    win_rate: float | None = None
    max_losing_streak: int = 0
    sample_size: int = 0
    payout_ratio: float | None = None
    break_even_win_rate: float | None = None
    notes: str | None = None


@dataclass(slots=True)
class ConnectionEventRecord:
    event: str
    created_at: datetime
    detail: str | None = None


@dataclass(slots=True)
class ResearchExperimentRecord:
    id: str
    name: str
    created_at: datetime
    config: dict[str, Any] = field(default_factory=dict)
    dataset_hash: str | None = None
    status: str = "pending"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SignalEventRecord:
    """One boundary decision in the controlled-beta log.

    A row is created for every eligible directional candidate and then updated in
    place as it moves through validation, publication, expiry and outcome
    resolution. ``source`` distinguishes live MT5 data from synthetic fixtures so
    the two can never be pooled in a performance report.
    """

    id: str
    pair: str
    candle_id: str
    boundary: datetime
    cutoff: datetime
    status: str  # CANDIDATE | REJECTED | SUPPRESSED | PUBLISHED | RESOLVED | UNRESOLVED
    source: str  # mt5 | synthetic | test
    created_at: datetime
    direction: str | None = None
    strength: float | None = None
    confidence: float | None = None
    regime: str | None = None
    data_quality: float | None = None
    reason: str | None = None
    triggered_strategy: str | None = None
    supporting_strategies: tuple[str, ...] = ()
    publication_latency_ms: float | None = None
    signal_id: str | None = None
    entry_price: float | None = None
    entry_time: datetime | None = None
    expiry_time: datetime | None = None
    exit_price: float | None = None
    exit_time: datetime | None = None
    resolved_at: datetime | None = None
    outcome: str | None = None

    @property
    def is_published(self) -> bool:
        return self.status in {"PUBLISHED", "RESOLVED", "UNRESOLVED"}

    @property
    def is_resolved(self) -> bool:
        return self.status == "RESOLVED"

    @property
    def is_pending(self) -> bool:
        return self.is_published and not self.is_resolved


@dataclass(slots=True)
class StrategyEvaluationEventRecord:
    """A single strategy evaluation belonging to a boundary event."""

    id: str
    event_id: str
    pair: str
    candle_id: str
    strategy: str
    evaluated_at: datetime
    direction: str | None = None
    strength: float | None = None
    confidence: float | None = None
    regime: str | None = None
    sample_size: int = 0
    passed: bool = False
    reason: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SignalOutcomeRecord:
    id: str
    signal_id: str
    outcome: str  # "win" | "loss" | "tie" | "pending"
    resolved_at: datetime | None = None
    reference_price: float | None = None
    notes: str | None = None
