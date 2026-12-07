"""Regression tests for live outcome resolution (audit finding: FR-3.8)."""

from datetime import UTC, datetime, timedelta

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import SignalResolved
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import Tick
from binary_bot.signals.outcomes import OutcomeResolver
from binary_bot.storage.models import SignalRecord

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _tick(moment: datetime, bid: float) -> Tick:
    return Tick("EURUSD", moment, bid, bid + 0.0001, volume=1.0, spread=0.0001)


def _signal(
    repos,
    *,
    signal_id: str = "sig-1",
    entry_price: float = 1.10,
    expiry: datetime | None = None,
    direction: str = "CALL",
    pair: str = "EURUSD",
) -> SignalRecord:
    record = SignalRecord(
        id=signal_id,
        pair=pair,
        direction=direction,
        status="PUBLISHED",
        signal_time=BASE,
        candle_time=BASE,
        candle_id=f"M1-{signal_id}",
        entry_price=entry_price,
        entry_time=BASE,
        expiry_time=expiry or BASE + timedelta(seconds=60),
        created_at=BASE,
    )
    repos.signals.insert(record)
    return record


def _resolver(repos, context):
    return OutcomeResolver(
        repos, EventBus(), lambda symbol: context if symbol == "EURUSD" else None
    )


def test_resolver_settles_on_first_observable_tick(repos):
    signal = _signal(repos)
    context = SymbolContext(symbol="EURUSD")
    expiry = signal.expiry_time
    assert expiry is not None
    context.ticks.extend(
        [
            _tick(expiry - timedelta(seconds=1), 1.00),
            _tick(expiry + timedelta(seconds=2), 1.20),
            _tick(expiry + timedelta(seconds=5), 1.50),
        ]
    )
    resolver = _resolver(repos, context)
    resolved = resolver.run_once(now=BASE + timedelta(seconds=90))

    assert resolved == 1
    outcome = repos.outcomes.outcome_for(signal.id)
    assert outcome is not None
    assert outcome.outcome == "win"
    assert outcome.reference_price == 1.20
    assert "mode=tick" in (outcome.notes or "")


def test_resolver_leaves_signal_unresolved_without_observation(repos):
    signal = _signal(repos)
    context = SymbolContext(symbol="EURUSD")
    context.ticks.append(_tick(signal.expiry_time - timedelta(seconds=1), 1.20))
    resolver = _resolver(repos, context)

    assert resolver.run_once(now=BASE + timedelta(seconds=90)) == 0
    assert repos.outcomes.outcome_for(signal.id) is None


def test_resolver_is_idempotent(repos):
    signal = _signal(repos)
    context = SymbolContext(symbol="EURUSD")
    context.ticks.append(_tick(signal.expiry_time + timedelta(seconds=2), 1.20))
    resolver = _resolver(repos, context)
    assert resolver.run_once(now=BASE + timedelta(seconds=90)) == 1
    assert resolver.run_once(now=BASE + timedelta(seconds=120)) == 0


def test_resolver_put_direction(repos):
    signal = _signal(repos, direction="PUT")
    context = SymbolContext(symbol="EURUSD")
    context.ticks.append(_tick(signal.expiry_time + timedelta(seconds=2), 1.05))
    resolver = _resolver(repos, context)
    assert resolver.run_once(now=BASE + timedelta(seconds=90)) == 1
    outcome = repos.outcomes.outcome_for(signal.id)
    assert outcome is not None and outcome.outcome == "win"


def test_resolver_publishes_event(repos):
    signal = _signal(repos)
    context = SymbolContext(symbol="EURUSD")
    context.ticks.append(_tick(signal.expiry_time + timedelta(seconds=2), 1.20))
    bus = EventBus()
    events = []
    bus.subscribe(SignalResolved, events.append)
    resolver = OutcomeResolver(
        repos, bus, lambda symbol: context if symbol == "EURUSD" else None
    )
    resolver.run_once(now=BASE + timedelta(seconds=90))
    assert len(events) == 1
    assert events[0].signal_id == signal.id
    assert events[0].outcome == "win"


def test_expired_unresolved_query_excludes_future_and_resolved(repos):
    past = _signal(repos, signal_id="sig-past")
    future = _signal(
        repos,
        signal_id="sig-future",
        expiry=BASE + timedelta(hours=1),
    )
    due = repos.signals.list_expired_unresolved(BASE + timedelta(seconds=90))
    assert {record.id for record in due} == {past.id}

    context = SymbolContext(symbol="EURUSD")
    context.ticks.append(_tick(past.expiry_time + timedelta(seconds=2), 1.20))
    resolver = _resolver(repos, context)
    resolver.run_once(now=BASE + timedelta(seconds=90))

    remaining = repos.signals.list_expired_unresolved(BASE + timedelta(seconds=90))
    assert remaining == []
    assert future.id not in {record.id for record in remaining}
