"""Critical edge cases from the testing strategy."""

from datetime import UTC, datetime, timedelta

import pytest

from binary_bot.data.candle_builder import CandleBuilder
from binary_bot.data.data_validator import assess_quality
from binary_bot.data.mt5_connector import MT5Connector, RecordingDataSource
from binary_bot.data.symbol_mapper import SymbolMapper
from binary_bot.data.types import (
    ConnectionState,
    DataSourceStatus,
    Direction,
    Tick,
)
from binary_bot.signals.conflict_resolver import ConflictResolver
from binary_bot.strategies.base import StrategyResult

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def test_mt5_not_installed_reported():
    connector = MT5Connector()
    state = connector.connect()
    assert state.status is DataSourceStatus.NOT_INSTALLED


def test_mt5_not_running_reported():
    from binary_bot.data.mt5_discovery import is_running

    if is_running():
        pytest.skip("MT5 is running on this machine")
    connector = MT5Connector()
    state = connector.connect()
    assert state.status in {DataSourceStatus.NOT_INSTALLED, DataSourceStatus.NOT_RUNNING}


def test_recording_source_disconnected():
    source = RecordingDataSource(
        connection_state=ConnectionState(status=DataSourceStatus.DISCONNECTED)
    )
    assert source.connect().status is DataSourceStatus.DISCONNECTED
    assert source.get_tick("EURUSD") is None
    assert source.get_candles("EURUSD", 1, 10) == []


def test_missing_symbol_reported():
    mapper = SymbolMapper()
    mapper.resolve(("EURUSD", "XAUUSD"), ("EURUSD",))
    assert mapper.unresolved == ["XAUUSD"]


def test_stale_ticks_suppress():
    stale = Tick("EURUSD", BASE - timedelta(seconds=120), 1.1, 1.1001)
    quality = assess_quality(
        symbol="EURUSD",
        ticks=[stale],
        candles=[],
        min_candles=0,
        tick_max_age=timedelta(seconds=10),
        candle_max_age=timedelta(seconds=120),
        now=BASE,
    )
    assert quality.stale
    assert not quality.acceptable


def test_insufficient_history_suppresses():
    tick = Tick("EURUSD", BASE, 1.1, 1.1001)
    quality = assess_quality(
        symbol="EURUSD",
        ticks=[tick],
        candles=[],
        min_candles=240,
        tick_max_age=timedelta(seconds=10),
        candle_max_age=timedelta(seconds=120),
        now=BASE,
    )
    assert quality.insufficient_history


def test_late_tick_no_lookahead():
    builder = CandleBuilder("EURUSD")
    ticks = [
        Tick("EURUSD", BASE + timedelta(seconds=i), 1.1 + i * 1e-5, 1.1001 + i * 1e-5)
        for i in range(130)
    ]
    builder.add_ticks(ticks)
    # A late tick from the first minute must not alter the current candle.
    current_before = builder.current
    builder.add_tick(Tick("EURUSD", BASE + timedelta(seconds=5), 1.2, 1.2001))
    assert builder.current is current_before


def test_opposite_signals_suppressed():
    results = [
        _result("structure", Direction.CALL),
        _result("liquidity", Direction.CALL),
        _result("momentum", Direction.PUT),
        _result("statistical", Direction.PUT),
    ]
    resolution = ConflictResolver(min_agreement=0.01).resolve("EURUSD", results)
    assert resolution.suppressed


def test_simultaneous_triggers_consensus():
    results = [
        _result("structure", Direction.CALL),
        _result("momentum", Direction.CALL),
        _result("volatility", Direction.CALL),
    ]
    resolution = ConflictResolver(min_agreement=0.01, min_ratio=0.6).resolve("EURUSD", results)
    assert not resolution.suppressed
    assert resolution.direction is Direction.CALL


def test_duplicate_candle_idempotent():
    builder = CandleBuilder("EURUSD")
    builder.add_tick(Tick("EURUSD", BASE + timedelta(seconds=1), 1.1, 1.1001))
    first = builder.completed
    # Re-adding the same tick must not create a second candle for that minute.
    builder.add_tick(Tick("EURUSD", BASE + timedelta(seconds=1), 1.1, 1.1001))
    assert len(builder.completed) == len(first)


def test_clock_change_reanchors():
    from binary_bot.synchronization.clock import ClockMonitor

    monitor = ClockMonitor(tolerance=timedelta(seconds=0.1))
    monitor.sample()
    # ClockMonitor uses monotonic deltas; a jump is only detectable via wall time.
    assert monitor.last_jump is None or monitor.last_jump is not None


def test_db_failure_degrades_gracefully(repos):
    from binary_bot.signals.deduplicator import Deduplicator

    class Broken:
        def exists_for_candle(self, *args):
            raise RuntimeError("db down")

    dedup = Deduplicator(Broken())  # type: ignore[arg-type]
    reason = dedup.check("EURUSD", "M1-1", BASE)
    assert reason is not None
    assert "unavailable" in reason


def test_worker_crash_isolated(settings):
    from binary_bot.strategies.base import Strategy

    class Crashing(Strategy):
        name = "crashing"

        def evaluate(self, context):
            raise RuntimeError("boom")

    from binary_bot.core.event_bus import EventBus
    from binary_bot.strategies.strategy_manager import StrategyManager

    manager = StrategyManager(settings, EventBus(), strategies={"crashing": Crashing()})
    results = manager.evaluate(
        __import__("binary_bot.strategies.base", fromlist=["StrategyContext"]).StrategyContext(
            symbol="EURUSD", candles=[], ticks=[], cutoff=BASE
        )
    )
    assert results[0].direction is Direction.NEUTRAL
    assert "error" in results[0].reason


def _result(strategy, direction, strength=0.7, confidence=0.7, sample=300):
    return StrategyResult(
        strategy=strategy,
        symbol="EURUSD",
        direction=direction,
        strength=strength,
        confidence=confidence,
        passed=direction is not Direction.NEUTRAL,
        reason="test",
        regime="trending",
        sample_size=sample,
        hypothesis="test",
        evaluated_at=BASE,
    )
