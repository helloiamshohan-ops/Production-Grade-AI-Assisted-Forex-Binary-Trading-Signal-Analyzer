"""Controlled-beta stability tests.

These tests exercise the scenarios the Windows beta run will see in production:
a long-running five-pair monitoring session, missing or delayed ticks,
duplicate boundary events, connection loss and recovery, database backup,
corruption and restart, unresolved outcomes, and graceful shutdown.

Everything here runs on synthetic fixtures or recording doubles; live MT5
sessions are validated on Windows per docs/WINDOWS_BETA_VALIDATION.md. GUI
responsiveness is approximated here by a snapshot-poll time budget (the Qt
event loop itself cannot be imported in this environment); the real GUI check
lives in the Windows validation runbook.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest

from binary_bot.core.application import Application
from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import ConnectionChanged
from binary_bot.data.data_validator import assess_quality, validate_tick
from binary_bot.data.market_feed import SymbolReader
from binary_bot.data.mt5_connector import RecordingDataSource
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import (
    Candle,
    ConnectionState,
    DataSourceStatus,
    Direction,
    Tick,
)
from binary_bot.monitoring.beta_log import BetaSignalLogger
from binary_bot.monitoring.health import HealthMonitor
from binary_bot.signals.models import SignalCandidate
from binary_bot.signals.outcomes import OutcomeResolver
from binary_bot.signals.publisher import SignalPublisher
from binary_bot.storage.database import Database
from binary_bot.storage.models import EVENT_UNRESOLVED
from binary_bot.storage.repositories import RepositorySet
from binary_bot.strategies.base import StrategyResult
from binary_bot.synchronization.candle_scheduler import CandleScheduler
from tests.conftest import make_candles

BASE = datetime(2026, 1, 1, tzinfo=UTC)
FIVE_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD")


# --------------------------------------------------------------------------- #
# Five-pair long-running monitoring
# --------------------------------------------------------------------------- #
@pytest.mark.integration
def test_five_pair_monitoring_runs_and_stops_cleanly(synthetic_settings, tmp_path):
    synthetic_settings = synthetic_settings.model_copy(
        update={
            "storage": synthetic_settings.storage.model_copy(
                update={"db_path": tmp_path / "beta.db"}
            )
        }
    )
    app = Application(synthetic_settings)
    connection = app.start()
    assert connection.status.value == "ready"
    try:
        time.sleep(2.0)
        snapshot = app.snapshot()
        assert snapshot["running"] is True
        assert tuple(sorted(snapshot["symbols"])) == tuple(sorted(FIVE_PAIRS))
        for symbol, context in snapshot["symbols"].items():
            assert context["symbol"] == symbol
            assert context["tick_count"] > 0
        # The beta logger must be labelled with the synthetic source.
        assert app.beta_logger is not None
        assert app.beta_logger.source == "synthetic"
    finally:
        app.stop()
    assert app.running is False
    # Idempotent shutdown: stopping again must not raise or hang.
    app.stop()
    assert app.running is False


@pytest.mark.integration
def test_five_pair_snapshot_poll_budget(synthetic_settings, tmp_path):
    """Proxy for GUI poll responsiveness: snapshot() must stay cheap.

    The Qt loop is validated on Windows; here we assert the data behind the
    GUI poll cannot block it for longer than the inter-poll interval.
    """
    synthetic_settings = synthetic_settings.model_copy(
        update={
            "storage": synthetic_settings.storage.model_copy(
                update={"db_path": tmp_path / "beta_poll.db"}
            )
        }
    )
    app = Application(synthetic_settings)
    app.start()
    try:
        time.sleep(1.0)
        start = time.perf_counter()
        for _ in range(20):
            app.snapshot()
        elapsed = (time.perf_counter() - start) / 20
        assert elapsed < 0.25, f"snapshot() too slow: {elapsed:.3f}s per call"
    finally:
        app.stop()


# --------------------------------------------------------------------------- #
# Missing and delayed ticks
# --------------------------------------------------------------------------- #
@pytest.mark.integration
def test_missing_ticks_mark_context_missing_and_block_feed():
    source = RecordingDataSource(
        connection_state=ConnectionState(status=DataSourceStatus.READY)
    )
    context = SymbolContext(symbol="EURUSD")
    reader = SymbolReader(context, source, "EURUSD", EventBus(), poll_interval=0.05)
    reader.start()
    time.sleep(0.2)
    reader.stop()
    reader.join(timeout=2.0)
    assert context.last_tick_time is None
    assert context.missing_reason == "no tick returned"


def test_delayed_tick_fails_freshness_gate():
    reference = datetime.now(UTC)
    delayed = Tick("EURUSD", reference - timedelta(seconds=120), 1.1, 1.1001)
    quality = assess_quality(
        symbol="EURUSD",
        ticks=[delayed],
        candles=[],
        min_candles=0,
        tick_max_age=timedelta(seconds=10),
        candle_max_age=timedelta(seconds=120),
        now=reference,
    )
    assert quality.stale
    assert not quality.acceptable


def test_delayed_but_valid_tick_is_accepted_flagged_stale_risk():
    reference = datetime.now(UTC)
    # A 7-second-old tick is inside the 10s hard limit: valid, but graded.
    tick = Tick("EURUSD", reference - timedelta(seconds=7), 1.1, 1.1001)
    assert validate_tick(tick, now=reference).valid
    quality = assess_quality(
        symbol="EURUSD",
        ticks=[tick],
        candles=[],
        min_candles=0,
        tick_max_age=timedelta(seconds=10),
        candle_max_age=timedelta(seconds=120),
        now=reference,
    )
    assert not quality.stale
    assert quality.score < 1.0  # approaching-limit penalty recorded


# --------------------------------------------------------------------------- #
# Duplicate boundary events
# --------------------------------------------------------------------------- #
def _scheduler_with_capture() -> CandleScheduler:
    from binary_bot.synchronization.clock import SystemClock

    captured: list[tuple] = []
    scheduler = CandleScheduler(
        clock=SystemClock(),  # never run the thread; hooks are called directly
        symbols=("EURUSD",),
        state_provider=lambda symbol: None,
        precompute=lambda symbol, boundary, cutoff: None,
        publish=lambda *args: captured.append(args),
        event_bus=EventBus(),
    )
    return scheduler


def test_duplicate_candle_completed_events_are_idempotent():
    scheduler = _scheduler_with_capture()
    candle = Candle(
        "EURUSD", BASE, 1.1, 1.1002, 1.0998, 1.1001, tick_volume=60.0
    )
    scheduler.on_candle_completed("EURUSD", candle)
    scheduler.on_candle_completed("EURUSD", candle)
    scheduler.on_candle_completed("EURUSD", candle)
    assert len(scheduler._processed_candles) == 1


def test_duplicate_publication_for_same_candle_is_suppressed(settings, repos):
    candles = make_candles(300)
    boundary = candles[-1].time
    context = SymbolContext(symbol="EURUSD")
    context.candles.extend(candles)
    context.last_tick_time = boundary
    context.last_price = candles[-1].close
    candidate = SignalCandidate(
        symbol="EURUSD",
        direction=Direction.CALL,
        triggered_strategy="structure",
        supporting_strategies=(),
        strength=0.8,
        confidence=0.8,
        regime="trending",
        explanation="dup test",
        data_quality=0.95,
        results=[
            StrategyResult(
                strategy="structure",
                symbol="EURUSD",
                direction=Direction.CALL,
                strength=0.8,
                confidence=0.8,
                passed=True,
                reason="test",
                regime="trending",
                sample_size=300,
                hypothesis="test",
                evidence={"sample_size": 300},
            )
        ],
        prepared_at=boundary,
        cutoff=boundary,
    )
    publisher = SignalPublisher(settings, repos, EventBus())
    first = publisher.publish("EURUSD", boundary, candidate, boundary, context, regime="trending")
    second = publisher.publish("EURUSD", boundary, candidate, boundary, context, regime="trending")
    assert first is not None
    assert second is None  # deduplicator rejects the replay
    rows = repos.signals.list_signals(pair="EURUSD", limit=10)
    assert len([r for r in rows if r.candle_id == first.candle_id]) == 1


# --------------------------------------------------------------------------- #
# Database backup / corruption / recovery
# --------------------------------------------------------------------------- #
def test_backup_restore_roundtrip_preserves_data(repos, db, tmp_path):
    candles = make_candles(2)
    from binary_bot.storage.models import SignalRecord

    record = SignalRecord(
        id="sig-backup-test",
        pair="EURUSD",
        direction="CALL",
        status="PUBLISHED",
        signal_time=candles[0].time,
        candle_time=candles[0].time,
        candle_id="M1-20260101T0000Z",
        entry_price=1.1,
        expiry_time=candles[0].time + timedelta(seconds=60),
        source="synthetic",
        created_at=candles[0].time,
    )
    repos.signals.insert(record)
    backup_path = db.backup(tmp_path / "backup.db")
    scratch = Database(tmp_path / "restored.db")
    try:
        scratch.initialize()
        scratch.restore(backup_path)
        restored = RepositorySet(scratch)
        assert scratch.integrity_check()
        found = restored.signals.get("sig-backup-test")
        assert found is not None
        assert found.direction == "CALL"
    finally:
        scratch.close()


def test_corrupted_database_fails_loudly(tmp_path):
    """A garbage database must never be opened silently."""
    from binary_bot.core.exceptions import DatabaseError

    broken = tmp_path / "broken.db"
    broken.write_bytes(b"this is definitely not a sqlite database" * 64)
    # Construction itself must refuse to open the garbage file.
    with pytest.raises(DatabaseError):
        Database(broken)


# --------------------------------------------------------------------------- #
# Connection loss and recovery
# --------------------------------------------------------------------------- #
class _FlapSource:
    """Fails ``fail_times`` connects, then reports a healthy connection."""

    def __init__(self, fail_times: int) -> None:
        self._fail_times = fail_times
        self.calls = 0
        self._state = ConnectionState(status=DataSourceStatus.DISCONNECTED, error="down")

    def connect(self) -> ConnectionState:
        self.calls += 1
        if self.calls <= self._fail_times:
            return self._state
        self._state = ConnectionState(status=DataSourceStatus.READY)
        return self._state

    def connection_state(self) -> ConnectionState:
        return self._state

    def disconnect(self) -> None:
        self._state = ConnectionState(status=DataSourceStatus.DISCONNECTED)


def test_reconnect_publishes_transitions_and_recovers(settings):
    from binary_bot.data.reconnect import ReconnectManager

    bus = EventBus()
    events: list[DataSourceStatus] = []
    bus.subscribe(ConnectionChanged, lambda event: events.append(event.state.status))
    recovered: list[bool] = []
    source = _FlapSource(fail_times=2)
    manager = ReconnectManager(
        settings,
        source,  # type: ignore[arg-type] - duck-typed supervision target
        bus,
        HealthMonitor(),
        poll_interval=0.01,
        on_recovered=lambda: recovered.append(True),
    )
    manager.step()
    manager.step()
    manager.step()  # third call succeeds
    assert source.calls == 3
    assert recovered == [True]
    assert DataSourceStatus.READY in events


# --------------------------------------------------------------------------- #
# Outcomes and graceful shutdown
# --------------------------------------------------------------------------- #
def _candidate(boundary: datetime) -> SignalCandidate:
    return SignalCandidate(
        symbol="EURUSD",
        direction=Direction.CALL,
        triggered_strategy="structure",
        supporting_strategies=(),
        strength=0.8,
        confidence=0.8,
        regime="trending",
        explanation="unresolved test",
        data_quality=0.95,
        results=[
            StrategyResult(
                strategy="structure",
                symbol="EURUSD",
                direction=Direction.CALL,
                strength=0.8,
                confidence=0.8,
                passed=True,
                reason="test",
                regime="trending",
                sample_size=300,
                hypothesis="test",
                evidence={"sample_size": 300},
            )
        ],
        prepared_at=boundary,
        cutoff=boundary,
    )


def test_unresolved_stays_unresolved_when_no_post_expiry_tick(settings, repos):
    candles = make_candles(300)
    boundary = candles[-1].time
    context = SymbolContext(symbol="EURUSD")
    context.candles.extend(candles)
    context.last_tick_time = boundary
    context.last_price = candles[-1].close
    # A tick that exists but is *before* expiry must not settle the contract.
    context.ticks.append(
        Tick("EURUSD", boundary + timedelta(seconds=5), context.last_price, context.last_price + 0.0001)
    )
    candidate = _candidate(boundary)

    logger = BetaSignalLogger(repos, source="mt5")
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=boundary,
        cutoff=boundary - timedelta(minutes=1),
        candidate=candidate,
        results=candidate.results,
        regime="trending",
        data_quality=candidate.data_quality,
    )
    assert event_id is not None
    publisher = SignalPublisher(settings, repos, EventBus())
    published = publisher.publish("EURUSD", boundary, candidate, boundary, context, regime="trending")
    assert published is not None
    logger.record_publication(
        event_id=event_id,
        signal_id=published.id,
        publication_latency_ms=published.publication_latency_ms or 0.0,
        entry_price=published.entry_price or 0.0,
        entry_time=published.entry_time or boundary,
        expiry_time=published.expiry_time or boundary,
    )

    resolver = OutcomeResolver(repos, EventBus(), lambda symbol: context)
    assert resolver.run_once(now=boundary + timedelta(seconds=120)) == 0
    assert repos.events.get(event_id).status == EVENT_UNRESOLVED


@pytest.mark.integration
def test_graceful_shutdown_when_signal_never_resolves(synthetic_settings, tmp_path):
    """An open (unresolved) beta event must not block shutdown."""
    synthetic_settings = synthetic_settings.model_copy(
        update={
            "storage": synthetic_settings.storage.model_copy(
                update={"db_path": tmp_path / "beta_shutdown.db"}
            )
        }
    )
    app = Application(synthetic_settings)
    app.start()
    time.sleep(0.5)
    app.stop()  # must return promptly and leave the app stopped
    assert app.running is False
    # Re-stop is a no-op, not an error.
    app.stop()
