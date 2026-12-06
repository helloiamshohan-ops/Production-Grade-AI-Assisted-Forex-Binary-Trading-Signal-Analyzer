from datetime import UTC, datetime, timedelta

from binary_bot.utils.time_utils import (
    as_utc,
    candle_id,
    floor_minute,
    format_local,
    minute_index,
    next_minute_boundary,
    seconds_until_next_boundary,
    to_local,
    utc_now,
)


def test_utc_now_is_aware():
    now = utc_now()
    assert now.tzinfo is not None


def test_as_utc_treats_naive_as_utc():
    naive = datetime(2026, 1, 1, 12, 0, 0)
    assert as_utc(naive).tzinfo is UTC


def test_floor_minute():
    value = datetime(2026, 1, 1, 12, 34, 56, tzinfo=UTC)
    assert floor_minute(value) == datetime(2026, 1, 1, 12, 34, tzinfo=UTC)


def test_next_boundary():
    value = datetime(2026, 1, 1, 12, 34, 56, tzinfo=UTC)
    assert next_minute_boundary(value) == datetime(2026, 1, 1, 12, 35, tzinfo=UTC)


def test_minute_index_and_candle_id_stable():
    value = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    assert minute_index(value) == int(value.timestamp() // 60)
    assert candle_id(value).startswith("M1-")
    assert candle_id(value) == candle_id(value + timedelta(seconds=59))


def test_local_conversion_roundtrip():
    value = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    local = to_local(value)
    assert as_utc(local) == value


def test_seconds_until_next_boundary():
    value = datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC)
    assert 29.0 <= seconds_until_next_boundary(value) <= 30.0


def test_format_local_returns_string():
    value = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert isinstance(format_local(value), str)
