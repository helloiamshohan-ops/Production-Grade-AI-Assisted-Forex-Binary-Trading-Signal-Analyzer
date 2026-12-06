"""Persistence records (DTOs) shared by repositories and callers.

These are storage-shaped, not domain-shaped. Domain objects in
``signals.models`` / ``strategies.base`` convert to these at the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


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
class SignalOutcomeRecord:
    id: str
    signal_id: str
    outcome: str  # "win" | "loss" | "tie" | "pending"
    resolved_at: datetime | None = None
    reference_price: float | None = None
    notes: str | None = None
