"""Strategy manager.

Owns the five engines, applies enable/parameter configuration, caches results
per candle (so a repeated precompute does not recompute), and publishes
evaluation events. Strategies are evaluated only against data at or before the
supplied cutoff.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import datetime

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import StrategyEvaluated
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import Direction
from binary_bot.indicators.volatility import regime_from_candles
from binary_bot.strategies.base import Strategy, StrategyContext, StrategyResult
from binary_bot.strategies.liquidity_strategy import LiquidityStrategy
from binary_bot.strategies.momentum_strategy import MomentumStrategy
from binary_bot.strategies.statistical_strategy import StatisticalStrategy
from binary_bot.strategies.structure_strategy import StructureStrategy
from binary_bot.strategies.volatility_strategy import VolatilityStrategy
from binary_bot.utils.helpers import new_id
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, candle_id

log = get_logger("strategies.manager", "strategy")


def default_strategies() -> dict[str, Strategy]:
    return {
        "structure": StructureStrategy(),
        "momentum": MomentumStrategy(),
        "volatility": VolatilityStrategy(),
        "liquidity": LiquidityStrategy(),
        "statistical": StatisticalStrategy(),
    }


class StrategyManager:
    def __init__(
        self,
        settings,
        event_bus: EventBus,
        strategies: dict[str, Strategy] | None = None,
    ) -> None:
        self._settings = settings
        self._bus = event_bus
        self._strategies = strategies or default_strategies()
        self._cache: dict[tuple[str, str], list[StrategyResult]] = {}
        self._cache_lock = threading.Lock()
        self._max_cache = 500
        self._runtime_enabled: dict[str, bool] = {}

    # -- configuration ------------------------------------------------------- #
    @property
    def strategies(self) -> dict[str, Strategy]:
        return dict(self._strategies)

    def enabled_strategies(self) -> list[Strategy]:
        return [
            strategy
            for name, strategy in self._strategies.items()
            if self.is_enabled(name)
        ]

    def set_strategy_enabled(self, name: str, enabled: bool) -> None:
        if name not in self._strategies:
            raise KeyError(f"unknown strategy: {name}")
        # Settings are frozen; manager holds a runtime override map.
        self._runtime_enabled[name] = enabled

    # -- evaluation ---------------------------------------------------------- #
    def evaluate(self, context: StrategyContext) -> list[StrategyResult]:
        results: list[StrategyResult] = []
        for strategy in self.enabled_strategies():
            # Each strategy receives its own parameter mapping. Mutating a
            # shared StrategyContext here lets one strategy's overrides leak
            # into later engines (especially when they reuse parameter names).
            strategy_context = replace(
                context,
                params={
                    **context.params,
                    **self._settings.strategies.params_for(strategy.name),
                },
            )
            try:
                result = strategy.evaluate(strategy_context)
            except Exception as exc:  # noqa: BLE001 - isolate a broken strategy
                log.exception("Strategy %s failed", strategy.name)
                result = StrategyResult(
                    strategy=strategy.name,
                    symbol=strategy_context.symbol,
                    direction=Direction.NEUTRAL,
                    strength=0.0,
                    confidence=0.0,
                    passed=False,
                    reason=f"evaluation error: {exc}",
                    regime=strategy_context.regime,
                    sample_size=len(strategy_context.candles),
                    hypothesis=strategy.hypothesis,
                )
            results.append(result)
            self._bus.publish(
                StrategyEvaluated(
                    evaluation_id=new_id("ev-"),
                    symbol=context.symbol,
                    strategy=strategy.name,
                    candle_id=candle_id(context.cutoff),
                    direction=result.direction.value,
                    strength=result.strength,
                    passed=result.passed,
                    regime=result.regime,
                    reason=result.reason,
                    evaluated_at=result.evaluated_at,
                    details=result.evidence,
                )
            )
        return results

    def evaluate_symbol(
        self,
        symbol: str,
        symbol_context: SymbolContext,
        cutoff: datetime,
    ) -> list[StrategyResult]:
        """Evaluate all enabled strategies for a symbol at a point in time."""
        cutoff = as_utc(cutoff)
        key = (symbol, candle_id(cutoff))
        with self._cache_lock:
            cached = self._cache.get(key)
        if cached is not None:
            return cached

        with symbol_context._lock:
            candles = [c for c in symbol_context.candles if as_utc(c.time) <= cutoff]
            ticks = [t for t in symbol_context.ticks if as_utc(t.time) <= cutoff]
            info = symbol_context.info
            quality = symbol_context.quality

        if len(candles) < 30:
            log.info("Insufficient candles for %s: %d < 30; skipping evaluation", symbol, len(candles))
            with symbol_context._lock:
                symbol_context.missing_reason = f"insufficient candles: {len(candles)}/30"
            return []

        spread = ticks[-1].spread if ticks else None
        regime = regime_from_candles(candles[-500:], spread=spread)
        context = StrategyContext(
            symbol=symbol,
            candles=candles,
            ticks=ticks[-2000:],
            cutoff=cutoff,
            regime=regime.regime,
            regime_reasons=tuple(regime.reasons),
            data_quality=quality,
            symbol_info=info,
        )
        results = self.evaluate(context)
        with symbol_context._lock:
            symbol_context.regime = regime.regime
            symbol_context.last_analysis_time = cutoff
            symbol_context.strategy_results = {
                result.strategy: {
                    "direction": result.direction.value,
                    "strength": result.strength,
                    "passed": result.passed,
                    "reason": result.reason,
                    "regime": result.regime,
                    "sample_size": result.sample_size,
                    "evidence": result.evidence,
                }
                for result in results
            }
            candidates = [r for r in results if r.is_candidate]
            if candidates:
                symbol_context.direction = candidates[0].direction
            elif any(r.direction is not Direction.NEUTRAL for r in results):
                symbol_context.direction = Direction.NEUTRAL
        with self._cache_lock:
            self._cache[key] = results
            if len(self._cache) > self._max_cache:
                self._cache.clear()
        return results

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()

    # -- runtime enable overrides -------------------------------------------- #
    def is_enabled(self, name: str) -> bool:
        if name in self._runtime_enabled:
            return self._runtime_enabled[name]
        if name in self._settings.strategies.enabled:
            return bool(self._settings.strategies.enabled[name])
        # Custom/test strategies not present in the config default to enabled.
        return True
