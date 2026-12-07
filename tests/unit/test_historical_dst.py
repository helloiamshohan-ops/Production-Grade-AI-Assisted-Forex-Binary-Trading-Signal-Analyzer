"""Regression tests for historical timestamp assignment across broker DST.

Covers audit findings on the PR #3 MT5 timestamp path:

* historical rows must not all be converted with the *current* broker offset
  (pre-transition rows would be an hour off);
* the ambiguous autumn fall-back hour (the same local hour happens twice) is
  resolved from raw carried-epoch step-backs, not from labels;
* without a configured ``broker_dst_rule`` no correction is guessed —
  detection only, values unchanged (documented limitation);
* query bounds passed to MT5 before clock-mode detection are expanded as a
  lookahead so the forming broker bar is visible (previously the documented
  warm-up detection could never fire on a real terminal);
* a re-detected offset differing by more than 1 h (never a DST move) is
  rejected loudly instead of silently re-anchoring future-timestamp
  validation;
* changing the detected offset never reinterprets previously emitted ticks.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

import binary_bot.data.mt5_connector as mt5_module
from binary_bot.data.data_validator import validate_tick
from binary_bot.data.mt5_connector import (
    NATIVE_MODE,
    SERVER_CLOCK_MODE,
    MT5Connector,
)
from binary_bot.utils.dst_history import assign_utc_times

FIXED_NOW = datetime(2026, 12, 6, 12, 0, 0, 123000, tzinfo=UTC)
NOW_EPOCH = FIXED_NOW.timestamp()


def _wall_epoch(y, mo, d, h, mi=0, s=0):
    return int(datetime(y, mo, d, h, mi, s, tzinfo=UTC).timestamp())


def _rows(epochs_s):
    dtype = np.dtype(
        [("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"),
         ("close", "<f8"), ("tick_volume", "<f8"), ("spread", "<i8"), ("real_volume", "<f8")]
    )
    bid = 1.1
    rows = [
        (int(e), bid, bid + 0.001, bid - 0.001, bid + 0.0005, 10.0, 1, 0.0)
        for e in epochs_s
    ]
    return np.array(rows, dtype=dtype)


def _now(state):
    return state.get("now", FIXED_NOW)


def _fake_mt5(state, symbols=("EURUSD",)):
    """Fake whose broker offset/now can be changed mid-test via the state dict."""
    mt5 = SimpleNamespace()
    mt5.TIMEFRAME_M1 = 1
    mt5.initialize = lambda **kwargs: True
    mt5.last_error = lambda: (0, "ok")
    mt5.terminal_info = lambda: SimpleNamespace(build=4150, connected=True)
    mt5.account_info = lambda: SimpleNamespace(
        company="FakeBroker", server="Fake-Server 4", login=1, currency="USD"
    )
    mt5.symbols_get = lambda: [SimpleNamespace(name=n, visible=True) for n in symbols]
    mt5.symbol_select = lambda name, enable=True: True
    mt5.symbol_info = lambda name: SimpleNamespace(
        name=name, point=1e-5, digits=5, spread=10, trade_contract_size=100000.0,
        volume_min=0.01, volume_step=0.01, filling_mode=1, trade_mode=4,
    )

    def symbol_info_tick(symbol):
        if state.get("closed"):
            return None
        offset = state["offset_h"]
        now = _now(state)
        epoch_ms = int(round(now.timestamp() * 1000)) + int(offset * 3600 * 1000) - 1000
        return SimpleNamespace(
            symbol=symbol, time=epoch_ms // 1000, time_msc=epoch_ms,
            bid=1.1, ask=1.1002, last=0.0, volume=1.0, flags=2,
        )

    mt5.symbol_info_tick = symbol_info_tick
    return mt5


def _connect(fake, monkeypatch, *, server_utc_offset_hours=None, broker_dst_rule=None,
             state=None):
    state = state if state is not None else {}
    _connect.state = state
    monkeypatch.setattr(mt5_module, "_load_mt5", lambda: fake)
    monkeypatch.setattr(mt5_module, "utc_now", lambda: _now(_connect.state))
    monkeypatch.setattr(
        mt5_module, "discover_terminal", lambda path=None: "C:\\fake\\terminal64.exe"
    )
    monkeypatch.setattr(mt5_module, "is_running", lambda: True)
    connector = MT5Connector(
        timeout=1.0,
        server_utc_offset_hours=server_utc_offset_hours,
        broker_dst_rule=broker_dst_rule,
    )
    connector.connect()
    return connector


# --------------------------------------------------------------------------- #
# (5) Historical rows across the autumn fall-back seam
# --------------------------------------------------------------------------- #
# 2026 EU fall-back: last Sunday of October 2026 is the 25th.
# EET broker: winter +2, summer +3. Summer pass hours run 02:00–03:59,
# then the clock steps back 03:59(s) → 03:00(w).
_FALL_ROWS = [
    _wall_epoch(2026, 10, 25, 2, 30),   # summer
    _wall_epoch(2026, 10, 25, 3, 30),   # summer
    _wall_epoch(2026, 10, 25, 3, 59),   # last summer candle
    _wall_epoch(2026, 10, 25, 3, 0),    # clock stepped back: winter pass
    _wall_epoch(2026, 10, 25, 3, 30),   # winter
    _wall_epoch(2026, 12, 6, 11, 0),    # winter, current
]
_FALL_EXPECTED = [
    datetime(2026, 10, 24, 23, 30, tzinfo=UTC),
    datetime(2026, 10, 25, 0, 30, tzinfo=UTC),
    datetime(2026, 10, 25, 0, 59, tzinfo=UTC),
    datetime(2026, 10, 25, 1, 0, tzinfo=UTC),
    datetime(2026, 10, 25, 1, 30, tzinfo=UTC),
    datetime(2026, 12, 6, 9, 0, tzinfo=UTC),
]


def test_fall_back_seam_eu_rule_exact_assignment():
    assigned, seam_seen, rule_applied = assign_utc_times(
        [float(e) for e in _FALL_ROWS], 2.0, rule="eu", now=FIXED_NOW
    )
    assert rule_applied and seam_seen
    assert assigned == _FALL_EXPECTED
    assert assigned == sorted(assigned)


def test_fall_back_seam_without_rule_detects_but_does_not_guess():
    assigned, seam_seen, rule_applied = assign_utc_times(
        [float(e) for e in _FALL_ROWS], 2.0, rule=None, now=FIXED_NOW
    )
    assert not rule_applied
    assert seam_seen
    # Blind current offset: summer rows are stamped 1 h late, duplicate hour
    # shows up out of order. Never reinterpreted, never fabricated.
    assert assigned[0] == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)  # wall - 2h
    assert assigned[2] > assigned[3]  # the documented seam inversion


def test_fall_back_seam_through_connector_eu_rule(monkeypatch):
    state = {"offset_h": 2.0, "closed": True}  # no live ticks: rule path only
    fake = _fake_mt5(state)
    fake.copy_rates_from = lambda symbol, tf, when, count: _rows(_FALL_ROWS)
    connector = _connect(fake, monkeypatch, server_utc_offset_hours=2.0,
                         broker_dst_rule="eu", state=state)
    candles = connector.get_candles("EURUSD", 60, len(_FALL_ROWS))
    assert [c.time for c in candles] == sorted(_FALL_EXPECTED)
    times = [c.time for c in candles]
    assert datetime(2026, 10, 24, 23, 30, tzinfo=UTC) in times
    assert datetime(2026, 10, 25, 1, 0, tzinfo=UTC) in times


# --------------------------------------------------------------------------- #
# (5) Historical rows across the spring-forward seam
# --------------------------------------------------------------------------- #
_SPRING_ROWS = [
    _wall_epoch(2026, 3, 29, 1, 30),   # winter (just before the switch)
    _wall_epoch(2026, 3, 29, 4, 0),    # summer (first label after skipped hour)
    _wall_epoch(2026, 4, 15, 10, 0),   # summer, current
]


def test_spring_forward_seam_eu_rule():
    now = datetime(2026, 4, 20, 12, 0, tzinfo=UTC)
    assigned, seam_seen, rule_applied = assign_utc_times(
        [float(e) for e in _SPRING_ROWS], 3.0, rule="eu", now=now
    )
    assert rule_applied
    assert assigned[0] == datetime(2026, 3, 28, 23, 30, tzinfo=UTC)  # winter −2h
    assert assigned[1] == datetime(2026, 3, 29, 1, 0, tzinfo=UTC)    # summer −3h
    assert assigned[2] == datetime(2026, 4, 15, 7, 0, tzinfo=UTC)    # summer −3h
    assert assigned == sorted(assigned)


def test_spring_forward_seam_without_rule_keeps_monotone_but_shifted():
    now = datetime(2026, 4, 20, 12, 0, tzinfo=UTC)
    assigned, seam_seen, rule_applied = assign_utc_times(
        [float(e) for e in _SPRING_ROWS], 3.0, rule=None, now=now
    )
    assert not rule_applied and not seam_seen
    # Documented limitation: winter rows stay 1 h early; nothing fabricated.
    assert assigned[0] == datetime(2026, 3, 28, 22, 30, tzinfo=UTC)  # wall − 3h
    assert assigned == sorted(assigned)


# --------------------------------------------------------------------------- #
# (6) Query bounds before and after clock-mode detection
# --------------------------------------------------------------------------- #
def test_undetected_warmup_query_looks_ahead_so_detection_can_fire(monkeypatch):
    state = {"offset_h": 2.0, "closed": True}
    fake = _fake_mt5(state)
    captured = {}
    floor_epoch = int(NOW_EPOCH // 60 * 60)

    def copy_rates_from(symbol, tf, when, count):
        captured["when"] = when
        return _rows([floor_epoch + 2 * 3600])  # forming bar, wall 2 h ahead

    fake.copy_rates_from = copy_rates_from
    connector = _connect(fake, monkeypatch)  # no live ticks: undetected NATIVE
    assert connector.time_mode == NATIVE_MODE
    candles = connector.get_candles("EURUSD", 1, 1)
    assert isinstance(captured["when"], int)
    # Pre-detection bound expands by the max broker offset instead of now+0.
    assert abs(captured["when"] - int(round(NOW_EPOCH + 14 * 3600))) <= 1
    # ...so the forming bar was returned and rates-based detection fired.
    assert connector.time_mode == SERVER_CLOCK_MODE
    assert candles[0].time == datetime.fromtimestamp(floor_epoch, tz=UTC)
    # After detection the bound is the exact broker-domain shift.
    connector.get_candles("EURUSD", 1, 1)
    assert abs(captured["when"] - int(round(NOW_EPOCH + 2 * 3600))) <= 1


def test_range_query_undetected_expands_bounds_and_filters_result(monkeypatch):
    state = {"offset_h": 0.0, "closed": True}   # native-UTC broker, undetected
    fake = _fake_mt5(state)
    captured = {}
    start, end = FIXED_NOW - timedelta(hours=3), FIXED_NOW - timedelta(hours=1)
    rows = [
        _wall_epoch(2026, 12, 6, 7, 0),   # before start: dropped client-side
        _wall_epoch(2026, 12, 6, 10, 0),  # inside window
        _wall_epoch(2026, 12, 6, 11, 30), # after end (11:00), still <= now: dropped
    ]

    def copy_rates_range(symbol, tf, f, t):
        captured["bounds"] = (f, t)
        return _rows(rows)

    fake.copy_rates_range = copy_rates_range
    connector = _connect(fake, monkeypatch, state=state)  # closed market: stays NATIVE
    candles = connector.get_candles_range("EURUSD", 1, start, end)
    f, t = captured["bounds"]
    assert abs(f - int(round(start.timestamp() + 14 * 3600))) <= 1
    assert abs(t - int(round(end.timestamp() + 14 * 3600))) <= 1
    assert [c.time for c in candles] == [datetime(2026, 12, 6, 10, 0, tzinfo=UTC)]


def test_range_query_after_detection_uses_exact_shift(monkeypatch):
    state = {"offset_h": 2.0}
    fake = _fake_mt5(state)  # live ticks available
    captured = {}

    def copy_ticks_range(symbol, f, t, flags):
        captured["bounds"] = (f, t)
        return []

    fake.copy_ticks_range = copy_ticks_range
    fake.COPY_TICKS_ALL = -1
    connector = _connect(fake, monkeypatch, state=state)
    connector.get_tick("EURUSD")  # fires detection
    start, end = FIXED_NOW - timedelta(hours=2), FIXED_NOW
    connector.get_ticks_range("EURUSD", start, end)
    f, t = captured["bounds"]
    assert abs(f - int(round(start.timestamp() + 2 * 3600))) <= 1
    assert abs(t - int(round(end.timestamp() + 2 * 3600))) <= 1


# --------------------------------------------------------------------------- #
# (3)(4)(7) Re-detection clamps, DST directions, no retroactive reinterpretation
# --------------------------------------------------------------------------- #
def test_redetected_jump_over_1h_is_rejected_loudly(monkeypatch, caplog):
    state = {"offset_h": 3.0}
    fake = _fake_mt5(state)
    connector = _connect(fake, monkeypatch, state=state)
    tick = connector.get_tick("EURUSD")
    assert connector._server_offset_hours == pytest.approx(3.0)
    assert tick is not None

    state["offset_h"] = 5.75  # aligned but 2.75 h away — not a DST move
    connector.request_offset_refresh()
    with caplog.at_level("WARNING", logger="data.mt5_connector"):
        tick = connector.get_tick("EURUSD")
    assert connector._server_offset_hours == pytest.approx(3.0)  # unchanged
    assert any("keeping the" in r.getMessage() and "previous offset" in r.getMessage()
               for r in caplog.records)
    # The tick now appears hours ahead: validator rejects it — loud, not silent.
    report = validate_tick(tick, now=FIXED_NOW)
    assert not report.valid and report.reason == "future timestamp"


@pytest.mark.parametrize("before,after", [(3.0, 2.0), (2.0, 3.0)])
def test_redetected_jump_of_1h_is_adopted_both_directions(monkeypatch, before, after):
    """EU autumn (3→2) and spring (2→3) broker clock moves are DST, not corruption."""
    state = {"offset_h": before}
    fake = _fake_mt5(state)
    connector = _connect(fake, monkeypatch, state=state)
    connector.get_tick("EURUSD")
    assert connector._server_offset_hours == pytest.approx(before)

    state["offset_h"] = after
    connector.request_offset_refresh()
    tick = connector.get_tick("EURUSD")
    assert connector._server_offset_hours == pytest.approx(after)
    assert connector.time_mode == SERVER_CLOCK_MODE
    assert abs((tick.time - (FIXED_NOW - timedelta(seconds=1))).total_seconds()) < 0.5
    assert validate_tick(tick, now=FIXED_NOW).valid


def test_flip_to_native_on_recheck_still_allowed(monkeypatch):
    state = {"offset_h": 2.0}
    fake = _fake_mt5(state)
    connector = _connect(fake, monkeypatch, state=state)
    connector.get_tick("EURUSD")  # detects +2
    state["offset_h"] = 0.0      # broker genuinely switched to native UTC
    connector.request_offset_refresh()
    tick = connector.get_tick("EURUSD")
    assert connector.time_mode == NATIVE_MODE
    assert connector._server_offset_hours == pytest.approx(0.0)
    assert validate_tick(tick, now=FIXED_NOW).valid


def test_offset_change_does_not_reinterpret_emitted_ticks(monkeypatch):
    state = {"offset_h": 3.0}
    fake = _fake_mt5(state)
    connector = _connect(fake, monkeypatch, state=state)
    tick1 = connector.get_tick("EURUSD")
    emitted = tick1.time                            # converted at detection (+3)
    state["offset_h"] = 2.0                          # broker DST: 3 -> 2
    state["now"] = FIXED_NOW + timedelta(minutes=10) # ...ten minutes later
    connector.request_offset_refresh()
    tick2 = connector.get_tick("EURUSD")
    assert tick1.time == emitted                     # emitted tick never re-stamped
    assert tick2.time == FIXED_NOW + timedelta(minutes=10) - timedelta(seconds=1)
    assert tick2.time - emitted > timedelta(minutes=9, seconds=59)


# --------------------------------------------------------------------------- #
# Config plumbing
# --------------------------------------------------------------------------- #
def test_broker_dst_rule_defaults_and_loads():
    from binary_bot.config.settings import AppSettings

    assert AppSettings().mt5.broker_dst_rule == ""
    assert AppSettings(mt5={"broker_dst_rule": "eu"}).mt5.broker_dst_rule == "eu"


# --------------------------------------------------------------------------- #
# Current-season anchor must use the UTC transition instant, not UTC clock
# hours interpreted as broker wall-clock labels.
# --------------------------------------------------------------------------- #
def test_eu_spring_transition_anchor_uses_utc_instant():
    # EU clocks advance at 01:00 UTC. With current broker offset +3 at
    # 01:30 UTC, the current offset is summer (+3), hence winter is +2.
    rows = [
        _wall_epoch(2026, 3, 29, 2, 30),  # winter wall label, +2
        _wall_epoch(2026, 3, 29, 4, 30),  # summer wall label, +3
        _wall_epoch(2026, 12, 6, 11, 0),  # winter history, +2
    ]
    assigned, _, rule_applied = assign_utc_times(
        [float(e) for e in rows],
        3.0,
        rule="eu",
        now=datetime(2026, 3, 29, 1, 30, tzinfo=UTC),
    )
    assert rule_applied
    assert assigned == [
        datetime(2026, 3, 29, 0, 30, tzinfo=UTC),
        datetime(2026, 3, 29, 1, 30, tzinfo=UTC),
        datetime(2026, 12, 6, 9, 0, tzinfo=UTC),
    ]


def test_us_spring_transition_anchor_does_not_treat_utc_06_as_local_03():
    # US Eastern spring switch is 07:00 UTC. At 06:30 UTC the broker is
    # still on winter time (-5), even though the UTC hour is greater than 3.
    rows = [_wall_epoch(2026, 3, 8, 1, 30)]
    assigned, _, rule_applied = assign_utc_times(
        [float(e) for e in rows],
        -5.0,
        rule="us",
        now=datetime(2026, 3, 8, 6, 30, tzinfo=UTC),
    )
    assert rule_applied
    assert assigned == [datetime(2026, 3, 8, 6, 30, tzinfo=UTC)]


def test_us_fall_transition_anchor_remains_summer_until_06_utc():
    # US Eastern fall switch is 06:00 UTC. At 05:30 UTC the broker is still
    # on summer time (-4); this row is the first 01:30 pass.
    rows = [_wall_epoch(2026, 11, 1, 1, 30)]
    assigned, _, rule_applied = assign_utc_times(
        [float(e) for e in rows],
        -4.0,
        rule="us",
        now=datetime(2026, 11, 1, 5, 30, tzinfo=UTC),
    )
    assert rule_applied
    assert assigned == [datetime(2026, 11, 1, 5, 30, tzinfo=UTC)]
