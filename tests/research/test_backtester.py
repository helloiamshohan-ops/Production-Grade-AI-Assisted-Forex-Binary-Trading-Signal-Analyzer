from datetime import UTC, timedelta
from types import SimpleNamespace

import binary_bot.research.backtester as backtester_module
from binary_bot.core.event_bus import EventBus
from binary_bot.data.types import Tick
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


def test_backtest_uses_only_ticks_visible_at_cutoff_for_spread_gate(
    settings, monkeypatch
):
    candles = make_candles(90)
    cutoff = candles[60].time
    visible_tick = Tick(
        symbol="EURUSD",
        time=cutoff,
        bid=1.1000,
        ask=1.1004,
        spread=0.0004,
        source="test",
    )
    future_tick = Tick(
        symbol="EURUSD",
        time=cutoff + timedelta(seconds=30),
        bid=1.1000,
        ask=1.1008,
        spread=0.0008,
        source="test",
    )
    foreign_pair_tick = Tick(
        symbol="GBPUSD",
        time=cutoff,
        bid=1.2500,
        ask=1.2510,
        spread=0.0010,
        source="test",
    )
    invalid_tick = Tick(
        symbol="EURUSD",
        time=cutoff,
        bid=0.0,
        ask=1.1004,
        spread=1.1004,
        source="test",
    )

    class CaptureManager:
        def __init__(self):
            self.contexts = []

        def evaluate(self, context):
            self.contexts.append(context)
            return []

    manager = CaptureManager()
    observed_spreads = []

    def fake_regime(history, *, spread=None):
        observed_spreads.append(spread)
        return SimpleNamespace(regime="ranging")

    monkeypatch.setattr(backtester_module, "regime_from_candles", fake_regime)
    result = Backtester(settings, manager).run_symbol(
        "EURUSD",
        candles,
        ticks=[future_tick, foreign_pair_tick, invalid_tick, visible_tick],
    )

    assert result.evaluated_candles > 0
    first_context = manager.contexts[0]
    assert first_context.cutoff == cutoff
    assert first_context.ticks == [visible_tick]
    assert first_context.ticks[-1].time <= first_context.cutoff
    assert observed_spreads[0] == visible_tick.spread
    assert first_context.data_quality is not None
    assert first_context.data_quality.score == 0.6
    assert first_context.data_quality.insufficient_history
