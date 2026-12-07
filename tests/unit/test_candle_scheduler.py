from datetime import UTC, datetime, timedelta

from binary_bot.core.event_bus import EventBus
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.synchronization.candle_scheduler import CandleScheduler
from binary_bot.synchronization.clock import SimulatedClock


def _setup():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    clock = SimulatedClock(start + timedelta(seconds=58))
    context = SymbolContext(symbol="EURUSD")
    context.last_tick_time = start
    context.last_price = 1.1
    bus = EventBus()
    prepared = []
    published = []
    suppressed = []

    def precompute(symbol, boundary, cutoff):
        prepared.append((boundary, cutoff))
        return {"direction": "CALL"}

    def publish(symbol, boundary, payload, observed):
        published.append((boundary, observed, payload))

    scheduler = CandleScheduler(
        clock=clock,
        symbols=("EURUSD",),
        state_provider=lambda symbol: context,
        precompute=precompute,
        publish=publish,
        event_bus=bus,
        precompute_lead=timedelta(seconds=5),
        max_publication_latency=timedelta(seconds=8),
        tick_interval=0.01,
        suppress_callback=lambda symbol, boundary, reason: suppressed.append((boundary, reason)),
    )
    return start, clock, context, scheduler, prepared, published, suppressed


def test_precompute_before_boundary_and_publish_on_tick():
    start, clock, context, scheduler, prepared, published, suppressed = _setup()
    scheduler.run_once()
    assert len(prepared) == 1
    boundary, cutoff = prepared[0]
    assert cutoff == boundary - timedelta(minutes=1)

    clock.advance(timedelta(seconds=2))
    context.last_tick_time = start + timedelta(minutes=1, seconds=1)
    clock.advance(timedelta(seconds=1))
    for _ in range(20):
        scheduler.run_once()
        if published:
            break
    assert len(published) == 1
    assert published[0][1] == start + timedelta(minutes=1, seconds=1)
    scheduler.stop()


def test_suppresses_when_no_tick_at_boundary():
    start, clock, context, scheduler, prepared, published, suppressed = _setup()
    scheduler.run_once()
    clock.advance(timedelta(seconds=20))  # past boundary + max latency, no new tick
    scheduler.run_once()
    assert len(suppressed) == 1
    assert not published
    scheduler.stop()


def test_no_precompute_too_early():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    clock = SimulatedClock(start + timedelta(seconds=10))
    context = SymbolContext(symbol="EURUSD")
    context.last_tick_time = start
    bus = EventBus()
    prepared = []
    scheduler = CandleScheduler(
        clock=clock,
        symbols=("EURUSD",),
        state_provider=lambda symbol: context,
        precompute=lambda *args: prepared.append(args),
        publish=lambda *args: None,
        event_bus=bus,
        precompute_lead=timedelta(seconds=5),
    )
    scheduler.run_once()
    assert prepared == []
    scheduler.stop()


def test_clock_jump_reanchors():
    start, clock, context, scheduler, prepared, published, suppressed = _setup()
    scheduler.run_once()
    # Force a clock jump by moving the wall clock far ahead.
    clock.advance(timedelta(hours=2))
    scheduler._reanchor()
    assert scheduler.schedule_state("EURUSD")["prepared_boundary"] is None
    scheduler.stop()
