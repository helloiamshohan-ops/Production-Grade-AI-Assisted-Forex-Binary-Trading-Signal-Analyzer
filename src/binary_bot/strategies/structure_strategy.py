"""Strategy 1 - Market Structure and Price Action Engine.

Hypothesis
----------
Short-term Forex price tends to continue in the direction of the prevailing
structural trend after a confirmed break of structure (BOS) or a change of
character (CHoCH), provided the break is backed by candle body strength rather
than a wick alone.

Causal design
-------------
Swings are labelled at their *confirmation* bar (``order`` bars after the
extremum). The strategy only reads confirmed swings, so a decision at time ``t``
never uses bars after ``t``. No signal repaints.

Invalidation
------------
A close back through the swing level that justified the entry invalidates the
bias.
"""

from __future__ import annotations

from binary_bot.data.types import Direction
from binary_bot.indicators import structure as st
from binary_bot.strategies.base import (
    Strategy,
    StrategyContext,
    StrategyResult,
    strength_from_signals,
)


class StructureStrategy(Strategy):
    name = "structure"
    version = "1.0"
    hypothesis = (
        "Confirmed breaks of market structure and changes of character, backed by "
        "candle body strength, indicate short-term continuation."
    )
    min_candles = 60
    suitable_regimes = ("trending", "volatility_expansion", "ranging")

    def evaluate(self, context: StrategyContext) -> StrategyResult:
        if len(context.candles) < self.min_candles:
            return self._neutral(context, f"insufficient candles ({len(context.candles)})")
        if not self.regime_suitable(context.regime):
            return self._neutral(context, self.regime_unsuitable_reason(context))

        order = int(context.params.get("swing_order", 3))
        candles = context.candles
        high = [c.high for c in candles]
        low = [c.low for c in candles]
        close = [c.close for c in candles]

        state = st.analyse_structure(high, low, close, order=order)
        body = st.candle_body_wick(candles[-10:])
        last = candles[-1]

        if state.last_swing_high is None or state.last_swing_low is None:
            return self._neutral(context, "no confirmed swings yet")

        bullish = state.trend == "up" and (state.bos or state.choch) and state.higher_lows
        bearish = state.trend == "down" and (state.bos or state.choch) and state.lower_highs

        body_support = body["avg_body_ratio"] >= 0.5
        if bullish and last.body > 0 and body_support:
            strength = strength_from_signals(
                0.55,
                0.2 if state.bos else 0.0,
                0.15 if state.choch else 0.0,
                min(1.0, body["avg_body_ratio"]) * 0.2,
            )
            return self._result(
                context,
                direction=Direction.CALL,
                strength=strength,
                confidence=0.6 + 0.2 * body["avg_body_ratio"],
                reason=(
                    f"Bullish structure ({state.trend}), "
                    f"{'BOS' if state.bos else 'CHoCH'} confirmed, body strength "
                    f"{body['avg_body_ratio']:.2f}"
                ),
                evidence={
                    "trend": state.trend,
                    "bos": state.bos,
                    "choch": state.choch,
                    "last_swing_high": state.last_swing_high,
                    "last_swing_low": state.last_swing_low,
                    "body_ratio": body["avg_body_ratio"],
                    "swing_order": order,
                },
                invalidating=[
                    f"close below swing low {state.last_swing_low:.5f}",
                ],
            )

        if bearish and last.body < 0 and body_support:
            strength = strength_from_signals(
                0.55,
                0.2 if state.bos else 0.0,
                0.15 if state.choch else 0.0,
                min(1.0, body["avg_body_ratio"]) * 0.2,
            )
            return self._result(
                context,
                direction=Direction.PUT,
                strength=strength,
                confidence=0.6 + 0.2 * body["avg_body_ratio"],
                reason=(
                    f"Bearish structure ({state.trend}), "
                    f"{'BOS' if state.bos else 'CHoCH'} confirmed, body strength "
                    f"{body['avg_body_ratio']:.2f}"
                ),
                evidence={
                    "trend": state.trend,
                    "bos": state.bos,
                    "choch": state.choch,
                    "last_swing_high": state.last_swing_high,
                    "last_swing_low": state.last_swing_low,
                    "body_ratio": body["avg_body_ratio"],
                    "swing_order": order,
                },
                invalidating=[
                    f"close above swing high {state.last_swing_high:.5f}",
                ],
            )

        return self._neutral(
            context,
            f"no confirmed break (trend={state.trend}, bos={state.bos}, choch={state.choch})",
            confidence=0.4,
            evidence={"trend": state.trend, "bos": state.bos, "choch": state.choch},
        )
