"""Strategy 4 - Liquidity and Key Price-Level Behaviour Engine.

Hypothesis
----------
Price that is actively rejected at objectively identifiable levels (confirmed
swing highs/lows, equal highs/lows, prior extremes) tends to continue away from
the level over the next few minutes.

Honest scope
------------
MT5 retail Forex tick volume is not centralized exchange volume. This strategy
observes *inferred price behaviour* around levels. It does **not** claim to see
institutional order flow, and a wick is not treated as proof of institutional
activity.
"""

from __future__ import annotations

import numpy as np

from binary_bot.data.types import Direction
from binary_bot.indicators import liquidity as li
from binary_bot.strategies.base import (
    Strategy,
    StrategyContext,
    StrategyResult,
    strength_from_signals,
)


class LiquidityStrategy(Strategy):
    name = "liquidity"
    version = "1.0"
    hypothesis = (
        "Active rejection at confirmed key levels and equal-high/low clusters "
        "indicates short-term continuation away from the level."
    )
    min_candles = 80
    suitable_regimes = ("trending", "ranging", "volatility_expansion")

    def evaluate(self, context: StrategyContext) -> StrategyResult:
        if len(context.candles) < self.min_candles:
            return self._neutral(context, f"insufficient candles ({len(context.candles)})")
        if not self.regime_suitable(context.regime):
            return self._neutral(context, self.regime_unsuitable_reason(context))

        order = int(context.params.get("swing_order", 3))
        tolerance = float(context.params.get("level_tolerance", 0.0005))

        candles = context.candles
        high = np.array([c.high for c in candles], dtype=np.float64)
        low = np.array([c.low for c in candles], dtype=np.float64)
        close = np.array([c.close for c in candles], dtype=np.float64)

        assessment = li.evaluate_levels(high, low, close, candles, order=order, tolerance=tolerance)
        if not assessment.levels:
            return self._neutral(context, "no key levels identified")

        nearest = assessment.levels[0]
        if not nearest.rejected:
            return self._neutral(
                context,
                f"no active rejection at {nearest.kind} {nearest.level:.5f}",
                confidence=0.4,
                evidence={"level": nearest.level, "kind": nearest.kind},
            )

        displacement = nearest.last_reaction_points
        touches = nearest.touches
        equal = nearest.equal_levels

        if nearest.kind == "support" and displacement > 0:
            strength = strength_from_signals(
                min(1.0, abs(displacement) / (abs(nearest.level) * 0.001 + 1e-9)) * 0.4,
                min(1.0, touches / 5.0) * 0.3,
                0.3 if equal else 0.1,
            )
            return self._result(
                context,
                direction=Direction.CALL,
                strength=strength,
                confidence=0.5 + min(0.25, touches * 0.03),
                reason=(
                    f"Rejection at support {nearest.level:.5f} ({touches} touches"
                    f"{', equal lows' if equal else ''}), displacement {displacement:.5f}"
                ),
                evidence={
                    "level": nearest.level,
                    "kind": nearest.kind,
                    "touches": touches,
                    "equal_levels": equal,
                    "displacement": displacement,
                    "previous_high": assessment.previous_high,
                    "previous_low": assessment.previous_low,
                    "note": "inferred price behaviour; not order flow",
                },
                invalidating=[f"close below support {nearest.level:.5f}"],
            )

        if nearest.kind == "resistance" and displacement > 0:
            strength = strength_from_signals(
                min(1.0, abs(displacement) / (abs(nearest.level) * 0.001 + 1e-9)) * 0.4,
                min(1.0, touches / 5.0) * 0.3,
                0.3 if equal else 0.1,
            )
            return self._result(
                context,
                direction=Direction.PUT,
                strength=strength,
                confidence=0.5 + min(0.25, touches * 0.03),
                reason=(
                    f"Rejection at resistance {nearest.level:.5f} ({touches} touches"
                    f"{', equal highs' if equal else ''}), displacement {displacement:.5f}"
                ),
                evidence={
                    "level": nearest.level,
                    "kind": nearest.kind,
                    "touches": touches,
                    "equal_levels": equal,
                    "displacement": displacement,
                    "previous_high": assessment.previous_high,
                    "previous_low": assessment.previous_low,
                    "note": "inferred price behaviour; not order flow",
                },
                invalidating=[f"close above resistance {nearest.level:.5f}"],
            )

        return self._neutral(
            context,
            f"price absorbed at {nearest.kind} {nearest.level:.5f}",
            confidence=0.4,
            evidence={"level": nearest.level, "kind": nearest.kind, "displacement": displacement},
        )
