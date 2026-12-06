from datetime import UTC, datetime, timedelta

import pytest

from binary_bot.research.performance import (
    TradeOutcome,
    break_even_win_rate,
    compute_metrics,
    statistical_uncertainty,
)


def _outcome(direction, result, index=0):
    base = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=index)
    return TradeOutcome(
        signal_id=f"s{index}",
        symbol="EURUSD",
        direction=direction,
        strategy="structure",
        regime="trending",
        entry_time=base,
        exit_time=base + timedelta(minutes=1),
        entry_price=1.1,
        exit_price=1.1001,
        outcome=result,
        strength=0.7,
    )


def test_break_even():
    assert break_even_win_rate(0.8) == pytest.approx(1 / 1.8)
    with pytest.raises(ValueError):
        break_even_win_rate(0)


def test_compute_metrics():
    outcomes = [
        _outcome("CALL", "win", 0),
        _outcome("CALL", "win", 1),
        _outcome("PUT", "loss", 2),
        _outcome("PUT", "tie", 3),
    ]
    metrics = compute_metrics(outcomes, scope="test", payout_ratio=0.8)
    assert metrics.total == 4
    assert metrics.calls == 2
    assert metrics.puts == 2
    assert metrics.wins == 2
    assert metrics.losses == 1
    assert metrics.ties == 1
    assert metrics.win_rate == pytest.approx(2 / 3)
    assert metrics.max_losing_streak == 1
    assert metrics.expected_value_per_unit is not None


def test_empty_metrics():
    metrics = compute_metrics([], scope="empty")
    assert metrics.total == 0
    assert metrics.win_rate is None


def test_wilson_interval():
    interval = statistical_uncertainty(60, 100)
    assert interval is not None
    assert 0.0 <= interval["ci_low"] <= interval["win_rate"] <= interval["ci_high"] <= 1.0
