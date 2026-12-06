from datetime import UTC, datetime, timedelta

from binary_bot.data.candle_builder import CandleBuilder, is_partial_candle
from binary_bot.data.types import Candle, Tick
from tests.conftest import make_ticks


def test_open_price_is_first_tick():
    ticks = make_ticks(130)
    builder = CandleBuilder("EURUSD")
    completed = builder.add_ticks(ticks)
    assert completed[0].open == ticks[0].bid


def test_completed_candles_count():
    ticks = make_ticks(130)
    builder = CandleBuilder("EURUSD")
    completed = builder.add_ticks(ticks)
    assert len(completed) == 2
    assert builder.current is not None


def test_late_tick_patches_retained_candle():
    ticks = make_ticks(70)
    builder = CandleBuilder("EURUSD")
    builder.add_ticks(ticks)
    late = Tick("EURUSD", ticks[5].time, 1.2, 1.2001)
    builder.add_tick(late)
    assert builder.late_dropped == 0


def test_very_old_tick_dropped():
    builder = CandleBuilder("EURUSD")
    builder.add_tick(Tick("EURUSD", datetime(2026, 1, 1, tzinfo=UTC), 1.1, 1.1001))
    old = Tick("EURUSD", datetime(2025, 1, 1, tzinfo=UTC), 1.1, 1.1001)
    builder.add_tick(old)
    assert builder.late_dropped == 1


def test_partial_candle_flag():
    base = datetime(2026, 1, 1, tzinfo=UTC)
    candle = Candle("EURUSD", base, 1.1, 1.1, 1.1, 1.1)
    assert is_partial_candle(candle, now=base + timedelta(seconds=30))
    assert not is_partial_candle(candle, now=base + timedelta(seconds=61))


def test_build_completed_excludes_partial():
    ticks = make_ticks(130)
    candles = CandleBuilder.build_completed("EURUSD", ticks)
    assert len(candles) == 2
