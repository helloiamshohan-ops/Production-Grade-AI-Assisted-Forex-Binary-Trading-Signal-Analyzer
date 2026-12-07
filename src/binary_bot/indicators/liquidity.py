"""Key-level and inferred-liquidity behaviour.

MT5 retail Forex tick volume is **not** centralized exchange volume. Everything
here describes *inferred price behaviour* around objectively identifiable
levels. Nothing claims to observe institutional order flow.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from binary_bot.indicators.base import as_series
from binary_bot.indicators.structure import detect_swings_causal


@dataclass(slots=True)
class LevelAnalysis:
    level: float
    touches: int
    kind: str  # "resistance" | "support"
    rejected: bool
    last_reaction_points: float
    equal_levels: bool


@dataclass(slots=True)
class LiquidityAssessment:
    levels: list[LevelAnalysis]
    previous_high: float | None
    previous_low: float | None
    equal_highs: bool
    equal_lows: bool
    breakout_failure: bool
    displacement_after_reaction: float | None
    reasons: tuple[str, ...]


def previous_session_extremes(candles, lookback: int = 12) -> tuple[float | None, float | None]:
    if not candles:
        return None, None
    window = candles[-lookback:]
    return max(c.high for c in window), min(c.low for c in window)


def _cluster_touches(levels: list[float], tolerance: float) -> list[tuple[float, int]]:
    if not levels:
        return []
    levels = sorted(levels)
    clusters: list[list[float]] = [[levels[0]]]
    for value in levels[1:]:
        if value - clusters[-1][-1] <= tolerance:
            clusters[-1].append(value)
        else:
            clusters.append([value])
    return [(float(np.mean(group)), len(group)) for group in clusters]


def identify_key_levels(
    high,
    low,
    close,
    *,
    order: int = 3,
    tolerance: float = 0.0005,
    lookback: int = 100,
) -> list[LevelAnalysis]:
    """Cluster confirmed swings into support/resistance levels with touches."""
    swing_high, swing_low = detect_swings_causal(high, low, order)
    highs = [float(high[i - order]) for i in range(len(high)) if swing_high[i]][-lookback:]
    lows = [float(low[i - order]) for i in range(len(low)) if swing_low[i]][-lookback:]

    price = float(as_series(close)[-1])
    levels: list[LevelAnalysis] = []
    for level, touches in _cluster_touches(highs, tolerance):
        if level >= price:
            levels.append(
                LevelAnalysis(level, touches, "resistance", False, 0.0, touches >= 2)
            )
    for level, touches in _cluster_touches(lows, tolerance):
        if level <= price:
            levels.append(
                LevelAnalysis(level, touches, "support", False, 0.0, touches >= 2)
            )
    levels.sort(key=lambda item: abs(item.level - price))
    return levels


def evaluate_levels(
    high,
    low,
    close,
    candles,
    *,
    order: int = 3,
    tolerance: float = 0.0005,
) -> LiquidityAssessment:
    """Assess reactions around key levels using only completed bars."""
    high = as_series(high)
    low = as_series(low)
    close = as_series(close)
    reasons: list[str] = []
    if len(close) < 20:
        return LiquidityAssessment([], None, None, False, False, False, None, ("insufficient data",))

    levels = identify_key_levels(high, low, close, order=order, tolerance=tolerance)
    prev_high, prev_low = previous_session_extremes(candles)

    price = float(close[-1])
    equal_highs = any(level.kind == "resistance" and level.equal_levels for level in levels)
    equal_lows = any(level.kind == "support" and level.equal_levels for level in levels)

    breakout_failure = False
    nearest = levels[0] if levels else None
    displacement = None
    if nearest is not None:
        distance = abs(price - nearest.level)
        atr_proxy = float(np.mean(high[-14:] - low[-14:])) if len(high) >= 14 else 0.0
        touched = distance <= max(atr_proxy * 0.5, 1e-9)
        if touched:
            # Reaction: how far price moved away from the level on the last bar.
            displacement = (price - nearest.level) * (1 if nearest.kind == "support" else -1)
            rejected = displacement > 0
            nearest.rejected = rejected
            nearest.last_reaction_points = displacement
            reasons.append(
                f"{'rejection' if rejected else 'absorption'} at {nearest.kind} "
                f"{nearest.level:.5f}"
            )
            if not rejected and abs(price - nearest.level) < (atr_proxy * 0.1):
                breakout_failure = True
        else:
            reasons.append("price not at a key level")
    else:
        reasons.append("no key levels identified")

    return LiquidityAssessment(
        levels=levels[:6],
        previous_high=prev_high,
        previous_low=prev_low,
        equal_highs=equal_highs,
        equal_lows=equal_lows,
        breakout_failure=breakout_failure,
        displacement_after_reaction=displacement,
        reasons=tuple(reasons),
    )


def tick_activity(ticks) -> dict[str, float]:
    """Descriptive tick statistics (labelled inferred, not order flow)."""
    if not ticks:
        return {"count": 0.0, "avg_volume": 0.0, "max_volume": 0.0}
    volumes = np.array([t.volume for t in ticks], dtype=np.float64)
    volumes = volumes[np.isfinite(volumes)]
    if volumes.size == 0:
        return {"count": 0.0, "avg_volume": 0.0, "max_volume": 0.0}
    return {
        "count": float(volumes.size),
        "avg_volume": float(np.mean(volumes)),
        "max_volume": float(np.max(volumes)),
    }
