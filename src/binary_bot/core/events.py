"""Immutable event payloads published on the event bus."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from binary_bot.data.types import Candle, ConnectionState, Tick


@dataclass(frozen=True, slots=True)
class TickReceived:
    symbol: str
    tick: Tick


@dataclass(frozen=True, slots=True)
class CandleCompleted:
    symbol: str
    candle: Candle
    completed_at: datetime


@dataclass(frozen=True, slots=True)
class CandleStarted:
    symbol: str
    candle: Candle


@dataclass(frozen=True, slots=True)
class ConnectionChanged:
    state: ConnectionState


@dataclass(frozen=True, slots=True)
class StrategyEvaluated:
    evaluation_id: str
    symbol: str
    strategy: str
    candle_id: str
    direction: str | None
    strength: float | None
    passed: bool
    regime: str | None = None
    reason: str | None = None
    evaluated_at: datetime | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SignalPublished:
    signal_id: str
    symbol: str
    direction: str
    candle_id: str
    entry_price: float | None
    strength: float | None
    published_at: datetime
    triggered_strategy: str | None = None
    supporting_strategies: tuple[str, ...] = ()
    publication_latency_ms: float | None = None
    expiry_time: datetime | None = None
    regime: str | None = None
    explanation: str | None = None


@dataclass(frozen=True, slots=True)
class SignalSuppressed:
    symbol: str
    candle_id: str
    reason: str
    candidates: tuple[str, ...] = ()
    # "rejected" = the candidate failed validation gates; "suppressed" = it
    # passed validation but was not published (conflict, duplicate, no price).
    kind: str = "suppressed"


@dataclass(frozen=True, slots=True)
class SignalResolved:
    signal_id: str
    symbol: str
    direction: str
    outcome: str  # win | loss | tie
    entry_price: float | None
    exit_price: float | None
    resolved_at: datetime
    mode: str = "tick"


@dataclass(frozen=True, slots=True)
class HealthChanged:
    component: str
    healthy: bool
    message: str


@dataclass(frozen=True, slots=True)
class DiagnosticsMessage:
    category: str
    level: str
    message: str
    created_at: datetime
