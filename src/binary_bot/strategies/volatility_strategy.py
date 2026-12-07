"""Strategy 3 - Volatility and Market Regime Engine.

Hypothesis
----------
Volatility expansions that break the outer Bollinger band in the direction of
the prevailing short-term move mark the start of a directional impulse that
persists for a few minutes. Contractions and abnormal regimes are abstained
from, because they carry no reliable directional information.

This strategy is also the natural regime gate: it refuses to fire in
``abnormal``, ``unsuitable``, or ``volatility_contraction`` conditions.
"""

from __future__ import annotations

import numpy as np

from binary_bot.data.types import Direction
from binary_bot.indicators import momentum as mi
from binary_bot.indicators import volatility as vi
from binary_bot.strategies.base import (
    Strategy,
    StrategyContext,
    StrategyResult,
    strength_from_signals,
)


class VolatilityStrategy(Strategy):
    name = "volatility"
    version = "1.0"
    hypothesis = (
        "Directional breaks of the outer Bollinger band during volatility "
        "expansion indicate short-term impulse continuation."
    )
    min_candles = 60
    suitable_regimes = ("volatility_expansion", "trending")

    def evaluate(self, context: StrategyContext) -> StrategyResult:
        if len(context.candles) < self.min_candles:
            return self._neutral(context, f"insufficient candles ({len(context.candles)})")
        if not self.regime_suitable(context.regime):
            return self._neutral(context, self.regime_unsuitable_reason(context))

        atr_period = int(context.params.get("atr_period", 14))
        bb_period = int(context.params.get("bb_period", 20))
        bb_mult = float(context.params.get("bb_mult", 2.0))

        candles = context.candles
        high = np.array([c.high for c in candles], dtype=np.float64)
        low = np.array([c.low for c in candles], dtype=np.float64)
        close = np.array([c.close for c in candles], dtype=np.float64)

        atr_values = vi.atr(high, low, close, atr_period)
        atr_value = float(atr_values[-1])
        atr_average = float(np.nanmean(atr_values[-100:]))
        atr_ratio = atr_value / atr_average if atr_average > 0 else 0.0

        middle = vi.rolling_mean(close, bb_period)
        std = np.full(close.shape, np.nan, dtype=np.float64)
        for i in range(bb_period - 1, len(close)):
            std[i] = float(np.std(close[i - bb_period + 1 : i + 1], ddof=1))
        upper = middle + bb_mult * std
        lower = middle - bb_mult * std
        roc = mi.rate_of_change(close, 10)

        if not np.isfinite(atr_ratio) or atr_ratio < 1.05:
            return self._neutral(
                context,
                f"ATR ratio {atr_ratio:.2f} indicates no expansion",
                confidence=0.5,
                evidence={"atr_ratio": atr_ratio},
            )

        roc_value = float(roc[-1]) if np.isfinite(roc[-1]) else 0.0
        price = float(close[-1])
        above_upper = np.isfinite(upper[-1]) and price > float(upper[-1])
        below_lower = np.isfinite(lower[-1]) and price < float(lower[-1])

        if above_upper and roc_value > 0:
            strength = strength_from_signals(
                min(1.0, (atr_ratio - 1.0) / 1.0) * 0.4,
                min(1.0, abs(roc_value) / 0.4) * 0.3,
                0.3,
            )
            return self._result(
                context,
                direction=Direction.CALL,
                strength=strength,
                confidence=0.5 + min(0.2, (atr_ratio - 1.0) * 0.2),
                reason=(
                    f"Volatility expansion (ATR {atr_ratio:.2f}x) with close above upper band "
                    f"and ROC {roc_value:.2f}%"
                ),
                evidence={
                    "atr": atr_value,
                    "atr_ratio": atr_ratio,
                    "upper": float(upper[-1]),
                    "lower": float(lower[-1]),
                    "roc": roc_value,
                    "bb_width": float(vi.bollinger_width(close, bb_period, bb_mult)[-1]),
                },
                invalidating=["close back inside the bands", "ATR ratio falls below 1.0"],
            )

        if below_lower and roc_value < 0:
            strength = strength_from_signals(
                min(1.0, (atr_ratio - 1.0) / 1.0) * 0.4,
                min(1.0, abs(roc_value) / 0.4) * 0.3,
                0.3,
            )
            return self._result(
                context,
                direction=Direction.PUT,
                strength=strength,
                confidence=0.5 + min(0.2, (atr_ratio - 1.0) * 0.2),
                reason=(
                    f"Volatility expansion (ATR {atr_ratio:.2f}x) with close below lower band "
                    f"and ROC {roc_value:.2f}%"
                ),
                evidence={
                    "atr": atr_value,
                    "atr_ratio": atr_ratio,
                    "upper": float(upper[-1]),
                    "lower": float(lower[-1]),
                    "roc": roc_value,
                    "bb_width": float(vi.bollinger_width(close, bb_period, bb_mult)[-1]),
                },
                invalidating=["close back inside the bands", "ATR ratio falls below 1.0"],
            )

        return self._neutral(
            context,
            "expansion without a band break",
            confidence=0.45,
            evidence={"atr_ratio": atr_ratio, "roc": roc_value},
        )
