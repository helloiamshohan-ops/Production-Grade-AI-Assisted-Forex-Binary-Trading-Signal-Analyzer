from datetime import UTC

from binary_bot.core.event_bus import EventBus
from binary_bot.research.backtester import Backtester
from binary_bot.research.calibration import calibration_report
from binary_bot.research.performance import aggregate_by
from binary_bot.research.reporting import render_backtest_report
from binary_bot.strategies.strategy_manager import StrategyManager
from tests.conftest import make_candles


def test_backtest_produces_outcomes(settings):
    candles = make_candles(300)
    manager = StrategyManager(settings, EventBus())
    backtester = Backtester(settings, manager)
    result = backtester.run_symbol("EURUSD", candles)
    assert result.evaluated_candles > 0
    assert result.metrics is not None
    for outcome in result.outcomes:
        assert outcome.outcome in {"win", "loss", "tie"}


def test_backtest_short_history_skips(settings):
    manager = StrategyManager(settings, EventBus())
    backtester = Backtester(settings, manager)
    result = backtester.run_symbol("EURUSD", make_candles(20))
    assert result.evaluated_candles == 0


def test_no_lookahead_outcome_classification():
    """Entry is the open, exit is the close; never the reverse."""
    from datetime import datetime

    from binary_bot.data.types import Candle, Direction
    from binary_bot.research.backtester import Backtester

    base = datetime(2026, 1, 1, tzinfo=UTC)
    bullish = Candle("EURUSD", base, 1.10, 1.12, 1.09, 1.11)
    assert Backtester._classify(Direction.CALL, bullish) == "win"
    assert Backtester._classify(Direction.PUT, bullish) == "loss"
    doji = Candle("EURUSD", base, 1.10, 1.12, 1.09, 1.10)
    assert Backtester._classify(Direction.CALL, doji) == "tie"


def test_report_rendering(settings):
    candles = make_candles(300)
    manager = StrategyManager(settings, EventBus())
    result = Backtester(settings, manager).run_symbol("EURUSD", candles)
    report = render_backtest_report([result])
    assert "Backtest Report" in report
    assert "break-even" in report.lower()


def test_calibration_report_handles_empty():
    report = calibration_report([])
    assert not report.usable_as_probability


def test_aggregate_by_pair(settings):
    candles = make_candles(300)
    manager = StrategyManager(settings, EventBus())
    result = Backtester(settings, manager).run_symbol("EURUSD", candles)
    if not result.outcomes:
        assert aggregate_by([], "pair") == {}
        return
    grouped = aggregate_by(result.outcomes, "pair")
    assert "EURUSD" in grouped
