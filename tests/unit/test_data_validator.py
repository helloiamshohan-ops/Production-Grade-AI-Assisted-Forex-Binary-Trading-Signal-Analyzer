from datetime import UTC, datetime, timedelta

from binary_bot.data.data_validator import (
    assess_quality,
    clean_candles,
    validate_candle,
    validate_tick,
)
from binary_bot.data.types import Candle, Tick


def test_validate_tick_rejects_future():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    tick = Tick("EURUSD", now + timedelta(minutes=5), 1.1, 1.1001)
    assert not validate_tick(tick, now=now).valid


def test_validate_tick_rejects_bid_above_ask():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    tick = Tick("EURUSD", now, 1.1002, 1.1001)
    report = validate_tick(tick, now=now)
    assert not report.valid
    assert report.reason == "bid > ask"


def test_validate_tick_rejects_non_finite():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    tick = Tick("EURUSD", now, float("nan"), 1.1001)
    assert not validate_tick(tick, now=now).valid


def test_clean_candles_drops_invalid_and_duplicates():
    base = datetime(2026, 1, 1, tzinfo=UTC)
    good = Candle("EURUSD", base, 1.1, 1.11, 1.09, 1.105)
    bad = Candle("EURUSD", base + timedelta(minutes=1), -1.0, 1.0, 1.2, 1.1)
    duplicate = Candle("EURUSD", base, 1.1, 1.11, 1.09, 1.105)
    result = clean_candles([good, bad, duplicate])
    assert len(result.candles) == 1
    assert result.invalid == 1
    assert result.duplicates == 1


def test_assess_quality_marks_insufficient_history():
    base = datetime(2026, 1, 1, tzinfo=UTC)
    tick = Tick("EURUSD", base, 1.1, 1.1001)
    quality = assess_quality(
        symbol="EURUSD",
        ticks=[tick],
        candles=[],
        min_candles=240,
        tick_max_age=timedelta(seconds=10),
        candle_max_age=timedelta(seconds=120),
        now=base,
    )
    assert quality.insufficient_history
    assert not quality.acceptable


def test_assess_quality_marks_stale():
    base = datetime(2026, 1, 1, tzinfo=UTC)
    stale = Tick("EURUSD", base - timedelta(seconds=60), 1.1, 1.1001)
    quality = assess_quality(
        symbol="EURUSD",
        ticks=[stale],
        candles=[],
        min_candles=0,
        tick_max_age=timedelta(seconds=10),
        candle_max_age=timedelta(seconds=120),
        now=base,
    )
    assert quality.stale


def test_validate_candle_ohlc_consistency():
    base = datetime(2026, 1, 1, tzinfo=UTC)
    assert validate_candle(Candle("EURUSD", base, 1.1, 1.2, 1.0, 1.15)).valid
    assert not validate_candle(Candle("EURUSD", base, -1.0, 1.2, 1.0, 1.15)).valid
    assert not validate_candle(Candle("EURUSD", base, 0.0, 1.2, 1.0, 1.15)).valid
