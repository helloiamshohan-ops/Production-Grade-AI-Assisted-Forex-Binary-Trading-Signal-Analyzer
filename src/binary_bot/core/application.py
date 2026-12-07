"""Application orchestrator.

Wires configuration, logging, storage, market data, strategy evaluation, the
candle scheduler, the signal pipeline, health and diagnostics. The GUI drives
this class; it can also run headless for tests and research.
"""

from __future__ import annotations

import threading
from datetime import timedelta
from pathlib import Path

from binary_bot.config.validation import validate_settings
from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import (
    ConnectionChanged,
    HealthChanged,
    SignalPublished,
    SignalSuppressed,
)
from binary_bot.data.market_feed import MarketFeed
from binary_bot.data.mt5_connector import MarketDataSource, MT5Connector
from binary_bot.data.reconnect import ReconnectManager
from binary_bot.data.symbol_mapper import SymbolMapper
from binary_bot.data.synthetic_feed import SyntheticDataSource
from binary_bot.data.types import ConnectionState, DataSourceStatus
from binary_bot.monitoring.beta_log import BetaSignalLogger
from binary_bot.monitoring.diagnostics import DiagnosticsCollector
from binary_bot.monitoring.health import HealthMonitor
from binary_bot.monitoring.metrics import MetricsRegistry
from binary_bot.signals.deduplicator import Deduplicator
from binary_bot.signals.generator import SignalGenerator
from binary_bot.signals.outcomes import OutcomeResolver
from binary_bot.signals.publisher import SignalPublisher
from binary_bot.signals.validator import SignalValidator
from binary_bot.storage.database import Database
from binary_bot.storage.models import EVENT_REJECTED, EVENT_SUPPRESSED
from binary_bot.storage.repositories import RepositorySet
from binary_bot.strategies.strategy_manager import StrategyManager
from binary_bot.synchronization.candle_scheduler import CandleScheduler
from binary_bot.utils.logging import configure_logging, get_logger
from binary_bot.utils.paths import ensure_runtime_dirs
from binary_bot.utils.time_utils import candle_id, floor_minute, utc_now

log = get_logger("core.application", "lifecycle")


