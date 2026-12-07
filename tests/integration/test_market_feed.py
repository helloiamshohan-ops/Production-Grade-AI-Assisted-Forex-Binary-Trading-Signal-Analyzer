import time

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import CandleCompleted, TickReceived
from binary_bot.data.market_feed import MarketFeed


def test_feed_collects_ticks(synthetic_settings, synthetic_source):
    bus = EventBus()
    ticks = []
    bus.subscribe(TickReceived, lambda event: ticks.append(event))
    symbols = synthetic_source.discover_symbols(("EURUSD", "GBPUSD"))
    feed = MarketFeed(synthetic_source, synthetic_settings, bus)
    feed.start(symbols, {"EURUSD": "EURUSD", "GBPUSD": "GBPUSD"})
    try:
        time.sleep(1.2)
        context = feed.context("EURUSD")
        assert context is not None
        assert len(context.ticks) > 0
        assert len(ticks) > 0
    finally:
        feed.stop()
    assert not feed.running


def test_feed_warm_up(synthetic_settings, synthetic_source):
    bus = EventBus()
    symbols = synthetic_source.discover_symbols(("EURUSD",))
    feed = MarketFeed(synthetic_source, synthetic_settings, bus)
    feed.start(symbols, {"EURUSD": "EURUSD"})
    try:
        loaded = feed.warm_up_history("EURUSD", 100)
        assert loaded > 0
        assert len(feed.context("EURUSD").candles) > 0
    finally:
        feed.stop()


def test_reader_detects_completed_candle(synthetic_settings, synthetic_source):
    bus = EventBus()
    completed = []
    bus.subscribe(CandleCompleted, lambda event: completed.append(event))
    symbols = synthetic_source.discover_symbols(("EURUSD",))
    feed = MarketFeed(synthetic_source, synthetic_settings, bus)
    feed.start(symbols, {"EURUSD": "EURUSD"})
    try:
        time.sleep(65)
    finally:
        feed.stop()
    # Synthetic ticks advance 1 second per poll; at least one minute boundary
    # should have been crossed.
    assert len(completed) >= 1


def test_missing_symbol_does_not_block_others(synthetic_settings, synthetic_source):
    bus = EventBus()
    symbols = synthetic_source.discover_symbols(("EURUSD",))
    feed = MarketFeed(synthetic_source, synthetic_settings, bus)
    feed.start(symbols, {"EURUSD": "EURUSD"})
    try:
        time.sleep(1.0)
        assert feed.context("EURUSD") is not None
        assert feed.context("GBPUSD") is None
    finally:
        feed.stop()
