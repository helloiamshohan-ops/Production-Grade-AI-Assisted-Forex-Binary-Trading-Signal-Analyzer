"""Regression tests for expiry evaluation (audit finding: 1-minute expiry)."""

from datetime import UTC, datetime, timedelta

import pytest

from binary_bot.data.types import Candle, Direction, Tick
from binary_bot.research.backtester import Backtester
from binary_bot.research.expiry import (
    NEXT_OPEN_MODE,
    SAME_CLOSE_MODE,
    evaluate_ohlc_expiry,
    evaluate_tick_expiry,
    first_tick_at_or_after,
    resolve_outcome,
)
from tests.conftest import make_candles

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _tick(moment: datetime, bid: float = 1.10) -> Tick:
    return Tick("EURUSD", moment, bid, bid + 0.0001, volume=1.0, spread=0.0001)


def test_resolve_outcome_directions():
    assert resolve_outcome(Direction.CALL, 1.10, 1.11) == "win"
    assert resolve_outcome(Direction.PUT, 1.10, 1.09) == "win"
    assert resolve_outcome(Direction.CALL, 1.10, 1.09) == "loss"
    assert resolve_outcome(Direction.PUT, 1.10, 1.11) == "loss"
    assert resolve_outcome(Direction.CALL, 1.10, 1.10) == "tie"
    assert resolve_outcome(Direction.PUT, 1.10, 1.10) == "tie"


def test_first_tick_at_or_after_picks_earliest_observable():
    expiry = BASE + timedelta(minutes=1)
    ticks = [
        _tick(expiry - timedelta(seconds=5), 1.00),  # before expiry: ignored
        _tick(expiry + timedelta(seconds=7), 1.30),
        _tick(expiry + timedelta(seconds=2), 1.20),
    ]
    chosen = first_tick_at_or_after(ticks, expiry)
    assert chosen is not None
    assert chosen.time == expiry + timedelta(seconds=2)
    assert chosen.bid == 1.20


def test_first_tick_at_or_after_rejects_invalid_tick():
    expiry = BASE + timedelta(minutes=1)
    broken = Tick("EURUSD", expiry + timedelta(seconds=1), 1.20, 1.10)  # bid > ask
    valid = _tick(expiry + timedelta(seconds=2), 1.15)
    chosen = first_tick_at_or_after([broken, valid], expiry)
    assert chosen is not None and chosen.bid == 1.15


def test_first_tick_at_or_after_returns_none_when_unobserved():
    expiry = BASE + timedelta(minutes=1)
    assert first_tick_at_or_after([_tick(expiry - timedelta(seconds=1))], expiry) is None


def test_tick_expiry_settles_on_first_observable_tick():
    entry = BASE
    expiry = entry + timedelta(seconds=60)
    ticks = [
        _tick(expiry - timedelta(seconds=1), 1.00),
        _tick(expiry + timedelta(milliseconds=200), 1.25),
    ]
    evaluation = evaluate_tick_expiry(
        direction=Direction.CALL,
        entry_time=entry,
        entry_price=1.10,
        expiry_time=expiry,
        ticks=ticks,
    )
    assert evaluation is not None
    assert evaluation.mode == "tick"
    assert evaluation.exit_price == 1.25
    assert evaluation.outcome == "win"
    assert evaluation.exit_time == expiry + timedelta(milliseconds=200)


def test_tick_expiry_waits_for_observation():
    expiry = BASE + timedelta(seconds=60)
    evaluation = evaluate_tick_expiry(
        direction=Direction.CALL,
        entry_time=BASE,
        entry_price=1.10,
        expiry_time=expiry,
        ticks=[_tick(expiry - timedelta(seconds=1), 1.25)],
    )
    assert evaluation is None


def test_ohlc_next_open_uses_first_price_of_next_minute():
    entry = Candle("EURUSD", BASE, 1.10, 1.12, 1.09, 1.11)
    nxt = Candle("EURUSD", BASE + timedelta(minutes=1), 1.13, 1.14, 1.12, 1.13)
    evaluation = evaluate_ohlc_expiry(
        direction=Direction.CALL, entry_candle=entry, next_candle=nxt
    )
    assert evaluation is not None
    assert evaluation.mode == NEXT_OPEN_MODE
    assert evaluation.entry_price == 1.10
    assert evaluation.exit_price == 1.13
    assert evaluation.outcome == "win"
    assert evaluation.exit_time == nxt.time


