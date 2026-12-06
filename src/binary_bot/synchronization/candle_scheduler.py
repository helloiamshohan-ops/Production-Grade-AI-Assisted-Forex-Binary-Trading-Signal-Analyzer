"""One-minute candle scheduler.

Responsibilities:
- Pre-compute signal candidates *before* each M1 boundary using only data
  available before that boundary.
- Publish when a new M1 candle is actually observed (tick-driven), recording
  true latency.
- Suppress when synchronisation cannot be confirmed (no tick at the boundary),
  when the boundary is missed, or when the Windows clock jumps.

The scheduler never invents a candle or an opening price. If no tick confirms
the boundary, the signal is suppressed with a reason.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import SignalSuppressed
from binary_bot.data.market_feed_observer import FeedObserver
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import Candle, Tick
from binary_bot.synchronization.clock import Clock, ClockMonitor
from binary_bot.synchronization.latency_monitor import LatencyMonitor, LatencySample
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import floor_minute

log = get_logger("synchronization.candle_scheduler", "sync")


class StateProvider(Protocol):
    def __call__(self, symbol: str) -> SymbolContext | None: ...


@dataclass
class _SymbolSchedule:
    symbol: str
    prepared_boundary: datetime | None = None
    prepared_at: datetime | None = None
    payload: Any = None
    ready: bool = False
    analysis_lock: threading.Lock = field(default_factory=threading.Lock)
    last_published_boundary: datetime | None = None
    suppressed_count: int = 0


class CandleScheduler(FeedObserver):
    """Boundary scheduler for a set of symbols."""

    def __init__(
        self,
        *,
        clock: Clock,
        symbols: tuple[str, ...],
        state_provider: StateProvider,
        precompute: Callable[[str, datetime, datetime], Any],
        publish: Callable[[str, datetime, Any, datetime], None],
        event_bus: EventBus,
        latency_monitor: LatencyMonitor | None = None,
        precompute_lead: timedelta = timedelta(seconds=3.0),
        max_publication_latency: timedelta = timedelta(seconds=8.0),
        tick_interval: float = 0.1,
        max_workers: int = 5,
        suppress_callback: Callable[[str, datetime, str], None] | None = None,
    ) -> None:
        self._clock = clock
        self._symbols = tuple(symbols)
        self._provider = state_provider
        self._precompute = precompute
        self._publish = publish
        self._bus = event_bus
        self._latency = latency_monitor or LatencyMonitor()
        self._lead = precompute_lead
        self._max_latency = max_publication_latency
        self._tick_interval = tick_interval
        self._suppress_callback = suppress_callback
        self._states = {symbol: _SymbolSchedule(symbol) for symbol in symbols}
        self._clock_monitor = ClockMonitor()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="precompute"
        )
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_minute: dict[str, datetime] = {}
        self._processed_candles: set[tuple[str, str]] = set()
        self._lock = threading.Lock()

    # -- observer hooks ------------------------------------------------------ #
    def on_tick(self, symbol: str, tick: Tick) -> None:
        minute = floor_minute(tick.time)
        with self._lock:
            previous = self._last_minute.get(symbol)
            self._last_minute[symbol] = max(minute, previous) if previous else minute

    def on_candle_completed(self, symbol: str, candle: Candle) -> None:
        key = (symbol, candle.time.isoformat())
        with self._lock:
            if key in self._processed_candles:
                return
            self._processed_candles.add(key)
            if len(self._processed_candles) > 10000:
                self._processed_candles.clear()

    # -- lifecycle ----------------------------------------------------------- #
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="candle-scheduler", daemon=True)
        self._thread.start()
        log.info("Candle scheduler started for %s", self._symbols)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout)
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._thread = None
        log.info("Candle scheduler stopped")

    # -- deterministic tick (also used by tests) ----------------------------- #
    def run_once(self) -> int:
        """Run one scheduling pass. Returns the number of actions taken."""
        actions = 0
        jump = self._clock_monitor.sample()
        if jump is not None:
            log.warning("Clock jump detected (%s); re-anchoring scheduler", jump)
            self._reanchor()
        now = self._clock.now()
        for symbol in self._symbols:
            if self._process_symbol(symbol, now):
                actions += 1
        return actions

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception:  # noqa: BLE001 - scheduler must never die silently
                log.exception("Scheduler pass failed")
            self._stop_event.wait(self._tick_interval)

    # -- core ---------------------------------------------------------------- #
    def _process_symbol(self, symbol: str, now: datetime) -> bool:
        context = self._provider(symbol)
        if context is None:
            return False
        last_tick = context.last_tick_time
        if last_tick is None:
            return False
        minute = floor_minute(last_tick)
        state = self._states[symbol]

        # Anchor the boundary to what was prepared; otherwise derive it from the
        # last observed tick. Recomputing from the latest tick after the candle
        # has started would shift the boundary and orphan the prepared payload.
        if state.prepared_boundary is not None:
            boundary = state.prepared_boundary
        else:
            boundary = minute + timedelta(minutes=1)
            if now < boundary - self._lead:
                return False
            self._start_precompute(symbol, boundary, now, state)
            return True

        # Prepared for this boundary, but the precompute job may still be running.
        if not state.ready:
            if now > boundary + self._max_latency:
                # Wait (bounded) for the analysis to finish, then decide.
                if state.analysis_lock.acquire(timeout=self._max_latency.total_seconds()):
                    state.analysis_lock.release()
                if state.ready:
                    pass  # fall through and publish with true latency
                else:
                    self._do_suppress(
                        symbol, boundary, "analysis did not complete before publication window", state
                    )
                    return True
            else:
                return False

        if minute >= boundary:
            observed = max(last_tick, boundary)
            self._do_publish(symbol, boundary, state, observed, now)
            return True
        if now > boundary + self._max_latency:
            self._do_suppress(
                symbol,
                boundary,
                f"no tick observed within {self._max_latency.total_seconds():.0f}s of boundary",
                state,
            )
            return True
        return False

    def _start_precompute(
        self, symbol: str, boundary: datetime, now: datetime, state: _SymbolSchedule
    ) -> None:
        if not state.analysis_lock.acquire(blocking=False):
            log.warning("Analysis still running for %s; boundary %s deferred", symbol, boundary)
            state.suppressed_count += 1
            self._do_suppress(symbol, boundary, "analysis still running at boundary", state)
            return
        cutoff = boundary - timedelta(minutes=1)
        state.prepared_boundary = boundary
        state.prepared_at = now
        state.payload = None
        state.ready = False

        def job() -> None:
            try:
                payload = self._precompute(symbol, boundary, cutoff)
                state.payload = payload
            except Exception:  # noqa: BLE001
                log.exception("Precompute failed for %s @ %s", symbol, boundary)
                state.payload = None
            finally:
                state.ready = True
                state.analysis_lock.release()

        self._executor.submit(job)
        log.debug("Scheduled precompute for %s boundary %s", symbol, boundary)

    def _do_publish(
        self,
        symbol: str,
        boundary: datetime,
        state: _SymbolSchedule,
        observed: datetime,
        now: datetime,
    ) -> None:
        payload = state.payload
        self._publish(symbol, boundary, payload, observed)
        self._latency.record(
            LatencySample(
                symbol=symbol,
                boundary=boundary,
                prepared_at=state.prepared_at or now,
                published_at=now,
                observed_candle_time=observed,
                price_observed_at=observed,
                expected_boundary=boundary,
            )
        )
        state.last_published_boundary = boundary
        state.prepared_boundary = None
        state.prepared_at = None
        state.payload = None
        state.ready = False

    def _do_suppress(
        self, symbol: str, boundary: datetime, reason: str, state: _SymbolSchedule
    ) -> None:
        state.suppressed_count += 1
        state.prepared_boundary = None
        state.prepared_at = None
        state.payload = None
        state.ready = False
        log.info("Suppressed %s @ %s: %s", symbol, boundary, reason)
        self._bus.publish(
            SignalSuppressed(
                symbol=symbol,
                candle_id=f"M1-{boundary:%Y%m%dT%H%M}Z",
                reason=reason,
            )
        )
        if self._suppress_callback is not None:
            self._suppress_callback(symbol, boundary, reason)

    def _reanchor(self) -> None:
        with self._lock:
            for state in self._states.values():
                state.prepared_boundary = None
                state.prepared_at = None
                state.payload = None
                state.ready = False
            self._last_minute.clear()

    # -- introspection ------------------------------------------------------- #
    def schedule_state(self, symbol: str) -> dict[str, Any]:
        state = self._states[symbol]
        return {
            "symbol": symbol,
            "prepared_boundary": state.prepared_boundary,
            "last_published_boundary": state.last_published_boundary,
            "suppressed_count": state.suppressed_count,
        }

    @property
    def latency(self) -> LatencyMonitor:
        return self._latency
