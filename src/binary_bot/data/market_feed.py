"""Live market-data feed.

One reader thread per symbol keeps the five pairs independent. Readers only
touch their own ``SymbolContext`` and the event bus; they never run strategy
code. Bounded deques prevent unbounded memory growth.
"""

from __future__ import annotations

import threading
import time
from datetime import timedelta

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import CandleCompleted, CandleStarted, ConnectionChanged, TickReceived
from binary_bot.data.data_validator import assess_quality, validate_tick
from binary_bot.data.market_feed_observer import FeedObserver
from binary_bot.data.mt5_connector import MarketDataSource
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import Candle, ConnectionState, DataSourceStatus, SymbolInfo, Tick
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import utc_now

log = get_logger("data.market_feed", "market")


class SymbolReader(threading.Thread):
    """Polls one symbol and maintains its context."""

    def __init__(
        self,
        context: SymbolContext,
        source: MarketDataSource,
        broker_symbol: str,
        event_bus: EventBus,
        *,
        poll_interval: float = 0.5,
        observer: FeedObserver | None = None,
    ) -> None:
        super().__init__(name=f"reader-{context.symbol}", daemon=True)
        self._context = context
        self._source = source
        self._broker_symbol = broker_symbol
        self._bus = event_bus
        self._poll_interval = poll_interval
        self._observer = observer
        self._stop_event = threading.Event()
        self._error_count = 0
        self._quality_interval = 5.0
        self._last_quality = 0.0

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        log.info("Reader started for %s (%s)", self._context.symbol, self._broker_symbol)
        while not self._stop_event.is_set():
            try:
                self._poll_once()
            except Exception as exc:  # noqa: BLE001 - isolate reader failures
                self._error_count += 1
                self._context.missing_reason = f"reader error: {exc}"
                log.exception("Reader %s failed", self._context.symbol)
                self._bus.publish(
                    ConnectionChanged(
                        ConnectionState(
                            status=DataSourceStatus.ERROR,
                            error=f"{self._context.symbol}: {exc}",
                        )
                    )
                )
            self._stop_event.wait(self._poll_interval)
        log.info("Reader stopped for %s", self._context.symbol)

    def _poll_once(self) -> None:
        tick = self._source.get_tick(self._broker_symbol)
        now = utc_now()
        if tick is None:
            self._context.missing_reason = "no tick returned"
            return

        report = validate_tick(tick, now=now)
        if not report.valid:
            self._context.missing_reason = f"invalid tick: {report.reason}"
            log.debug("Rejected tick for %s: %s", self._context.symbol, report.reason)
            return

        ctx = self._context
        with ctx._lock:
            ctx.ticks.append(tick)
            ctx.last_tick_time = tick.time
            ctx.last_price = tick.bid
            ctx.missing_reason = None

            if ctx.builder is not None:
                completed = ctx.builder.add_tick(tick)
                for candle in completed:
                    ctx.candles.append(candle)
                    self._bus.publish(
                        CandleCompleted(
                            symbol=ctx.symbol,
                            candle=candle,
                            completed_at=now,
                        )
                    )
                new_current = ctx.builder.current
                if new_current is not None and (
                    ctx.current_candle is None or new_current.time != ctx.current_candle.time
                ):
                    ctx.current_candle = new_current
                    self._bus.publish(CandleStarted(symbol=ctx.symbol, candle=new_current))

        self._bus.publish(TickReceived(symbol=ctx.symbol, tick=tick))
        if self._observer is not None:
            self._observer.on_tick(ctx.symbol, tick)

        if now.timestamp() - self._last_quality >= self._quality_interval:
            self._refresh_quality(now)

    def _refresh_quality(self, now) -> None:
        from binary_bot.config.defaults import CANDLE_MAX_AGE, MIN_HISTORY_CANDLES, TICK_MAX_AGE

        ctx = self._context
        with ctx._lock:
            ticks = list(ctx.ticks)[-2000:]
            candles = list(ctx.candles)[-MIN_HISTORY_CANDLES * 2 :]
        quality = assess_quality(
            symbol=ctx.symbol,
            ticks=ticks,
            candles=candles,
            min_candles=MIN_HISTORY_CANDLES,
            tick_max_age=TICK_MAX_AGE,
            candle_max_age=CANDLE_MAX_AGE,
            now=now,
        )
        with ctx._lock:
            ctx.quality = quality


class MarketFeed:
    """Owns per-symbol contexts and reader threads."""

    def __init__(
        self,
        source: MarketDataSource,
        settings,
        event_bus: EventBus,
        *,
        observer: FeedObserver | None = None,
    ) -> None:
        self._source = source
        self._settings = settings
        self._bus = event_bus
        self._observer = observer
        self._contexts: dict[str, SymbolContext] = {}
        self._readers: dict[str, SymbolReader] = {}
        self._broker_symbols: dict[str, str] = {}
        self._lock = threading.RLock()
        self._running = False

    # -- lifecycle ----------------------------------------------------------- #
    def start(self, symbol_infos: dict[str, SymbolInfo], broker_symbols: dict[str, str]) -> None:
        with self._lock:
            if self._running:
                return
            for canonical, info in symbol_infos.items():
                broker = broker_symbols.get(canonical, canonical)
                context = SymbolContext(symbol=canonical, info=info)
                self._contexts[canonical] = context
                self._broker_symbols[canonical] = broker
                reader = SymbolReader(
                    context=context,
                    source=self._source,
                    broker_symbol=broker,
                    event_bus=self._bus,
                    observer=self._observer,
                )
                self._readers[canonical] = reader
                reader.start()
            self._running = True
            log.info("Market feed started for %d symbols", len(symbol_infos))

    def stop(self, timeout: float = 5.0) -> None:
        with self._lock:
            readers = list(self._readers.values())
        for reader in readers:
            reader.stop()
        for reader in readers:
            reader.join(timeout=timeout)
        with self._lock:
            self._running = False
        log.info("Market feed stopped")

    @property
    def running(self) -> bool:
        return self._running

    def context(self, symbol: str) -> SymbolContext | None:
        return self._contexts.get(symbol)

    @property
    def contexts(self) -> dict[str, SymbolContext]:
        with self._lock:
            return dict(self._contexts)

    def broker_symbol(self, symbol: str) -> str | None:
        return self._broker_symbols.get(symbol)

    def warm_up_history(self, symbol: str, count: int) -> int:
        """Load historical M1 candles into a context. Returns number loaded."""
        from binary_bot.data.historical_data import HistoricalDataLoader

        context = self._contexts.get(symbol)
        if context is None:
            return 0
        broker = self._broker_symbols.get(symbol, symbol)
        loader = HistoricalDataLoader(self._source)
        try:
            result = loader.load(broker, count=count)
        except Exception:  # noqa: BLE001
            log.exception("History warm-up failed for %s", symbol)
            context.missing_reason = "history load failed"
            return 0
        with context._lock:
            for candle in result.candles:
                context.candles.append(candle)
        log.info("Warmed up %s with %d candles", symbol, result.returned)
        return result.returned
