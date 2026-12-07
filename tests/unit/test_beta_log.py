"""Regression tests for the controlled-beta signal event log."""

from datetime import UTC, datetime, timedelta

from binary_bot.data.types import Direction
from binary_bot.monitoring.beta_log import BetaSignalLogger
from binary_bot.signals.models import SignalCandidate
from binary_bot.storage.models import (
    EVENT_CANDIDATE,
    EVENT_PUBLISHED,
    EVENT_REJECTED,
    EVENT_RESOLVED,
    EVENT_SUPPRESSED,
    EVENT_UNRESOLVED,
)
from binary_bot.strategies.base import StrategyResult

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _result(strategy: str = "structure", *, passed: bool = True) -> StrategyResult:
    return StrategyResult(
        strategy=strategy,
        symbol="EURUSD",
        direction=Direction.CALL if passed else Direction.NEUTRAL,
        strength=0.7,
        confidence=0.7,
        passed=passed,
        reason="test",
        regime="trending",
        sample_size=300,
        hypothesis="test",
        evaluated_at=BASE,
        evidence={"sample_size": 300},
    )


def _candidate() -> SignalCandidate:
    return SignalCandidate(
        symbol="EURUSD",
        direction=Direction.CALL,
        triggered_strategy="structure",
        supporting_strategies=("momentum",),
        strength=0.8,
        confidence=0.8,
        regime="trending",
        explanation="test candidate",
        data_quality=0.95,
        results=[_result()],
        prepared_at=BASE,
        cutoff=BASE,
    )


def _logger(repos, source="mt5"):
    return BetaSignalLogger(repos, source=source)


def test_schema_v2_creates_event_tables(db):
    assert db.schema_version() == 2
    tables = {
        row["name"]
        for row in db.query("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"signal_events", "strategy_evaluation_events"} <= tables


def test_record_candidate_persists_event_and_evaluations(repos):
    logger = _logger(repos)
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=BASE,
        cutoff=BASE - timedelta(minutes=1),
        candidate=_candidate(),
        results=[_result(), _result("momentum", passed=False)],
        regime="trending",
        data_quality=0.95,
    )
    assert event_id is not None
    event = repos.events.get(event_id)
    assert event is not None
    assert event.status == EVENT_CANDIDATE
    assert event.source == "mt5"
    assert event.direction == "CALL"
    assert event.regime == "trending"
    assert event.data_quality == 0.95
    assert event.triggered_strategy == "structure"
    assert event.supporting_strategies == ("momentum",)
    evaluations = repos.evaluation_events.list_for_event(event_id)
    assert {item.strategy for item in evaluations} == {"structure", "momentum"}
    assert all(item.candle_id == event.candle_id for item in evaluations)


def test_publication_and_outcome_lifecycle(repos):
    logger = _logger(repos)
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=BASE,
        cutoff=BASE - timedelta(minutes=1),
        candidate=_candidate(),
        results=[_result()],
        regime="trending",
        data_quality=0.95,
    )
    assert event_id is not None
    logger.record_publication(
        event_id=event_id,
        signal_id="sig-1",
        publication_latency_ms=120.0,
        entry_price=1.10,
        entry_time=BASE,
        expiry_time=BASE + timedelta(seconds=60),
    )
    event = repos.events.get(event_id)
    assert event is not None
    assert event.status == EVENT_PUBLISHED
    assert event.signal_id == "sig-1"
    assert event.entry_price == 1.10
    assert event.publication_latency_ms == 120.0

    assert (
        repos.events.update_outcome(
            "sig-1",
            outcome="win",
            exit_price=1.12,
            exit_time=BASE + timedelta(seconds=61),
            resolved_at=BASE + timedelta(seconds=90),
        )
        is True
    )
    event = repos.events.get(event_id)
    assert event is not None
    assert event.status == EVENT_RESOLVED
    assert event.outcome == "win"
    assert event.exit_price == 1.12


def test_rejection_records_reason(repos):
    logger = _logger(repos)
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=BASE,
        cutoff=BASE,
        candidate=_candidate(),
        results=[_result()],
        regime="trending",
        data_quality=0.95,
    )
    assert event_id is not None
    logger.record_rejection(
        event_id=event_id, status=EVENT_REJECTED, reason="data quality 0.2 < 0.8"
    )
    event = repos.events.get(event_id)
    assert event is not None
    assert event.status == EVENT_REJECTED
    assert "data quality" in (event.reason or "")


def test_unresolved_then_resolved(repos):
    logger = _logger(repos)
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=BASE,
        cutoff=BASE,
        candidate=_candidate(),
        results=[_result()],
        regime="trending",
        data_quality=0.95,
    )
    assert event_id is not None
    logger.record_publication(
        event_id=event_id,
        signal_id="sig-2",
        publication_latency_ms=10.0,
        entry_price=1.10,
        entry_time=BASE,
        expiry_time=BASE + timedelta(seconds=60),
    )
    assert repos.events.mark_unresolved("sig-2", checked_at=BASE + timedelta(seconds=90)) is True
    assert repos.events.get(event_id).status == EVENT_UNRESOLVED
    # Idempotent: already flagged, so a second mark is a no-op.
    assert repos.events.mark_unresolved("sig-2", checked_at=BASE + timedelta(seconds=95)) is False
    repos.events.update_outcome(
        "sig-2",
        outcome="loss",
        exit_price=1.09,
        exit_time=BASE + timedelta(seconds=62),
        resolved_at=BASE + timedelta(seconds=100),
    )
    assert repos.events.get(event_id).status == EVENT_RESOLVED


def test_suppressed_status_supported(repos):
    logger = _logger(repos)
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=BASE,
        cutoff=BASE,
        candidate=_candidate(),
        results=[_result()],
        regime="trending",
        data_quality=0.95,
    )
    assert event_id is not None
    logger.record_rejection(
        event_id=event_id, status=EVENT_SUPPRESSED, reason="no tick observed at boundary"
    )
    assert repos.events.get(event_id).status == EVENT_SUPPRESSED


def test_sources_are_kept_separate(repos):
    mt5 = _logger(repos, source="mt5")
    synthetic = _logger(repos, source="synthetic")
    for logger, pair in ((mt5, "EURUSD"), (synthetic, "GBPUSD")):
        candidate = _candidate()
        candidate.symbol = pair
        logger.record_candidate(
            pair=pair,
            boundary=BASE,
            cutoff=BASE,
            candidate=candidate,
            results=[_result()],
            regime="trending",
            data_quality=0.95,
        )
    assert repos.events.distinct_sources() == ["mt5", "synthetic"]
    mt5_events = repos.events.list_events(source="mt5")
    assert len(mt5_events) == 1 and mt5_events[0].pair == "EURUSD"
    counts = repos.events.count_by_status(source="synthetic")
    assert counts == {EVENT_CANDIDATE: 1}


def test_logging_failure_is_contained(repos):
    class Broken:
        def insert(self, *args, **kwargs):
            raise RuntimeError("db down")

        def insert_many(self, *args, **kwargs):
            raise RuntimeError("db down")

    logger = BetaSignalLogger(
        type("R", (), {"events": Broken(), "evaluation_events": Broken()})(),
        source="mt5",
    )
    assert (
        logger.record_candidate(
            pair="EURUSD",
            boundary=BASE,
            cutoff=BASE,
            candidate=_candidate(),
            results=[_result()],
            regime="trending",
            data_quality=0.95,
        )
        is None
    )
