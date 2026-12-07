"""Market-data domain types.

All timestamps are timezone-aware UTC. Prices are floats validated by
``data_validator``. Nothing in this module knows about MT5 specifics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Direction(str, Enum):
    CALL = "CALL"
    PUT = "PUT"
    NEUTRAL = "NEUTRAL"

    @property
    def opposite(self) -> Direction:
        if self is Direction.CALL:
            return Direction.PUT
        if self is Direction.PUT:
            return Direction.CALL
        return Direction.NEUTRAL


class DataSourceStatus(str, Enum):
    UNKNOWN = "unknown"
    NOT_INSTALLED = "not_installed"
    NOT_RUNNING = "not_running"
    STARTING = "starting"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    BROKER_DISCONNECTED = "broker_disconnected"
    SYMBOL_UNAVAILABLE = "symbol_unavailable"
    STALE_DATA = "stale_data"
    INSUFFICIENT_HISTORY = "insufficient_history"
    MARKET_CLOSED = "market_closed"
    READY = "ready"
    ERROR = "error"


class SignalStatus(str, Enum):
    CANDIDATE = "CANDIDATE"
    VALIDATED = "VALIDATED"
    SUPPRESSED = "SUPPRESSED"
    REJECTED = "REJECTED"
    PUBLISHED = "PUBLISHED"
    EXPIRED = "EXPIRED"


@dataclass(slots=True)
class Tick:
    symbol: str
    time: datetime
    bid: float
    ask: float
    last: float | None = None
    volume: float = 0.0
    spread: float | None = None
    source: str = "mt5"

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0


@dataclass(slots=True)
class Candle:
    symbol: str
    time: datetime  # M1 open time, UTC
    open: float
    high: float
    low: float
    close: float
    tick_volume: float = 0.0
    spread: float | None = None
    real_volume: float = 0.0
    source: str = "mt5"

    @property
    def range(self) -> float:
        return self.high - self.low

    @property
    def body(self) -> float:
        return self.close - self.open

    @property
    def bullish(self) -> bool:
        return self.close > self.open

    @property
    def bearish(self) -> bool:
        return self.close < self.open

    def __post_init__(self) -> None:
        # Keep OHLC internally consistent for partial candles.
        self.high = max(self.high, self.open, self.close, self.low)
        self.low = min(self.low, self.open, self.close, self.high)


@dataclass(slots=True)
class SymbolInfo:
    canonical: str
    broker_symbol: str
    digits: int = 5
    point: float = 1e-5
    tick_size: float = 1e-5
    tick_value: float = 1.0
    contract_size: float = 100000.0
    min_volume: float = 0.01
    max_volume: float = 100.0
    volume_step: float = 0.01
    description: str = ""
    visible: bool = True
    path: str = ""
    supported: bool = True


@dataclass(slots=True)
class ConnectionState:
    status: DataSourceStatus
    terminal_path: str | None = None
    terminal_version: str | None = None
    broker: str | None = None
    server: str | None = None
    account_login: str | None = None
    server_timezone_offset_hours: float | None = None
    time_mode: str | None = None
    offset_source: str | None = None
    accessible_symbols: tuple[str, ...] = ()
    missing_symbols: tuple[str, ...] = ()
    error: str | None = None
    last_tick_time: datetime | None = None
    checked_at: datetime | None = None

    @property
    def is_ready(self) -> bool:
        return self.status is DataSourceStatus.READY

    @property
    def is_live_data(self) -> bool:
        return self.status in {
            DataSourceStatus.READY,
            DataSourceStatus.CONNECTED,
            DataSourceStatus.MARKET_CLOSED,
            DataSourceStatus.STALE_DATA,
        }


@dataclass(slots=True)
class DataQuality:
    """Point-in-time data-quality assessment."""

    score: float  # 0..1
    reasons: list[str] = field(default_factory=list)
    tick_count: int = 0
    candle_count: int = 0
    last_tick_age_seconds: float | None = None
    stale: bool = False
    insufficient_history: bool = False
    invalid_rows: int = 0

    @property
    def acceptable(self) -> bool:
        return self.score >= 0.8 and not self.stale and not self.insufficient_history

    def add_reason(self, reason: str) -> None:
        if reason not in self.reasons:
            self.reasons.append(reason)
