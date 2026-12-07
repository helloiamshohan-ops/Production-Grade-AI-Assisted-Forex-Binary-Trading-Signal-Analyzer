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


def test_feed_accepts_broker_server_clock_ticks(synthetic_settings, monkeypatch):
    """Regression for the v0.1.0-beta.1 P0: a UTC+3 broker's ticks were
    rejected as 'future timestamp', starving the five pairs."""
    import time
    from types import SimpleNamespace

    import binary_bot.data.mt5_connector as mt5_module
    from binary_bot.data.mt5_connector import MT5Connector

    now_epoch = time.time()

    fake = SimpleNamespace()
    fake.TIMEFRAME_M1 = 1
    fake.initialize = lambda **kwargs: True
    fake.last_error = lambda: (0, "ok")
    fake.terminal_info = lambda: SimpleNamespace(
        build=4150,
        connected=True,
        time_update=int(now_epoch + 7200),
        time_update_msc=int((now_epoch + 7200) * 1000),
    )
    fake.account_info = lambda: SimpleNamespace(
        company="FakeBroker", server="Fake-Server", login=12345678, currency="USD"
    )
    fake.symbols_get = lambda: [SimpleNamespace(name="EURUSD", visible=True)]
    fake.symbol_select = lambda name, enable=True: True
    fake.symbol_info = lambda name: SimpleNamespace(
        name=name, point=1e-5, digits=5, spread=10, trade_contract_size=100000.0,
        volume_min=0.01, volume_step=0.01, filling_mode=1, trade_mode=4,
        swap_long=0.0, swap_short=0.0, currency_profit="USD", currency_margin="USD",
        currency_base="EUR", tick_size=1e-5,
    )

    def symbol_info_tick(symbol):
        epoch_ms = int(time.time() + 7200) * 1000  # broker UTC+2 wall clock
        return SimpleNamespace(
            symbol=symbol, time=epoch_ms // 1000, time_msc=epoch_ms,
            bid=1.10000, ask=1.10020, last=0.0, volume=1.0, flags=2,
        )

    fake.symbol_info_tick = symbol_info_tick
    monkeypatch.setattr(mt5_module, "_load_mt5", lambda: fake)
    monkeypatch.setattr(mt5_module, "discover_terminal", lambda path=None: "/fake/terminal64.exe")
    monkeypatch.setattr(mt5_module, "is_running", lambda: True)

    connector = MT5Connector(timeout=1.0)
    state = connector.connect()
    assert state.status.name == "CONNECTED"

    bus = EventBus()
    feed = MarketFeed(connector, synthetic_settings, bus)
    symbols = connector.discover_symbols(("EURUSD",))
    feed.start(symbols, {"EURUSD": "EURUSD"})
    try:
        time.sleep(1.6)
        context = feed.context("EURUSD")
        assert context is not None
        assert context.missing_reason is None, context.missing_reason
        assert context.last_price is not None
        assert len(context.ticks) > 0
        # Interpreted time is a genuine, recent UTC instant - not the
        # broker wall clock re-labelled as UTC.
        from datetime import UTC, datetime
        assert abs((datetime.now(UTC) - context.ticks[-1].time).total_seconds()) < 30
    finally:
        feed.stop()
