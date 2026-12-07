"""Strategy 2 - Trend, Momentum and Acceleration Engine.

Hypothesis
----------
Directional momentum with positive acceleration and strong trend persistence
tends to persist over the next few minutes. A single indicator is never
sufficient: ADX (trend strength), +/-DI (direction), ROC (momentum), RSI
(exhaustion guard) and a custom acceleration measure must agree.

Abstention
----------
The strategy abstains in low-ADX ranges and at overbought/oversold extremes
where continuation risk is highest.
"""

from __future__ import annotations

import numpy as np

from binary_bot.data.types import Direction
from binary_bot.indicators import momentum as mi
from binary_bot.strategies.base import (
    Strategy,
    StrategyContext,
    StrategyResult,
    strength_from_signals,
)


class MomentumStrategy(Strategy):
    name = "momentum"
    version = "1.0"
    hypothesis = (
        "Confirmed directional momentum with positive acceleration and trend "
        "persistence continues over a one-minute horizon."
    )
    min_candles = 60
    suitable_regimes = ("trending", "volatility_expansion")

    def evaluate(self, context: StrategyContext) -> StrategyResult:
        if len(context.candles) < self.min_candles:
            return self._neutral(context, f"insufficient candles ({len(context.candles)})")
        if not self.regime_suitable(context.regime):
            return self._neutral(context, self.regime_unsuitable_reason(context))

        period = int(context.params.get("adx_period", 14))
        rsi_period = int(context.params.get("rsi_period", 14))
        roc_period = int(context.params.get("roc_period", 10))

        candles = context.candles
        high = np.array([c.high for c in candles], dtype=np.float64)
        low = np.array([c.low for c in candles], dtype=np.float64)
        close = np.array([c.close for c in candles], dtype=np.float64)

        adx = mi.adx(high, low, close, period)
        plus_di, minus_di = mi.directional_movement(high, low, close, period)
        rsi = mi.rsi(close, rsi_period)
        roc = mi.rate_of_change(close, roc_period)
        accel = mi.momentum_acceleration(close)
        persistence = mi.trend_persistence(close, 20)

        adx_value = float(adx[-1]) if np.isfinite(adx[-1]) else 0.0
        if adx_value < 18.0:
            return self._neutral(
                context,
                f"ADX {adx_value:.1f} below trend threshold",
                confidence=0.5,
                evidence={"adx": adx_value},
            )

        rsi_value = float(rsi[-1]) if np.isfinite(rsi[-1]) else 50.0
        roc_value = float(roc[-1]) if np.isfinite(roc[-1]) else 0.0
        accel_value = float(accel[-1]) if np.isfinite(accel[-1]) else 0.0
        persistence_value = float(persistence[-1]) if np.isfinite(persistence[-1]) else 0.5
        pdi = float(plus_di[-1]) if np.isfinite(plus_di[-1]) else 0.0
        mdi = float(minus_di[-1]) if np.isfinite(minus_di[-1]) else 0.0

        if rsi_value >= 78.0 or rsi_value <= 22.0:
            return self._neutral(
                context,
                f"RSI extreme ({rsi_value:.1f}); continuation unsafe",
                confidence=0.4,
                evidence={"rsi": rsi_value},
            )

        bullish = pdi > mdi and roc_value > 0 and accel_value >= 0
        bearish = mdi > pdi and roc_value < 0 and accel_value <= 0

        if bullish:
            strength = strength_from_signals(
                min(1.0, adx_value / 40.0) * 0.4,
                min(1.0, abs(roc_value) / 0.5) * 0.25,
                min(1.0, abs(accel_value) / 0.1) * 0.2,
                persistence_value * 0.15,
            )
            return self._result(
                context,
                direction=Direction.CALL,
                strength=strength,
                confidence=0.55 + 0.1 * persistence_value,
                reason=(
                    f"Momentum bullish: ADX {adx_value:.1f}, +DI {pdi:.1f} > -DI {mdi:.1f}, "
                    f"ROC {roc_value:.2f}%, accel {accel_value:.3f}%"
                ),
                evidence={
                    "adx": adx_value,
                    "plus_di": pdi,
                    "minus_di": mdi,
                    "rsi": rsi_value,
                    "roc": roc_value,
                    "acceleration": accel_value,
                    "persistence": persistence_value,
                },
                invalidating=["+DI crosses below -DI", "ADX falls below 18"],
            )

        if bearish:
            strength = strength_from_signals(
                min(1.0, adx_value / 40.0) * 0.4,
                min(1.0, abs(roc_value) / 0.5) * 0.25,
                min(1.0, abs(accel_value) / 0.1) * 0.2,
                persistence_value * 0.15,
            )
            return self._result(
                context,
                direction=Direction.PUT,
                strength=strength,
                confidence=0.55 + 0.1 * persistence_value,
                reason=(
                    f"Momentum bearish: ADX {adx_value:.1f}, -DI {mdi:.1f} > +DI {pdi:.1f}, "
                    f"ROC {roc_value:.2f}%, accel {accel_value:.3f}%"
                ),
                evidence={
                    "adx": adx_value,
                    "plus_di": pdi,
                    "minus_di": mdi,
                    "rsi": rsi_value,
                    "roc": roc_value,
                    "acceleration": accel_value,
                    "persistence": persistence_value,
                },
                invalidating=["-DI crosses below +DI", "ADX falls below 18"],
            )

        return self._neutral(
            context,
            f"momentum mixed (ADX {adx_value:.1f}, ROC {roc_value:.2f}, accel {accel_value:.3f})",
            confidence=0.45,
            evidence={"adx": adx_value, "roc": roc_value, "acceleration": accel_value},
        )
