"""Regression tests for isolated strategy parameter contexts."""

from __future__ import annotations

from datetime import UTC, datetime

from binary_bot.core.event_bus import EventBus
from binary_bot.data.types import Direction
from binary_bot.strategies.base import Strategy, StrategyContext
from binary_bot.strategies.strategy_manager import StrategyManager


class _ParameterProbeStrategy(Strategy):
    min_candles = 0
    suitable_regimes = ("trending",)

    def __init__(self, name: str, observed: dict[str, dict]) -> None:
        self.name = name
        self._observed = observed

    @property
    def hypothesis(self) -> str:
        return "test parameter isolation"

    def evaluate(self, context: StrategyContext):
        self._observed[self.name] = dict(context.params)
        return self._neutral(context, "probe only")


def test_strategy_specific_parameters_do_not_leak_between_strategies(settings) -> None:
    observed: dict[str, dict] = {}
    strategy_settings = settings.strategies.model_copy(
        update={
            "params": {
                "first": {"first_only": 11, "shared": "first"},
                "second": {"second_only": 22, "shared": "second"},
                "third": {},
            }
        }
    )
    configured = settings.model_copy(update={"strategies": strategy_settings})
    manager = StrategyManager(
        configured,
        EventBus(),
        strategies={
            "first": _ParameterProbeStrategy("first", observed),
            "second": _ParameterProbeStrategy("second", observed),
            "third": _ParameterProbeStrategy("third", observed),
        },
    )
    cutoff = datetime(2026, 1, 1, tzinfo=UTC)
    context = StrategyContext(
        symbol="EURUSD",
        candles=[],
        ticks=[],
        cutoff=cutoff,
        regime="trending",
        params={"base": "shared-context"},
    )

    results = manager.evaluate(context)

    assert len(results) == 3
    assert observed["first"] == {
        "base": "shared-context",
        "first_only": 11,
        "shared": "first",
    }
    assert observed["second"] == {
        "base": "shared-context",
        "second_only": 22,
        "shared": "second",
    }
    assert observed["third"] == {"base": "shared-context"}
    # The manager must not mutate the caller's context while evaluating.
    assert context.params == {"base": "shared-context"}
