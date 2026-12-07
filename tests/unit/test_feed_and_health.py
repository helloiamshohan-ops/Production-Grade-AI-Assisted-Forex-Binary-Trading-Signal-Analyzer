"""Feed self-heal wiring and health-freshness behaviour.

Deterministic; no wall clock, no threads (readers are driven via
``_poll_once``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from binary_bot.core.event_bus import EventBus
from binary_bot.data.market_feed import SymbolReader
from binary_bot.data.mt5_connector import RecordingDataSource
from binary_bot.data.reconnect import ReconnectManager
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import ConnectionState, DataSourceStatus, Tick
from binary_bot.monitoring.health import HealthMonitor

NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)


class _FutureTickSource(RecordingDataSource):
    """Always hands the feed a tick hours in the future (broker clock)."""

    def __init__(self, tick: Tick) -> None:
        super().__init__(connection_state=ConnectionState(status=DataSourceStatus.CONNECTED))
        self._tick = tick
        self.refresh_requests = 0

    def get_tick(self, symbol: str) -> Tick | None:
        return self._tick

    def request_offset_refresh(self) -> None:
        self.refresh_requests += 1


def _future_tick() -> Tick:
    return Tick("EURUSD", datetime.now(UTC) + timedelta(hours=2), 1.1, 1.1002, spread=0.0002)


def test_future_rejection_requests_offset_refresh():
    source = _FutureTickSource(_future_tick())
    context = SymbolContext(symbol="EURUSD")
    reader = SymbolReader(
        context=context,
        source=source,
        broker_symbol="EURUSD",
        event_bus=EventBus(),
        tick_diagnostics=False,
    )
    reader._poll_once()
    assert context.missing_reason == "invalid tick: future timestamp"
    assert source.refresh_requests == 1
    # No price made it into the context; nothing fabricated.
    assert context.last_price is None
    assert len(context.ticks) == 0


def test_future_rejection_also_logs_diagnostic_when_enabled(caplog):
    import logging

    source = _FutureTickSource(_future_tick())
    context = SymbolContext(symbol="EURUSD")
    reader = SymbolReader(
        context=context,
        source=source,
        broker_symbol="EURUSD",
        event_bus=EventBus(),
        tick_diagnostics=True,
    )
    records: list[str] = []

    class ListHandler(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    target = logging.getLogger("binary_bot.data.tick_diagnostics")
    handler = ListHandler()
    previous = target.level
    target.setLevel(logging.INFO)
    target.addHandler(handler)
    try:
        reader._poll_once()
    finally:
        target.removeHandler(handler)
        target.setLevel(previous)

    assert len(records) == 1
    assert "result=rejected" in records[0]
    assert "reason=future timestamp" in records[0]
    assert "symbol=EURUSD" in records[0]


def test_health_persistent_components_do_not_decay():
    monitor = HealthMonitor(stale_after_seconds=0.1)
    monitor.set("engine", True, "monitoring started", persistent=True)
    assert monitor.overall_healthy()
    # Wait far past the stale threshold; the one-shot verdict must stand.
    import time

    time.sleep(0.15)
    assert monitor.overall_healthy()
    assert monitor.snapshot()["stale"] == []


def test_health_live_components_decay_without_refresh():
    monitor = HealthMonitor(stale_after_seconds=0.1)
    monitor.set("mt5", True, "connected")
    import time

    time.sleep(0.15)
    assert not monitor.overall_healthy()
    assert monitor.snapshot()["stale"] == ["mt5"]


def test_reconnect_live_step_refreshes_mt5_health(settings):
    class _LiveSource(RecordingDataSource):
        pass

    source = _LiveSource(connection_state=ConnectionState(status=DataSourceStatus.CONNECTED))
    monitor = HealthMonitor(stale_after_seconds=60.0)
    manager = ReconnectManager(settings, source, EventBus(), monitor, poll_interval=5.0)
    assert manager.step() == 5.0
    snapshot = monitor.snapshot()
    mt5 = snapshot["components"].get("mt5")
    assert mt5 is not None
    assert mt5["healthy"] is True
    assert snapshot["stale"] == []
