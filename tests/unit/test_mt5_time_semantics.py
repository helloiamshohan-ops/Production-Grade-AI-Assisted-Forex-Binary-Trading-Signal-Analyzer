"""Deterministic regression tests for the MT5 timestamp path.

Covers the P0 defect where every live tick was rejected as "future
timestamp": the connector treated MT5's Unix-shaped epoch as belonging to a
different clock domain and applied an offset correction on top of an already
correct UTC reading (and, in practice, read a ``terminal_info().timezone``
attribute the Python binding does not expose, so the offset silently stayed
0 and broker server-clock epochs surfaced as hours-ahead "future" ticks).

No wall-clock dependence: the reference instant ``FIXED_NOW`` is injected or
monkeypatched everywhere. MT5 is replaced by a fake module. Windows timezone
handling is exercised through explicit ``zoneinfo`` zones.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import binary_bot.data.mt5_connector as mt5_module
from binary_bot.data.data_validator import assess_quality, validate_tick
from binary_bot.data.mt5_connector import (
    NATIVE_MODE,
    SERVER_CLOCK_MODE,
    MT5Connector,
)
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import Tick
from binary_bot.utils.time_utils import (
    as_utc,
    candle_id,
    floor_minute,
    is_stale,
    to_local,
)

FIXED_NOW = datetime(2026, 12, 6, 12, 0, 0, 123000, tzinfo=UTC)
NOW_EPOCH = FIXED_NOW.timestamp()


def _epoch_for(offset_h: float, lag_seconds: float = 1.0, ms: int = 123) -> int:
    """Epoch the fake terminal reports: broker wall clock carried as Unix epoch."""
    return int(round((NOW_EPOCH + offset_h * 3600.0) - lag_seconds)) * 1000 + ms


def make_fake_mt5(*, offset_h: float = 0.0, lag_seconds: float = 1.0):
    """Fake the MetaTrader5 module for a broker in ``offset_h`` ahead of UTC."""
    tick_epoch_ms = _epoch_for(offset_h, lag_seconds)

    mt5 = SimpleNamespace()
    mt5.TIMEFRAME_M1 = 1
    mt5.initialize = lambda **kwargs: True
    mt5.last_error = lambda: (0, "ok")
    server_epoch = NOW_EPOCH + offset_h * 3600.0
    mt5.terminal_info = lambda: SimpleNamespace(
        build=4150,
        connected=True,
        time_update=int(server_epoch),
        time_update_msc=int(server_epoch * 1000),
    )
    mt5.account_info = lambda: SimpleNamespace(
        company="FakeBroker", server="Fake-Server 4", login=12345678, currency="USD",
    )
    mt5.symbols_get = lambda: [
        SimpleNamespace(name=n, visible=True)
        for n in ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD")
    ]
    mt5.symbol_select = lambda name, enable=True: True
    mt5.symbol_info = lambda name: SimpleNamespace(
        name=name, point=1e-5, digits=5, spread=10, trade_contract_size=100000.0,
        volume_min=0.01, volume_step=0.01, filling_mode=1, trade_mode=4,
        swap_long=0.0, swap_short=0.0, currency_profit="USD", currency_margin="USD",
        currency_base=name[:3], currency_profit_mode=0, tick_size=1e-5,
    )

    def symbol_info_tick(symbol: str):
        # Broker wall clock epoch (millisecond precision), the MT5 documented
        # time_msc semantics.
        return SimpleNamespace(
            symbol=symbol,
            time=tick_epoch_ms // 1000,
            time_msc=tick_epoch_ms,
            bid=1.10000,
            ask=1.10020,
            last=0.0,
            volume=1.0,
            flags=2,
        )

    mt5.symbol_info_tick = symbol_info_tick
    return mt5


def connected_connector(fake_mt5, *, server_utc_offset_hours: float | None = None,
                        monkeypatch: pytest.MonkeyPatch) -> MT5Connector:
    monkeypatch.setattr(mt5_module, "_load_mt5", lambda: fake_mt5)
    monkeypatch.setattr(mt5_module, "utc_now", lambda: FIXED_NOW)
    monkeypatch.setattr(
        mt5_module, "discover_terminal", lambda path=None: "C:\\fake\\terminal64.exe"
    )
    monkeypatch.setattr(mt5_module, "is_running", lambda: True)
    connector = MT5Connector(
        timeout=1.0, server_utc_offset_hours=server_utc_offset_hours
    )
    state = connector.connect()
    assert state.status.name in {"CONNECTED", "MARKET_CLOSED", "READY"}
    return connector


def _epoch_rows(epochs_s, bid=1.1):
    import numpy as np

    dtype = np.dtype(
        [("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"),
         ("close", "<f8"), ("tick_volume", "<f8"), ("spread", "<i8"), ("real_volume", "<f8")]
    )
    rows = []
    for e in epochs_s:
        rows.append((int(e), bid, bid + 0.001, bid - 0.001, bid + 0.0005, 10.0, 1, 0.0))
    return np.array(rows, dtype=dtype)


# --------------------------------------------------------------------------- #
# (1)(2) UTC and millisecond epoch interpretation
# --------------------------------------------------------------------------- #
def test_native_utc_tick_is_interpreted_as_utc(monkeypatch):
    fake = make_fake_mt5(offset_h=0.0, lag_seconds=2.0)
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    tick = connector.get_tick("EURUSD")
    assert tick is not None
    # Native mode: epoch is directly comparable to real UTC now.
    assert connector.time_mode == NATIVE_MODE
    assert tick.time.tzinfo is not None
    assert abs((tick.time - (FIXED_NOW - timedelta(seconds=2))).total_seconds()) < 0.01


def test_time_msc_used_for_millisecond_precision(monkeypatch):
    fake = make_fake_mt5(offset_h=0.0, lag_seconds=0.0)
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    tick = connector.get_tick("EURUSD")
    assert tick is not None
    # time_msc carried 123 ms into the second; sub-second precision survived.
    assert tick.time.microsecond == 123000
    diag = connector.last_tick_diagnostics("EURUSD")
    assert diag is not None
    assert diag["raw_time_msc"] is not None
    assert diag["raw_time"] == diag["raw_time_msc"] // 1000


def test_tick_without_time_msc_falls_back_to_seconds(monkeypatch):
    fake = make_fake_mt5(offset_h=0.0, lag_seconds=3.0)
    original_tick = fake.symbol_info_tick

    def seconds_only(symbol):
        raw = original_tick(symbol)
        raw.time_msc = 0
        return raw

    fake.symbol_info_tick = seconds_only
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    tick = connector.get_tick("EURUSD")
    assert tick is not None
    assert tick.time.microsecond == 0
    assert abs((tick.time - (FIXED_NOW - timedelta(seconds=3))).total_seconds()) < 1.0


# --------------------------------------------------------------------------- #
# (12) Broker server-clock differences: detection from live ticks
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("offset_h", [2.0, 3.0, 5.5, 5.75, 9.5, 13.0])
def test_server_clock_brokers_detected_and_converted(offset_h, monkeypatch):
    fake = make_fake_mt5(offset_h=offset_h, lag_seconds=1.0)
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    tick = connector.get_tick("EURUSD")
    assert tick is not None
    assert connector.time_mode == SERVER_CLOCK_MODE
    assert connector.last_tick_diagnostics("EURUSD")["offset_hours"] == pytest.approx(offset_h)
    # The converted tick is ~1s old, not hours "in the future".
    assert abs((tick.time - (FIXED_NOW - timedelta(seconds=1))).total_seconds()) < 0.05
    # ...and therefore passes the live validator (the reported P0 is gone).
    assert validate_tick(tick, now=FIXED_NOW).valid


def test_unaligned_future_skew_is_not_misdetected_as_offset(monkeypatch):
    """A 100-second-fast local clock must not be 'detected' as a broker offset."""
    fake = make_fake_mt5(offset_h=0.0, lag_seconds=0.0)

    def fast_tick(symbol):
        raw = SimpleNamespace(
            symbol=symbol, time=int(NOW_EPOCH) + 100, time_msc=(int(NOW_EPOCH) + 100) * 1000,
            bid=1.1, ask=1.1002, last=0.0, volume=1.0, flags=2,
        )
        return raw

    fake.symbol_info_tick = fast_tick
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    tick = connector.get_tick("EURUSD")
    assert tick is not None
    assert connector.time_mode == NATIVE_MODE
    report = validate_tick(tick, now=FIXED_NOW)
    assert not report.valid
    assert report.reason == "future timestamp"


def test_configured_offset_overrides_detection(monkeypatch):
    fake = make_fake_mt5(offset_h=3.0, lag_seconds=1.0)
    connector = connected_connector(
        fake, server_utc_offset_hours=3.0, monkeypatch=monkeypatch
    )
    tick = connector.get_tick("EURUSD")
    assert tick is not None
    assert connector.last_tick_diagnostics("EURUSD")["offset_hours"] == pytest.approx(3.0)
    assert validate_tick(tick, now=FIXED_NOW).valid


def test_negative_offset_broker_requires_config(monkeypatch):
    """US brokers lag UTC; tick skew is negative and indistinguishable from a
    stale (closed-market) snapshot, so auto-detection deliberately does not
    guess. The config override is the supported path."""
    fake = make_fake_mt5(offset_h=-5.0, lag_seconds=1.0)
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    tick = connector.get_tick("EURUSD")
    assert tick is not None
    # Not in the future: validator accepts, freshness flags it instead.
    assert validate_tick(tick, now=FIXED_NOW).valid
    quality = assess_quality(
        symbol="EURUSD", ticks=[tick], candles=[], min_candles=0,
        tick_max_age=timedelta(seconds=10), candle_max_age=timedelta(seconds=120),
        now=FIXED_NOW,
    )
    assert quality.stale

    pinned = connected_connector(
        fake, server_utc_offset_hours=-5.0, monkeypatch=monkeypatch
    )
    tick = pinned.get_tick("EURUSD")
    assert tick is not None
    assert abs((tick.time - (FIXED_NOW - timedelta(seconds=1))).total_seconds()) < 0.05


# --------------------------------------------------------------------------- #
# (1)(2) UTC epoch and millisecond epoch conversion via range APIs
# --------------------------------------------------------------------------- #
def test_copy_ticks_range_bounds_are_shifted_in_server_mode(monkeypatch):
    fake = make_fake_mt5(offset_h=2.0, lag_seconds=0.0)
    captured = {}

    def copy_ticks_range(symbol, start, end, flags):
        captured["bounds"] = (start, end)
        return []

    fake.copy_ticks_range = copy_ticks_range
    fake.COPY_TICKS_ALL = -1
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    connector.get_tick("EURUSD")  # detect server-clock mode
    start = FIXED_NOW - timedelta(hours=1)
    end = FIXED_NOW
    connector.get_ticks_range("EURUSD", start, end)
    lo, hi = captured["bounds"]
    # Bounds are epoch seconds in the broker clock domain MT5 compares against.
    assert isinstance(lo, int) and isinstance(hi, int)
    assert abs(lo - (start.timestamp() + 2 * 3600)) < 1.0
    assert abs(hi - (end.timestamp() + 2 * 3600)) < 1.0


def test_future_candle_epoch_flips_detection_on_warmup(monkeypatch):
    """Warm-up with no usable live tick can still detect server-clock mode
    from a newest candle whose open lies in the future."""
    fake = make_fake_mt5(offset_h=2.0, lag_seconds=0.0)
    floor_epoch = int(NOW_EPOCH // 60 * 60)
    rows = _epoch_rows([floor_epoch + 2 * 3600])  # forming M1 2h "in the future"
    fake.copy_rates_from = lambda symbol, tf, when, count: rows
    # A fresh connector has not detected anything yet; warm-up must flip it.
    monkeypatch.setattr(mt5_module, "_load_mt5", lambda: fake)
    monkeypatch.setattr(mt5_module, "utc_now", lambda: FIXED_NOW)
    monkeypatch.setattr(
        mt5_module, "discover_terminal", lambda path=None: "C:\\fake\\terminal64.exe"
    )
    monkeypatch.setattr(mt5_module, "is_running", lambda: True)
    # Ensure the connect-time probe sees no tick evidence (empty tick) so the
    # rates path is what performs the detection.
    fake.symbol_info_tick = lambda symbol: None
    connector = MT5Connector(timeout=1.0)
    state = connector.connect()
    assert state.status.name == "CONNECTED"
    assert connector.time_mode == NATIVE_MODE  # nothing detected yet
    candles = connector.get_candles("EURUSD", 1, 1)
    assert connector.time_mode == SERVER_CLOCK_MODE
    assert candles[0].time == datetime.fromtimestamp(floor_epoch, tz=UTC)
    assert candles[0].time <= floor_minute(FIXED_NOW) + timedelta(minutes=1)


def test_stale_candle_rows_do_not_trigger_detection(monkeypatch):
    """Closed market at launch: all rows are old; nothing may be invented."""
    fake = make_fake_mt5(offset_h=2.0, lag_seconds=0.0)
    floor_epoch = int(NOW_EPOCH // 60 * 60) - 3 * 86400
    rows = _epoch_rows([floor_epoch - 60, floor_epoch])
    fake.copy_rates_from = lambda symbol, tf, when, count: rows
    fake.symbol_info_tick = lambda symbol: None  # closed market: no tick evidence
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    assert connector.time_mode == NATIVE_MODE  # connect found nothing either
    connector.get_candles("EURUSD", 1, 2)
    assert connector.time_mode == NATIVE_MODE  # stays native; nothing fabricated


# --------------------------------------------------------------------------- #
# (6)(7)(8)(9) Freshness validation scenarios
# --------------------------------------------------------------------------- #
def _tick(dt, bid=1.1, ask=1.1002):
    return Tick("EURUSD", dt, bid, ask, spread=ask - bid)


def test_valid_current_tick_is_accepted():
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    assert validate_tick(_tick(now), now=now).valid


def test_slightly_future_tick_within_tolerance_is_accepted():
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    assert validate_tick(_tick(now + timedelta(seconds=29)), now=now).valid


def test_slightly_future_tick_beyond_tolerance_is_rejected():
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    report = validate_tick(_tick(now + timedelta(seconds=31)), now=now)
    assert not report.valid
    assert report.reason == "future timestamp"


def test_significantly_future_tick_is_rejected():
    """The exact failure mode reported from the beta EXE: hours in the future."""
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    report = validate_tick(_tick(now + timedelta(hours=2)), now=now)
    assert not report.valid
    assert report.reason == "future timestamp"


def test_stale_tick_flagged_by_quality_not_rejected_as_future():
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    stale = _tick(now - timedelta(minutes=5))
    assert validate_tick(stale, now=now).valid  # not "future"
    quality = assess_quality(
        symbol="EURUSD", ticks=[stale], candles=[], min_candles=0,
        tick_max_age=timedelta(seconds=10), candle_max_age=timedelta(seconds=120),
        now=now,
    )
    assert quality.stale
    assert any("s old" in reason for reason in quality.reasons)


def test_naive_tick_rejected_and_naive_datetime_treated_as_utc():
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    naive_tick = Tick("EURUSD", now.replace(tzinfo=None), 1.1, 1.1002)
    assert not validate_tick(naive_tick, now=now).valid
    assert as_utc(now.replace(tzinfo=None)).tzinfo is not None
    # Naive datetimes are UTC by contract (never local wall clock).
    assert as_utc(now.replace(tzinfo=None)) == now


# --------------------------------------------------------------------------- #
# (3)(4) Windows/local timezone display, incl. Bangladesh & DST
# --------------------------------------------------------------------------- #
def test_display_in_bangladesh_timezone_is_plus_six():
    utc_dt = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    dhaka = to_local(utc_dt, ZoneInfo("Asia/Dhaka"))
    assert dhaka.utcoffset() == timedelta(hours=6)
    assert dhaka.hour == 18 and dhaka.day == 6
    # UTC round-trip is lossless.
    assert dhaka.astimezone(UTC) == utc_dt


@pytest.mark.parametrize("zone,january_offset,july_offset", [
    ("Europe/Helsinki", 2, 3),      # EET / EEST
    ("America/New_York", -5, -4),   # EST / EDT
    ("Australia/Sydney", 11, 10),   # AEDT / AEST (southern hemisphere)
    ("Asia/Kathmandu", 5.75, 5.75), # no DST
])
def test_display_zones(zone, january_offset, july_offset):
    january = to_local(datetime(2026, 1, 1, 12, 0, tzinfo=UTC), ZoneInfo(zone))
    july = to_local(datetime(2026, 7, 1, 12, 0, tzinfo=UTC), ZoneInfo(zone))
    assert january.utcoffset() == timedelta(hours=january_offset)
    assert july.utcoffset() == timedelta(hours=july_offset)


@pytest.mark.parametrize("zone", ["Asia/Dhaka", "Europe/Helsinki", "America/New_York"])
def test_dst_transitions_convert_without_error(zone):
    # 2026 DST boundaries: US spring 2026-03-08, autumn 2026-11-01;
    # EU spring 2026-03-29, autumn 2026-10-25.
    boundary_instants = [
        datetime(2026, 3, 8, 6, 59, tzinfo=UTC),
        datetime(2026, 3, 8, 7, 0, tzinfo=UTC),
        datetime(2026, 10, 25, 0, 59, tzinfo=UTC),
        datetime(2026, 10, 25, 1, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 5, 59, tzinfo=UTC),
        datetime(2026, 11, 1, 6, 0, tzinfo=UTC),
    ]
    for instant in boundary_instants:
        local = to_local(instant, ZoneInfo(zone))
        assert local.utcoffset() is not None
        assert local.astimezone(UTC) == instant  # round-trip across the boundary


def test_local_display_never_fed_back_into_utc_conversion():
    """The bug pattern: display-time wall clock must not re-enter the UTC path."""
    utc_dt = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    dhaka = to_local(utc_dt, ZoneInfo("Asia/Dhaka"))
    # Naive-looking local wall clock string re-parsed as UTC would be wrong by 6h:
    assert as_utc(dhaka.replace(tzinfo=None)) == utc_dt + timedelta(hours=6)
    # ...which is why internal storage keeps the aware UTC instant instead.
    assert dhaka.astimezone(UTC) == utc_dt


# --------------------------------------------------------------------------- #
# (11) Midnight / date boundaries and candle identity
# --------------------------------------------------------------------------- #
def test_midnight_boundary_floor_and_candle_id():
    crossing = datetime(2026, 12, 7, 0, 0, 30, tzinfo=UTC)
    assert floor_minute(crossing) == datetime(2026, 12, 7, 0, 0, tzinfo=UTC)
    assert candle_id(crossing) == "M1-20261207T0000Z"
    before = datetime(2026, 12, 6, 23, 59, 59, tzinfo=UTC)
    assert candle_id(before) == "M1-20261206T2359Z"


def test_staleness_across_midnight_boundary():
    just_after = datetime(2026, 12, 7, 0, 0, 5, tzinfo=UTC)
    tick_time = datetime(2026, 12, 6, 23, 59, 55, tzinfo=UTC)
    assert not is_stale(tick_time, timedelta(seconds=10), now=just_after)
    assert is_stale(tick_time, timedelta(seconds=5), now=just_after)


# --------------------------------------------------------------------------- #
# Diagnostics: per-tick fields, no credentials
# --------------------------------------------------------------------------- #
def test_tick_diagnostics_contain_required_fields(monkeypatch, caplog):
    fake = make_fake_mt5(offset_h=3.0, lag_seconds=1.0)
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    tick = connector.get_tick("EURUSD")
    diag = connector.last_tick_diagnostics("EURUSD")
    assert diag is not None
    assert diag["raw_time"] == int(round((NOW_EPOCH + 3 * 3600) - 1.0))
    assert diag["raw_time_msc"] // 1000 == diag["raw_time"]
    assert diag["time_mode"] == SERVER_CLOCK_MODE
    assert diag["offset_hours"] == pytest.approx(3.0)
    assert diag["interpreted_utc"] == tick.time
    assert diag["local_display"] == tick.time.astimezone()
    assert diag["now_utc"] == FIXED_NOW
    assert "password" not in str(diag).lower()
    assert "login" not in str(diag).lower()


def test_full_tick_log_line_has_all_fields(monkeypatch):
    """The market-feed per-tick log line carries every required diagnostic."""
    from binary_bot.data.market_feed import SymbolReader

    fake = make_fake_mt5(offset_h=3.0, lag_seconds=1.0)
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    records: list[str] = []

    class ListHandler(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    target = logging.getLogger("binary_bot.data.tick_diagnostics")
    handler = ListHandler()
    original_level = target.level
    target.setLevel(logging.INFO)
    target.addHandler(handler)
    try:
        context = SymbolContext(symbol="EURUSD", info=None)
        reader = SymbolReader.__new__(SymbolReader)  # avoid thread wiring
        reader._context = context
        reader._source = connector
        reader._broker_symbol = "EURUSD"
        reader._tick_diagnostics_enabled = True
        tick = connector.get_tick("EURUSD")
        assert tick is not None
        reader._log_tick_diagnostics(tick, FIXED_NOW, result="accepted", reason=None)
    finally:
        target.removeHandler(handler)
        target.setLevel(original_level)

    assert len(records) == 1
    line = records[0]
    for field in (
        "symbol=EURUSD",
        "raw_time=",
        "raw_time_msc=",
        "time_mode=server-clock",
        "offset_h=+3.00",
        "interpreted_utc=",
        "local_display=",
        "now_utc=",
        "age_ms=",
        "future_diff_ms=",
        "result=accepted",
        "reason=-",
    ):
        assert field in line, field
    assert "password" not in line.lower()


def test_tick_without_any_epoch_is_rejected_not_fabricated(monkeypatch):
    fake = make_fake_mt5(offset_h=0.0)
    fake.symbol_info_tick = lambda symbol: SimpleNamespace(
        symbol=symbol, time=0, time_msc=0, bid=1.1, ask=1.1002,
        last=0.0, volume=1.0, flags=0,
    )
    connector = connected_connector(fake, monkeypatch=monkeypatch)
    assert connector.get_tick("EURUSD") is None
