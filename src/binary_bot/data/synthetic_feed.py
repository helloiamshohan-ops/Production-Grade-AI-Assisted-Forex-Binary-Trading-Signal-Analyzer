"""Deterministic synthetic market data.

**Development and testing only.** This source is explicitly labelled
``source="synthetic"`` and is rejected by configuration validation unless
``signals.allow_synthetic_source`` is enabled. It must never be used to make a
live-looking claim.
"""

from __future__ import annotations

import math
import random
from datetime import datetime, timedelta

from binary_bot.data.mt5_connector import MarketDataSource
from binary_bot.data.types import Candle, ConnectionState, DataSourceStatus, SymbolInfo, Tick
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, floor_minute, utc_now

log = get_logger("data.synthetic_feed", "market")

_DEFAULT_PRICES = {
    "EURUSD": 1.1000,
    "GBPUSD": 1.2700,
    "USDJPY": 151.00,
    "USDCHF": 0.8800,
    "AUDUSD": 0.6600,
}


class SyntheticDataSource(MarketDataSource):
    """Geometric random-walk tick generator with a virtual clock."""

    name = "synthetic"

    def __init__(
        self,
        symbols: tuple[str, ...],
        *,
        start_prices: dict[str, float] | None = None,
        volatility: float = 0.0002,
        seed: int = 42,
        start_time: datetime | None = None,
        tick_step_seconds: float = 1.0,
        spread: float = 0.00010,
        history_candles: int = 300,
    ) -> None:
        self.symbols = tuple(symbols)
        self._prices = dict(_DEFAULT_PRICES)
        if start_prices:
            self._prices.update({k.upper(): float(v) for k, v in start_prices.items()})
        self._volatility = float(volatility)
        self._seed = int(seed)
        self._tick_step = float(tick_step_seconds)
        self._spread = float(spread)
        self._start_time = floor_minute(start_time or utc_now())
        self._history_candles = int(history_candles)
        self._rng = random.Random(self._seed)
        self._virtual_time = self._start_time
        self._current: dict[str, float] = {
            s: self._prices.get(s, 1.0) for s in self.symbols
        }
        self._history: dict[str, list[Candle]] = {}
        self._precomputed_ticks: dict[str, list[Tick]] = {}
        self._tick_index: dict[str, int] = {s: 0 for s in self.symbols}
        self._prepare()

    # -- preparation --------------------------------------------------------- #
    def _prepare(self) -> None:
        for symbol in self.symbols:
            self._generate_history(symbol)

    def _generate_history(self, symbol: str) -> None:
        stable_seed = self._seed + sum(ord(c) for c in symbol)
        rng = random.Random(stable_seed)
        candles: list[Candle] = []
        ticks: list[Tick] = []
        price = self._prices.get(symbol, 1.0)
        minute = self._start_time
        for _ in range(self._history_candles):
            open_price = price
            high = low = price
            for _ in range(60):
                change = rng.gauss(0.0, self._volatility)
                price = max(1e-5, price * math.exp(change))
                high = max(high, price)
                low = min(low, price)
                tick_time = minute + timedelta(seconds=len(ticks) % 60)
                bid = price
                ask = price + self._spread
                ticks.append(
                    Tick(symbol, tick_time, bid, ask, volume=1.0, spread=self._spread, source=self.name)
                )
            candles.append(
                Candle(
                    symbol=symbol,
                    time=minute,
                    open=open_price,
                    high=high,
                    low=low,
                    close=price,
                    tick_volume=60.0,
                    spread=self._spread,
                    source=self.name,
                )
            )
            minute -= timedelta(minutes=1)
        candles.sort(key=lambda c: c.time)
        ticks.sort(key=lambda t: t.time)
        self._history[symbol] = candles
        self._precomputed_ticks[symbol] = ticks
        self._current[symbol] = price
        # Virtual clock starts at the last generated candle's minute (i.e. now).
        self._virtual_time = max(self._virtual_time, candles[-1].time)

    # -- MarketDataSource ---------------------------------------------------- #
    def connect(self) -> ConnectionState:
        return ConnectionState(
            status=DataSourceStatus.READY,
            terminal_path=None,
            terminal_version="synthetic",
            accessible_symbols=self.symbols,
            checked_at=utc_now(),
        )

    def disconnect(self) -> None:
        log.debug("Synthetic source disconnected")

    def connection_state(self) -> ConnectionState:
        return self.connect()

    def discover_symbols(self, canonicals: tuple[str, ...]) -> dict[str, SymbolInfo]:
        result: dict[str, SymbolInfo] = {}
        for symbol in canonicals:
            result[symbol] = SymbolInfo(
                canonical=symbol,
                broker_symbol=symbol,
                digits=5,
                point=1e-5,
                tick_size=1e-5,
                tick_value=1.0,
                description="synthetic (development only)",
                supported=True,
            )
        return result

    def get_tick(self, symbol: str) -> Tick | None:
        if symbol not in self._current:
            return None
        change = self._rng.gauss(0.0, self._volatility)
        price = max(1e-5, self._current[symbol] * math.exp(change))
        self._current[symbol] = price
        tick = Tick(
            symbol=symbol,
            time=self._virtual_time,
            bid=price,
            ask=price + self._spread,
            volume=1.0,
            spread=self._spread,
            source=self.name,
        )
        self._virtual_time += timedelta(seconds=self._tick_step)
        return tick

    def get_ticks_range(self, symbol: str, start: datetime, end: datetime) -> list[Tick]:
        start_utc = as_utc(start)
        end_utc = as_utc(end)
        ticks = self._precomputed_ticks.get(symbol, [])
        return [t for t in ticks if start_utc <= as_utc(t.time) <= end_utc]

    def get_candles(self, symbol: str, timeframe_minutes: int, count: int) -> list[Candle]:
        if timeframe_minutes != 1:
            raise ValueError("synthetic source supports M1 only")
        return self._history.get(symbol, [])[-count:]

    @property
    def is_synthetic(self) -> bool:
        return True