def test_ohlc_next_open_requires_next_candle():
    entry = Candle("EURUSD", BASE, 1.10, 1.12, 1.09, 1.11)
    assert (
        evaluate_ohlc_expiry(direction=Direction.CALL, entry_candle=entry, next_candle=None)
        is None
    )


def test_ohlc_same_close_is_the_legacy_approximation():
    entry = Candle("EURUSD", BASE, 1.10, 1.12, 1.09, 1.11)
    evaluation = evaluate_ohlc_expiry(
        direction=Direction.CALL, entry_candle=entry, mode=SAME_CLOSE_MODE
    )
    assert evaluation is not None
    assert evaluation.mode == SAME_CLOSE_MODE
    assert evaluation.exit_price == 1.11


def test_ohlc_unknown_mode_rejected():
    entry = Candle("EURUSD", BASE, 1.10, 1.12, 1.09, 1.11)
    with pytest.raises(ValueError):
        evaluate_ohlc_expiry(direction=Direction.CALL, entry_candle=entry, mode="bogus")


class _RecordingManager:
    """Duck-typed strategy manager that records the context it was given."""

    def __init__(self) -> None:
        self.seen: list = []

    def evaluate(self, context):
        self.seen.append(context)
        return []


def test_backtest_history_excludes_pre_boundary_candle_by_default(settings):
    candles = make_candles(300)
    manager = _RecordingManager()
    backtester = Backtester(settings, manager)  # type: ignore[arg-type]
    backtester.run_symbol("EURUSD", candles)
    assert manager.seen, "expected at least one evaluation"
    first = manager.seen[0]
    entry_time = first.cutoff + timedelta(minutes=1)
    # Live decides before the boundary, so the candle closing at the boundary
    # is still forming and must not be part of the decision history.
    assert first.candles[-1].time == entry_time - timedelta(minutes=2)
    assert all(c.time < entry_time for c in first.candles)


def test_backtest_history_can_include_pre_boundary_candle(settings):
    candles = make_candles(300)
    manager = _RecordingManager()
    backtester = Backtester(settings, manager)  # type: ignore[arg-type]
    backtester.run_symbol("EURUSD", candles, include_pre_boundary_candle=True)
    first = manager.seen[0]
    entry_time = first.cutoff + timedelta(minutes=1)
    assert first.candles[-1].time == entry_time - timedelta(minutes=1)


def test_backtest_expiry_wiring_uses_next_open(settings):
    candles = make_candles(300)
    backtester = Backtester(settings, _RecordingManager())  # type: ignore[arg-type]
    entry = candles[10]
    nxt = candles[11]
    evaluation = backtester._evaluate_expiry(
        Direction.CALL, entry, nxt, None, NEXT_OPEN_MODE, 60.0
    )
    assert evaluation is not None
    assert evaluation.exit_price == nxt.open


def test_backtest_expiry_wiring_uses_ticks_when_supplied(settings):
    candles = make_candles(300)
    backtester = Backtester(settings, _RecordingManager())  # type: ignore[arg-type]
    entry = candles[10]
    expiry = entry.time + timedelta(seconds=60)
    ticks = [
        _tick(expiry - timedelta(seconds=1), 1.00),
        _tick(expiry + timedelta(seconds=3), 1.42),
    ]
    evaluation = backtester._evaluate_expiry(
        Direction.CALL, entry, candles[11], ticks, NEXT_OPEN_MODE, 60.0
    )
    assert evaluation is not None
    assert evaluation.mode == "tick"
    assert evaluation.exit_price == 1.42


def test_backtest_rejects_unknown_exit_mode(settings):
    backtester = Backtester(settings, _RecordingManager())  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        backtester.run_symbol("EURUSD", make_candles(300), exit_price_mode="bogus")
