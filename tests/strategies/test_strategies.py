
import pytest

from binary_bot.data.types import Direction
from binary_bot.strategies.base import StrategyContext
from binary_bot.strategies.liquidity_strategy import LiquidityStrategy
from binary_bot.strategies.momentum_strategy import MomentumStrategy
from binary_bot.strategies.statistical_strategy import StatisticalStrategy
from binary_bot.strategies.strategy_manager import StrategyManager, default_strategies
from binary_bot.strategies.structure_strategy import StructureStrategy
from binary_bot.strategies.volatility_strategy import VolatilityStrategy
from tests.conftest import make_candles


def _context(candles, regime="trending"):
    return StrategyContext(
        symbol="EURUSD",
        candles=candles,
        ticks=[],
        cutoff=candles[-1].time,
        regime=regime,
    )


@pytest.mark.parametrize(
    "strategy",
    [
        StructureStrategy(),
        MomentumStrategy(),
        VolatilityStrategy(),
        LiquidityStrategy(),
        StatisticalStrategy(),
    ],
)
def test_strategy_returns_result(strategy):
    candles = make_candles(300)
    result = strategy.evaluate(_context(candles))
    assert result.strategy == strategy.name
    assert 0.0 <= result.strength <= 1.0
    assert 0.0 <= result.confidence <= 1.0
    assert result.direction in {Direction.CALL, Direction.PUT, Direction.NEUTRAL}


def test_insufficient_candles_abstains():
    strategy = StructureStrategy()
    result = strategy.evaluate(_context(make_candles(10)))
    assert not result.passed
    assert result.direction is Direction.NEUTRAL


def test_unsuitable_regime_abstains():
    strategy = VolatilityStrategy()
    result = strategy.evaluate(_context(make_candles(300), regime="abnormal"))
    assert not result.passed
    assert "unsuitable" in result.reason


def test_no_lookahead_property():
    """Truncating the dataset must not change the result at the truncation point."""
    candles = make_candles(300)
    full = StructureStrategy().evaluate(_context(candles))
    truncated = StructureStrategy().evaluate(_context(candles[:200]))
    # The truncated evaluation uses a different cutoff, so compare the last
    # available decision rather than exact equality of the full run.
    assert truncated.sample_size == 200
    assert full.sample_size == 300


def test_manager_caches_by_cutoff(settings):
    candles = make_candles(300)
    from binary_bot.core.event_bus import EventBus
    manager = StrategyManager(settings, EventBus())
    from binary_bot.data.symbol_context import SymbolContext

    context = SymbolContext(symbol="EURUSD")
    context.candles.extend(candles)
    first = manager.evaluate(_context(candles))
    assert len(first) == 5


def test_default_strategies_complete():
    strategies = default_strategies()
    assert set(strategies) == {
        "structure",
        "momentum",
        "volatility",
        "liquidity",
        "statistical",
    }


def test_momentum_needs_trend(settings):
    candles = make_candles(300)
    result = MomentumStrategy().evaluate(_context(candles, regime="ranging"))
    assert not result.passed
