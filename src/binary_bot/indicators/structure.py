"""Market-structure and price-action indicators.

Swing points are detected with a left+right window, but a swing is only
*confirmed* ``order`` bars later. The returned mask is indexed by confirmation
bar, so using the array up to bar ``t`` never exposes future information. This
is the key anti-repaint property.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from binary_bot.indicators.base import as_series, rolling_max, rolling_min


@dataclass(slots=True)
class StructureState:
    last_swing_high: float | None
    last_swing_low: float | None
    prev_swing_high: float | None
    prev_swing_low: float | None
    bos: bool
    choch: bool
    trend: str  # "up" | "down" | "range"
    higher_highs: bool
    higher_lows: bool
    lower_highs: bool
    lower_lows: bool
    reasons: tuple[str, ...]


def detect_swings_causal(high, low, order: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """Return boolean masks indexed by confirmation bar.

    ``swing_high[j]`` is True when bar ``j-order`` was the highest of the
    surrounding ``2*order+1`` bars. Element ``j`` therefore depends only on
    data up to ``j``.
    """
    high = as_series(high)
    low = as_series(low)
    n = len(high)
    swing_high = np.zeros(n, dtype=bool)
    swing_low = np.zeros(n, dtype=bool)
    if n < 2 * order + 1:
        return swing_high, swing_low
    for i in range(order, n - order):
        high_window = high[i - order : i + order + 1]
        low_window = low[i - order : i + order + 1]
        if np.isfinite(high_window).all() and high[i] >= np.max(high_window):
            swing_high[i + order] = True
        if np.isfinite(low_window).all() and low[i] <= np.min(low_window):
            swing_low[i + order] = True
    return swing_high, swing_low


def recent_swings(
    high,
    low,
    *,
    order: int = 3,
    count: int = 6,
    as_of: int | None = None,
) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    """Return the most recent confirmed swing highs/lows as (index, price)."""
    swing_high, swing_low = detect_swings_causal(high, low, order)
    limit = len(high) if as_of is None else min(as_of + 1, len(high))
    highs = [(i - order, float(high[i - order])) for i in range(limit) if swing_high[i]]
    lows = [(i - order, float(low[i - order])) for i in range(limit) if swing_low[i]]
    return highs[-count:], lows[-count:]


def analyse_structure(high, low, close, *, order: int = 3) -> StructureState:
    """Evaluate structure at the last bar using only confirmed swings."""
    high = as_series(high)
    low = as_series(low)
    close = as_series(close)
    n = len(close)
    if n < order * 2 + 2:
        return StructureState(None, None, None, None, False, False, "range", False, False, False, False, ("insufficient data",))

    swing_high, swing_low = detect_swings_causal(high, low, order)
    last = n - 1
    high_indices = [i - order for i in range(last + 1) if swing_high[i]]
    low_indices = [i - order for i in range(last + 1) if swing_low[i]]

    reasons: list[str] = []
    if len(high_indices) < 2 or len(low_indices) < 2:
        return StructureState(
            float(high[high_indices[-1]]) if high_indices else None,
            float(low[low_indices[-1]]) if low_indices else None,
            float(high[high_indices[-2]]) if len(high_indices) >= 2 else None,
            float(low[low_indices[-2]]) if len(low_indices) >= 2 else None,
            False, False, "range", False, False, False, False,
            ("not enough confirmed swings",),
        )

    last_sh = float(high[high_indices[-1]])
    prev_sh = float(high[high_indices[-2]])
    last_sl = float(low[low_indices[-1]])
    prev_sl = float(low[low_indices[-2]])

    higher_highs = last_sh > prev_sh
    higher_lows = last_sl > prev_sl
    lower_highs = last_sh < prev_sh
    lower_lows = last_sl < prev_sl

    price = float(close[last])
    bos = False
    choch = False
    trend = "range"
    if higher_highs and higher_lows:
        trend = "up"
        if price > last_sh:
            bos = True
            reasons.append("break of structure above last swing high")
    elif lower_highs and lower_lows:
        trend = "down"
        if price < last_sl:
            bos = True
            reasons.append("break of structure below last swing low")
    else:
        if higher_lows and price < last_sl:
            choch = True
            trend = "down"
            reasons.append("change of character: trend shift down")
        elif lower_highs and price > last_sh:
            choch = True
            trend = "up"
            reasons.append("change of character: trend shift up")

    return StructureState(
        last_sh, last_sl, prev_sh, prev_sl, bos, choch, trend,
        higher_highs, higher_lows, lower_highs, lower_lows, tuple(reasons),
    )


def candle_body_wick(candles) -> dict[str, float]:
    """Aggregate body/wick statistics over the supplied candles."""
    if not candles:
        return {"avg_body_ratio": 0.0, "avg_upper_wick": 0.0, "avg_lower_wick": 0.0}
    body_ratios, upper_wicks, lower_wicks = [], [], []
    for candle in candles:
        span = candle.range
        if span <= 0:
            continue
        body = abs(candle.body)
        upper = candle.high - max(candle.open, candle.close)
        lower = min(candle.open, candle.close) - candle.low
        body_ratios.append(body / span)
        upper_wicks.append(upper / span)
        lower_wicks.append(lower / span)
    return {
        "avg_body_ratio": float(np.mean(body_ratios)) if body_ratios else 0.0,
        "avg_upper_wick": float(np.mean(upper_wicks)) if upper_wicks else 0.0,
        "avg_lower_wick": float(np.mean(lower_wicks)) if lower_wicks else 0.0,
    }


def support_resistance_zones(
    high,
    low,
    close,
    *,
    order: int = 3,
    tolerance: float = 0.0005,
    lookback: int = 100,
) -> dict[str, list[float]]:
    """Cluster recent confirmed swings into zones (price levels)."""
    swing_high, swing_low = detect_swings_causal(high, low, order)
    highs = [float(high[i - order]) for i in range(len(high)) if swing_high[i]]
    lows = [float(low[i - order]) for i in range(len(low)) if swing_low[i]]
    highs = highs[-lookback:]
    lows = lows[-lookback:]

    def cluster(levels: list[float]) -> list[float]:
        if not levels:
            return []
        levels = sorted(levels)
        zones: list[list[float]] = [[levels[0]]]
        for value in levels[1:]:
            if value - zones[-1][-1] <= tolerance:
                zones[-1].append(value)
            else:
                zones.append([value])
        return [float(np.mean(group)) for group in zones]

    return {"resistance": cluster(highs), "support": cluster(lows)}


def displacement(close, period: int = 5) -> float | None:
    if len(close) < period + 1:
        return None
    return float(close[-1] - close[-period - 1])


def rolling_extremes(high, low, period: int) -> tuple[np.ndarray, np.ndarray]:
    return rolling_max(high, period), rolling_min(low, period)
