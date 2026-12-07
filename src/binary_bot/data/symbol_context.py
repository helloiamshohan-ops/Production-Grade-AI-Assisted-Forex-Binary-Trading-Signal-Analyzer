"""Per-symbol monitoring context.

Each of the five pairs owns one ``SymbolContext``. Contexts never share mutable
state, which is what guarantees a slow analysis on one pair cannot block the
others.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from binary_bot.data.candle_builder import CandleBuilder
from binary_bot.data.types import Candle, DataQuality, Direction, SymbolInfo, Tick


@dataclass
class SymbolContext:
    symbol: str
    info: SymbolInfo | None = None
    ticks: deque[Tick] = field(default_factory=lambda: deque(maxlen=5000))
    candles: deque[Candle] = field(default_factory=lambda: deque(maxlen=5000))
    builder: CandleBuilder | None = None
    current_candle: Candle | None = None
    regime: str = "unknown"
    direction: Direction = Direction.NEUTRAL
    indicator_state: dict[str, Any] = field(default_factory=dict)
    strategy_results: dict[str, Any] = field(default_factory=dict)
    last_signal_candle_id: str | None = None
    quality: DataQuality | None = None
    last_analysis_time: datetime | None = None
    last_tick_time: datetime | None = None
    last_price: float | None = None
    missing_reason: str | None = None
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def __post_init__(self) -> None:
        if self.builder is None:
            self.builder = CandleBuilder(self.symbol)

    @property
    def ready(self) -> bool:
        return self.quality is not None and self.quality.acceptable

    def snapshot(self) -> dict[str, Any]:
        """Thread-safe shallow snapshot for the GUI."""
        with self._lock:
            return {
                "symbol": self.symbol,
                "price": self.last_price,
                "last_tick_time": self.last_tick_time,
                "last_analysis_time": self.last_analysis_time,
                "regime": self.regime,
                "direction": self.direction.value,
                "current_candle_time": self.current_candle.time if self.current_candle else None,
                "candle_count": len(self.candles),
                "tick_count": len(self.ticks),
                "quality": self.quality,
                "strategy_results": dict(self.strategy_results),
                "last_signal_candle_id": self.last_signal_candle_id,
                "missing_reason": self.missing_reason,
                "ready": self.ready,
            }
