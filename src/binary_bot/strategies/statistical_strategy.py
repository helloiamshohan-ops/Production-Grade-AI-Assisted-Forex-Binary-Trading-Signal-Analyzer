"""Strategy 5 - Quantitative Statistical Pattern Engine.

Hypothesis
----------
Conditional return probabilities estimated on rolling windows contain
short-lived information. When the empirical probability of an up-return exceeds
a threshold with an adequate sample, and simple persistence/mean-reversion
checks agree, a directional candidate is produced.

Anti-overfitting
----------------
- Minimum sample size enforced.
- Bootstrap confidence interval reported with every candidate.
- Multiple-testing is acknowledged: the strategy is one of five and its
  acceptance is gated by the research subsystem out-of-sample, not by its own
  in-sample numbers.
- No machine learning: the estimator is transparent rolling counts.
"""

from __future__ import annotations

import numpy as np

from binary_bot.data.types import Direction
from binary_bot.indicators import statistics as si
from binary_bot.strategies.base import (
    Strategy,
    StrategyContext,
    StrategyResult,
    strength_from_signals,
)


class StatisticalStrategy(Strategy):
    name = "statistical"
    version = "1.0"
    hypothesis = (
        "Rolling conditional return probabilities and short-term persistence "
        "contain weak, short-lived predictive information at the one-minute scale."
    )
    min_candles = 80
    suitable_regimes = ("trending", "ranging", "volatility_expansion")

    def evaluate(self, context: StrategyContext) -> StrategyResult:
        if len(context.candles) < self.min_candles:
            return self._neutral(context, f"insufficient candles ({len(context.candles)})")
        if not self.regime_suitable(context.regime):
            return self._neutral(context, self.regime_unsuitable_reason(context))

        window = int(context.params.get("window", 60))
        min_samples = int(context.params.get("min_samples", 60))
        prob_threshold = float(context.params.get("prob_threshold", 0.55))

        closes = np.array([c.close for c in context.candles], dtype=np.float64)
        log_returns = np.diff(np.log(np.where(closes > 0, closes, np.nan)))
        returns = np.nan_to_num(log_returns, nan=0.0)

        assessment = si.statistical_assessment(returns, window=window, min_samples=min_samples)
        if assessment.sample_size < min_samples:
            return self._neutral(
                context,
                f"sample {assessment.sample_size} < {min_samples}",
                confidence=0.3,
                evidence={"sample_size": assessment.sample_size},
            )

        last_return = float(returns[-1])
        persistence = assessment.momentum_persistence
        call_prob = assessment.conditional_call_prob

        # Bootstrap CI for the conditional probability (labelled uncertainty).
        mask = returns[:-1] > 0 if last_return > 0 else returns[:-1] < 0
        ci = si.bootstrap_win_rate_ci(returns[:-1], mask, samples=1000, seed=7)
        ci_low, ci_point, ci_high = ci if ci is not None else (None, None, None)

        evidence = {
            "sample_size": assessment.sample_size,
            "conditional_call_prob": call_prob,
            "momentum_persistence": persistence,
            "autocorrelation": assessment.autocorrelation,
            "mean_reversion": assessment.mean_reversion,
            "last_return": last_return,
            "bootstrap_ci": [ci_low, ci_point, ci_high],
            "note": "research score; conditional probability is in-sample",
        }

        # Continuation: recent up move + persistence + above-threshold probability.
        if (
            last_return > 0
            and persistence is not None
            and persistence >= 0.55
            and call_prob is not None
            and call_prob >= prob_threshold
        ):
            strength = strength_from_signals(
                clamp_unit((call_prob - 0.5) / 0.2),
                clamp_unit((persistence - 0.5) / 0.2),
            )
            return self._result(
                context,
                direction=Direction.CALL,
                strength=strength,
                confidence=clamp_unit((call_prob - 0.5) / 0.15) * 0.5 + 0.3,
                reason=(
                    f"Statistical continuation: P(up)={call_prob:.2f} "
                    f"(CI {ci_low:.2f}-{ci_high:.2f}), persistence {persistence:.2f}"
                ),
                evidence=evidence,
                invalidating=["conditional probability falls below 0.52"],
            )

        if (
            last_return < 0
            and persistence is not None
            and persistence >= 0.55
            and call_prob is not None
            and call_prob is not None
            and (1.0 - call_prob) >= prob_threshold
        ):
            assert call_prob is not None
            put_prob = 1.0 - call_prob
            strength = strength_from_signals(
                clamp_unit((put_prob - 0.5) / 0.2),
                clamp_unit((persistence - 0.5) / 0.2),
            )
            return self._result(
                context,
                direction=Direction.PUT,
                strength=strength,
                confidence=clamp_unit((put_prob - 0.5) / 0.15) * 0.5 + 0.3,
                reason=(
                    f"Statistical continuation: P(down)={put_prob:.2f} "
                    f"(CI {1 - (ci_high or 0.0):.2f}-{1 - (ci_low or 0.0):.2f}), "
                    f"persistence {persistence:.2f}"
                ),
                evidence=evidence,
                invalidating=["conditional probability falls below 0.52"],
            )

        # Mean reversion: extreme z-score against the rolling mean.
        z = float(si.zscore(closes, window)[-1]) if np.isfinite(si.zscore(closes, window)[-1]) else 0.0
        evidence["z_score"] = z
        if z <= -2.0 and last_return < 0:
            strength = strength_from_signals(clamp_unit(abs(z) / 4.0))
            return self._result(
                context,
                direction=Direction.CALL,
                strength=strength,
                confidence=0.4,
                reason=f"Mean-reversion: z={z:.2f} below rolling mean after a down bar",
                evidence=evidence,
                invalidating=["close makes a new local low"],
            )
        if z >= 2.0 and last_return > 0:
            strength = strength_from_signals(clamp_unit(abs(z) / 4.0))
            return self._result(
                context,
                direction=Direction.PUT,
                strength=strength,
                confidence=0.4,
                reason=f"Mean-reversion: z={z:.2f} above rolling mean after an up bar",
                evidence=evidence,
                invalidating=["close makes a new local high"],
            )

        return self._neutral(
            context,
            f"no statistical edge (P={call_prob}, persistence={persistence}, z={z:.2f})",
            confidence=0.35,
            evidence=evidence,
        )


def clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, value))