class Application:
    def __init__(self, settings, *, headless: bool = False) -> None:
        self.settings = settings
        self.headless = headless
        self.event_bus = EventBus()
        self.metrics = MetricsRegistry()
        self.diagnostics = DiagnosticsCollector()
        self.health = HealthMonitor()
        self._source: MarketDataSource | None = None
        self._feed: MarketFeed | None = None
        self._manager: StrategyManager | None = None
        self._scheduler: CandleScheduler | None = None
        self._publisher: SignalPublisher | None = None
        self._outcomes: OutcomeResolver | None = None
        self._reconnect: ReconnectManager | None = None
        self._beta: BetaSignalLogger | None = None
        self._pending_events: dict[tuple[str, str], str] = {}
        self._events_lock = threading.Lock()
        self._db: Database | None = None
        self._repos: RepositorySet | None = None
        self._symbol_mapper = SymbolMapper(settings.mt5.symbol_overrides)
        self._broker_symbols: dict[str, str] = {}
        self._symbol_infos: dict[str, object] = {}
        self._connection: ConnectionState | None = None
        self._running = False
        self._lock = threading.RLock()

    # -- properties ---------------------------------------------------------- #
    @property
    def repositories(self) -> RepositorySet | None:
        return self._repos

    @property
    def feed(self) -> MarketFeed | None:
        return self._feed

    @property
    def manager(self) -> StrategyManager | None:
        return self._manager

    @property
    def publisher(self) -> SignalPublisher | None:
        return self._publisher

    @property
    def beta_logger(self) -> BetaSignalLogger | None:
        return self._beta

    @property
    def scheduler(self) -> CandleScheduler | None:
        return self._scheduler

    @property
    def connection(self) -> ConnectionState | None:
        return self._connection

    @property
    def running(self) -> bool:
        return self._running

    # -- lifecycle ----------------------------------------------------------- #
    def start(self) -> ConnectionState:
        with self._lock:
            if self._running:
                return self._connection or ConnectionState(DataSourceStatus.UNKNOWN)
            warnings = validate_settings(self.settings)
            for warning in warnings:
                log.warning("Config: %s", warning)
                self.diagnostics.record("config", warning)

            configure_logging(
                level=self.settings.logging.level,
                log_dir=ensure_runtime_dirs()["logs"],
                max_bytes=self.settings.logging.max_bytes,
                backup_count=self.settings.logging.backup_count,
                console=self.settings.logging.console,
                json_file=self.settings.logging.json_file,
            )
            self._db = Database(
                self.settings.storage.db_path,
                busy_timeout_ms=self.settings.storage.busy_timeout_ms,
            )
            if not self._db.integrity_check():
                self.health.set("database", False, "integrity check failed", persistent=True)
                raise RuntimeError("database integrity check failed")
            self._repos = RepositorySet(self._db)
            self.health.set("database", True, "connected", persistent=True, schema=self._db.schema_version())
            self._beta = BetaSignalLogger(
                self._repos,
                source="synthetic" if self.settings.is_synthetic else "mt5",
            )

            self._source = self._create_source()
            self._connection = self._source.connect()
            self.health.from_connection(self._connection)
            self.event_bus.publish(ConnectionChanged(self._connection))
            if self._connection.error:
                self.diagnostics.record(
                    "mt5", f"connection problem: {self._connection.error}"
                )

            self._manager = StrategyManager(self.settings, self.event_bus)
            self._publisher = SignalPublisher(
                self.settings,
                self._repos,
                self.event_bus,
                validator=SignalValidator(self.settings),
                deduplicator=Deduplicator(
                    self._repos.signals,
                    cooldown=timedelta(seconds=self.settings.signals.cooldown_seconds),
                ),
            )
            self.event_bus.subscribe(SignalSuppressed, self._on_suppressed)
            self.event_bus.subscribe(SignalPublished, self._on_published)
            self.event_bus.subscribe(ConnectionChanged, self._on_connection_changed)

            if self._connection.status in {
                DataSourceStatus.READY,
                DataSourceStatus.CONNECTED,
                DataSourceStatus.MARKET_CLOSED,
            }:
                self._start_engine()
            else:
                self.health.set("engine", False, f"data source {self._connection.status.value}", persistent=True)

            self._outcomes = OutcomeResolver(
                self._repos,
                self.event_bus,
                lambda symbol: self._feed.context(symbol) if self._feed else None,
            )
            self._outcomes.start()
            self._reconnect = ReconnectManager(
                self.settings,
                self._source,
                self.event_bus,
                self.health,
                on_recovered=self._on_recovered,
                on_live_state=self._on_live_connection,
            )
            self._reconnect.start()

            self._running = True
            self.event_bus.publish(HealthChanged("application", True, "started"))
            log.info("Application started (source=%s)", self.settings.data_source.source)
            return self._connection

    def _start_engine(self) -> None:
        """Wire symbols, readers, warm-up history and the candle scheduler."""
        assert self._source is not None
        self._prepare_symbols()
        self._feed = MarketFeed(self._source, self.settings, self.event_bus)
        self._feed.start(self._symbol_infos, self._broker_symbols)  # type: ignore[arg-type]
        self._warm_up()
        self._scheduler = CandleScheduler(
            clock=self._clock(),
            symbols=self.settings.symbols,
            state_provider=lambda symbol: self._feed.context(symbol) if self._feed else None,
            precompute=self._precompute,
            publish=self._publish,
            event_bus=self.event_bus,
            precompute_lead=timedelta(seconds=3.0),
            max_publication_latency=timedelta(
                seconds=self.settings.signals.max_publication_latency_seconds
            ),
        )
        self._scheduler.start()
        self.health.set("engine", True, "monitoring started", persistent=True)

    def _on_live_connection(self, state) -> None:
        """Refresh the cached connection state while the feed is live.

        The GUI renders the MT5 page from the connection snapshot; without this it
        would show the one-shot startup state forever (blank Last tick,
        stale offset). Publishes no event: the feed is healthy, nothing else
        should react.
        """
        with self._lock:
            if self._running:
                self._connection = state

    def _on_recovered(self) -> None:
        """Re-wire symbols/history after the reconnect manager restores the feed."""
        with self._lock:
            if not self._running:
                return
            try:
                self._connection = self._source.connection_state() if self._source else None
                if self._feed is None:
                    if self._connection is not None and self._connection.status in {
                        DataSourceStatus.READY,
                        DataSourceStatus.CONNECTED,
                        DataSourceStatus.MARKET_CLOSED,
                    }:
                        self._start_engine()
                else:
                    self._prepare_symbols()
                    self._warm_up()
            except Exception:  # noqa: BLE001
                log.exception("Post-reconnect recovery failed")

    def _on_connection_changed(self, event: ConnectionChanged) -> None:
        self._connection = event.state
        self.health.from_connection(event.state)

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            log.info("Application stopping")
            # Stand down first so a reconnect callback cannot restart the engine
            # while it is being torn down.
            self._running = False
            reconnect = self._reconnect
            outcomes = self._outcomes
            self._reconnect = None
            self._outcomes = None

        if reconnect is not None:
            reconnect.stop()
        if outcomes is not None:
            outcomes.stop()

        with self._lock:
            if self._scheduler is not None:
                self._scheduler.stop()
            if self._feed is not None:
                self._feed.stop()
            if self._source is not None:
                self._source.disconnect()
            try:
                if self._db is not None:
                    self._db.trim(self.settings.storage.retain_days)
            except Exception:  # noqa: BLE001
                log.exception("Retention trim failed")
            self.event_bus.publish(HealthChanged("application", False, "stopped"))
            log.info("Application stopped")

        if reconnect is not None:
            reconnect.join(timeout=5.0)
        if outcomes is not None:
            outcomes.join(timeout=5.0)

    # -- internals ----------------------------------------------------------- #
    def _clock(self):
        from binary_bot.synchronization.clock import SystemClock

        return SystemClock()

    def _create_source(self) -> MarketDataSource:
        if self.settings.is_synthetic:
            log.warning("Using SYNTHETIC data source (development only)")
            self.diagnostics.record(
                "data_source", "synthetic source active - not real market data"
            )
            return SyntheticDataSource(
                self.settings.symbols,
                volatility=self.settings.data_source.synthetic_volatility,
                seed=self.settings.data_source.synthetic_seed,
                start_prices={
                    symbol: self.settings.data_source.synthetic_start_price
                    for symbol in self.settings.symbols
                },
            )
        return MT5Connector(
            terminal_path=self.settings.mt5.terminal_path,
            timeout=self.settings.mt5.connection_timeout,
            auto_start=self.settings.mt5.auto_start,
            auto_start_approved=self.settings.mt5.auto_start_approved,
            server_utc_offset_hours=self.settings.mt5.server_utc_offset_hours,
            broker_dst_rule=self.settings.mt5.broker_dst_rule or None,
        )

    def _prepare_symbols(self) -> None:
        assert self._source is not None
        discovered = self._source.discover_symbols(self.settings.symbols)
        available = tuple(
            sorted(
                {
                    info.broker_symbol
                    for info in discovered.values()
                }
            )
        )
        resolved = self._symbol_mapper.resolve(self.settings.symbols, available)
        self._broker_symbols = resolved
        for canonical, info in discovered.items():
            if canonical in resolved:
                info.broker_symbol = resolved[canonical]
                self._symbol_infos[canonical] = info
        # Subscribe each resolved pair to tick streaming. Without this MT5 may
        # not deliver ticks for symbols absent from Market Watch.
        selected = 0
        for broker in resolved.values():
            try:
                if self._source.select_symbol(broker):
                    selected += 1
            except Exception:  # noqa: BLE001
                log.exception("symbol_select failed for %s", broker)
        if selected < len(resolved):
            self.diagnostics.record(
                "symbols",
                f"subscribed {selected}/{len(resolved)} pairs to tick streaming",
            )

        missing = self._symbol_mapper.unresolved
        if missing:
            self.diagnostics.record(
                "symbols", f"unresolved symbols: {', '.join(missing)}"
            )
            self.health.set("symbols", False, f"missing: {', '.join(missing)}", persistent=True)
        else:
            self.health.set("symbols", True, f"{len(resolved)} pairs mapped", persistent=True)

    def _warm_up(self) -> None:
        if self._feed is None:
            return
        now = floor_minute(utc_now())
        for symbol in self.settings.symbols:
            context = self._feed.context(symbol)
            if context is None:
                continue
            loaded = self._feed.warm_up_history(
                symbol, self.settings.mt5.history_lookback_candles
            )
            if context is not None:
                # Keep only completed candles; the current partial is rebuilt from ticks.
                with context._lock:
                    context.candles = type(context.candles)(
                        c for c in context.candles if c.time < now
                    )
            if loaded == 0:
                context.missing_reason = "history unavailable"
                self.diagnostics.record("history", f"{symbol}: no history loaded")

    def _precompute(self, symbol: str, boundary, cutoff):
        if self._feed is None or self._manager is None:
            return None
        context = self._feed.context(symbol)
        if context is None:
            return None
        results = self._manager.evaluate_symbol(symbol, context, cutoff)
        quality = context.quality.score if context.quality else 0.0
        generator = SignalGenerator(self.settings)
        candidate = generator.generate(
            symbol,
            results,
            regime=context.regime,
            data_quality=quality,
            prepared_at=self._clock().now(),
            cutoff=cutoff,
        )
        if candidate is not None and self._beta is not None:
            event_id = self._beta.record_candidate(
                pair=symbol,
                boundary=boundary,
                cutoff=cutoff,
                candidate=candidate,
                results=results,
                regime=context.regime,
                data_quality=quality,
            )
            if event_id is not None:
                with self._events_lock:
                    self._pending_events[(symbol, candle_id(boundary))] = event_id
        return candidate

    def _publish(self, symbol: str, boundary, candidate, observed) -> None:
        if self._feed is None or self._publisher is None:
            return
        context = self._feed.context(symbol)
        if context is None:
            return
        self._publisher.publish(
            symbol, boundary, candidate, observed, context, regime=context.regime
        )

    def _on_suppressed(self, event: SignalSuppressed) -> None:
        self.diagnostics.suppression(event.symbol, event.candle_id, event.reason)
        self.metrics.incr("signals_suppressed")
        if self._beta is None:
            return
        with self._events_lock:
            event_id = self._pending_events.pop((event.symbol, event.candle_id), None)
        if event_id is not None:
            status = EVENT_REJECTED if event.kind == "rejected" else EVENT_SUPPRESSED
            self._beta.record_rejection(
                event_id=event_id, status=status, reason=event.reason
            )

    def _on_published(self, event: SignalPublished) -> None:
        self.metrics.incr("signals_published")
        if self._beta is None:
            return
        with self._events_lock:
            event_id = self._pending_events.pop((event.symbol, event.candle_id), None)
        if event_id is None:
            return
        if event.entry_price is None or event.expiry_time is None:
            return
        self._beta.record_publication(
            event_id=event_id,
            signal_id=event.signal_id,
            publication_latency_ms=event.publication_latency_ms or 0.0,
            entry_price=event.entry_price,
            entry_time=event.published_at,
            expiry_time=event.expiry_time,
        )

    # -- snapshots ----------------------------------------------------------- #
    def snapshot(self) -> dict[str, object]:
        contexts: dict[str, dict] = {}
        freshest_tick = None
        if self._feed is not None:
            for symbol, context in self._feed.contexts.items():
                contexts[symbol] = context.snapshot()
                tick_time = context.last_tick_time
                if tick_time is not None and (
                    freshest_tick is None or tick_time > freshest_tick
                ):
                    freshest_tick = tick_time
        connection = self._connection
        if (
            connection is not None
            and freshest_tick is not None
            and (
                connection.last_tick_time is None
                or freshest_tick > connection.last_tick_time
            )
        ):
            # The connector probe inside connection_state() checks an arbitrary
            # broker symbol and may never yield a usable tick (e.g. an index or
            # illiquid instrument first in symbols_get()). The GUI's "Last tick
            # (UTC)" must reflect ticks actually accepted from the subscribed
            # pairs, which the feed contexts track. Overlay a display copy;
            # the cached detection state itself is untouched.
            from dataclasses import replace as _dc_replace

            connection = _dc_replace(connection, last_tick_time=freshest_tick)
        return {
            "running": self._running,
            "connection": connection,
            "symbols": contexts,
            "broker_symbols": dict(self._broker_symbols),
            "health": self.health.snapshot(),
            "metrics": self.metrics.snapshot(),
            "source": self.settings.data_source.source,
        }

    # -- maintenance --------------------------------------------------------- #
    def export_diagnostics(self, destination: Path | None = None) -> Path:
        return self.diagnostics.export(destination, repositories=self._repos)

    def backup_database(self) -> Path:
        if self._db is None:
            raise RuntimeError("database not initialised")
        return self._db.backup()
