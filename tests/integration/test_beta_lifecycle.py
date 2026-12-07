"""End-to-end beta lifecycle: candidate -> published -> resolved / unresolved."""

from datetime import timedelta

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import SignalSuppressed
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import Direction, Tick
from binary_bot.monitoring.beta_log import BetaSignalLogger
from binary_bot.signals.models import SignalCandidate
from binary_bot.signals.outcomes import OutcomeResolver
from binary_bot.signals.publisher import SignalPublisher
from binary_bot.storage.models import (
    EVENT_PUBLISHED,
    EVENT_REJECTED,
    EVENT_RESOLVED,
    EVENT_UNRESOLVED,
)
from binary_bot.strategies.base import StrategyResult
from tests.conftest import make_candles


def _result(strategy: str = "structure", *, sample: int = 300) -> StrategyResult:
    return StrategyResult(
        strategy=strategy,
        symbol="EURUSD",
        direction=Direction.CALL,
        strength=0.8,
        confidence=0.8,
        passed=True,
        reason="test",
        regime="trending",
        sample_size=sample,
        hypothesis="test",
        evidence={"sample_size": sample},
    )


def _candidate(boundary, *, quality: float = 0.95) -> SignalCandidate:
    return SignalCandidate(
        symbol="EURUSD",
        direction=Direction.CALL,
        triggered_strategy="structure",
        supporting_strategies=("momentum",),
        strength=0.8,
        confidence=0.8,
        regime="trending",
        explanation="test",
        data_quality=quality,
        results=[_result()],
        prepared_at=boundary,
        cutoff=boundary,
    )


def _context(candles, *, price: float | None = None) -> SymbolContext:
    context = SymbolContext(symbol="EURUSD")
    context.candles.extend(candles)
    context.last_tick_time = candles[-1].time
    # ``last_price`` is the last observed tick price, i.e. the entry reference
    # for the next contract. Defaults to the final candle close.
    context.last_price = candles[-1].close if price is None else price
    return context


def test_candidate_published_then_resolved(settings, repos):
    candles = make_candles(300)
    boundary = candles[-1].time
    context = _context(candles)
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
    published = publisher.publish(
        "EURUSD", boundary, candidate, boundary, context, regime="trending"
    )
    assert published is not None
    logger.record_publication(
        event_id=event_id,
        signal_id=published.id,
        publication_latency_ms=published.publication_latency_ms or 0.0,
        entry_price=published.entry_price or 0.0,
        entry_time=published.entry_time or boundary,
        expiry_time=published.expiry_time or boundary,
    )
    assert repos.events.get(event_id).status == EVENT_PUBLISHED

    expiry = published.expiry_time
    assert expiry is not None
    entry = context.last_price
    assert entry is not None
    context.ticks.append(
        Tick("EURUSD", expiry + timedelta(seconds=2), entry + 0.01, entry + 0.0101, volume=1.0)
    )
    resolver = OutcomeResolver(repos, EventBus(), lambda symbol: context)
    assert resolver.run_once(now=expiry + timedelta(seconds=30)) == 1

    event = repos.events.get(event_id)
    assert event.status == EVENT_RESOLVED
    assert event.outcome == "win"  # CALL above the entry reference price
    assert event.exit_price == entry + 0.01


def test_candidate_rejected_by_validator_is_recorded(settings, repos):
    candles = make_candles(300)
    boundary = candles[-1].time
    context = _context(candles)
    candidate = _candidate(boundary, quality=0.2)

    logger = BetaSignalLogger(repos, source="mt5")
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=boundary,
        cutoff=boundary,
        candidate=candidate,
        results=candidate.results,
        regime="trending",
        data_quality=candidate.data_quality,
    )
    assert event_id is not None

    bus = EventBus()
    suppressed: list[SignalSuppressed] = []
    bus.subscribe(SignalSuppressed, suppressed.append)
    publisher = SignalPublisher(settings, repos, bus)
    assert (
        publisher.publish("EURUSD", boundary, candidate, boundary, context, regime="trending")
        is None
    )
    assert suppressed and suppressed[0].kind == "rejected"
    logger.record_rejection(
        event_id=event_id, status=EVENT_REJECTED, reason="data quality 0.20 < 0.80"
    )
    event = repos.events.get(event_id)
    assert event.status == EVENT_REJECTED
    assert "data quality" in (event.reason or "")


def test_duplicate_publication_emits_suppressed_kind(settings, repos):
    candles = make_candles(300)
    boundary = candles[-1].time
    context = _context(candles)
    candidate = _candidate(boundary)

    bus = EventBus()
    suppressed: list[SignalSuppressed] = []
    bus.subscribe(SignalSuppressed, suppressed.append)
    publisher = SignalPublisher(settings, repos, bus)
    assert publisher.publish("EURUSD", boundary, candidate, boundary, context, regime="trending")
    assert publisher.publish("EURUSD", boundary, candidate, boundary, context, regime="trending") is None
    assert suppressed and suppressed[-1].kind == "suppressed"


def test_published_without_observable_tick_is_unresolved(settings, repos):
    candles = make_candles(300)
    boundary = candles[-1].time
    context = _context(candles)
    candidate = _candidate(boundary)

    logger = BetaSignalLogger(repos, source="mt5")
    event_id = logger.record_candidate(
        pair="EURUSD",
        boundary=boundary,
        cutoff=boundary,
        candidate=candidate,
        results=candidate.results,
        regime="trending",
        data_quality=candidate.data_quality,
    )
    publisher = SignalPublisher(settings, repos, EventBus())
    published = publisher.publish(
        "EURUSD", boundary, candidate, boundary, context, regime="trending"
    )
    assert published is not None
    logger.record_publication(
        event_id=event_id,
        signal_id=published.id,
        publication_latency_ms=0.0,
        entry_price=published.entry_price or 0.0,
        entry_time=boundary,
        expiry_time=published.expiry_time or boundary,
    )

    resolver = OutcomeResolver(repos, EventBus(), lambda symbol: context)
    assert resolver.run_once(now=boundary + timedelta(minutes=5)) == 0
    assert repos.events.get(event_id).status == EVENT_UNRESOLVED
