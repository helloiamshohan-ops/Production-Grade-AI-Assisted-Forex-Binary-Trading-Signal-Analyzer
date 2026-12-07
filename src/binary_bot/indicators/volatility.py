"""Volatility and market-regime indicators."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from binary_bot.indicators.base import (
    as_series,
    rolling_mean,
    safe_divide,
    true_range,
    wilder_smooth,
)


def atr(high, low, close, period: int = 14) -> np.ndarray:
    tr = true_range(as_series(high), as_series(low), as_series(close))
    return wilder_smooth(tr, period)


def realized_volatility(returns, window: int = 20) -> np.ndarray:
    """Rolling standard deviation of returns (per-bar, not annualised)."""
    returns = as_series(returns)
    out = np.full(returns.shape, np.nan, dtype=np.float64)
    for i in range(window - 1, len(returns)):
        window_values = returns[i - window + 1 : i + 1]
        valid = window_values[np.isfinite(window_values)]
        if valid.size >= max(2, window // 2):
            out[i] = float(np.std(valid, ddof=1))
    return out


def bollinger_width(close, period: int = 20, mult: float = 2.0) -> np.ndarray:
    close = as_series(close)
    middle = rolling_mean(close, period)
    std = np.full(close.shape, np.nan, dtype=np.float64)
    for i in range(period - 1, len(close)):
        window = close[i - period + 1 : i + 1]
        valid = window[np.isfinite(window)]
        if valid.size >= 2:
            std[i] = float(np.std(valid, ddof=1))
    return safe_divide(2.0 * mult * std, middle)


def average_true_range_percent(atr_values, close) -> np.ndarray:
    return safe_divide(as_series(atr_values), as_series(close)) * 100.0


@dataclass(slots=True)
class RegimeAssessment:
    regime: str
    atr: float | None
    atr_ratio: float | None
    bb_width: float | None
    realized_vol: float | None
    trend_strength: float | None
    reasons: tuple[str, ...]


def classify_regime(
    *,
    atr_value: float | None,
    atr_ratio: float | None,
    bb_width: float | None,
    realized_vol: float | None,
    trend_strength: float | None,
    spread_percent: float | None,
    atr_percent: float | None = None,
) -> RegimeAssessment:
    """Classify conditions into a conservative regime label.

    The classifier is deliberately abstention-heavy: uncertain or extreme
    conditions return ``unsuitable``/``abnormal`` so downstream strategies can
    refuse to act.
    """
    reasons: list[str] = []
    if atr_value is None or atr_ratio is None:
        return RegimeAssessment("unsuitable", atr_value, atr_ratio, bb_width, realized_vol, trend_strength, ("insufficient data",))

    # Priority-ordered classification: unsuitable and abnormal are terminal and
    # must never be overwritten by a milder label.
    regime = "ranging"
    if atr_ratio >= 1.5:
        regime = "abnormal"
        reasons.append(f"ATR {atr_ratio:.2f}x average")
    elif atr_ratio >= 1.2:
        regime = "volatility_expansion"
        reasons.append(f"ATR {atr_ratio:.2f}x average (expansion)")
    elif atr_ratio <= 0.6:
        regime = "volatility_contraction"
        reasons.append(f"ATR {atr_ratio:.2f}x average (contraction)")

    if bb_width is not None:
        if bb_width >= 0.02 and regime not in {"abnormal"}:
            regime = "volatility_expansion"
            reasons.append(f"BB width {bb_width:.4f} wide")
        elif bb_width <= 0.004 and regime not in {"abnormal"}:
            regime = "volatility_contraction"
            reasons.append(f"BB width {bb_width:.4f} narrow")

    if trend_strength is not None and regime in {"ranging", "volatility_expansion"}:
        if trend_strength >= 25.0:
            regime = "trending"
            reasons.append(f"ADX {trend_strength:.1f} (trend)")
        elif trend_strength < 20.0 and regime == "ranging":
            reasons.append(f"ADX {trend_strength:.1f} (range)")

    # Spread gate: both quantities must be in the same unit (percent of
    # price). Comparing spread_percent (%) against atr_value (price) made the
    # ratio enormous for every real instrument and forced "unsuitable" on
    # essentially every evaluation with a live spread.
    if spread_percent is not None and atr_percent is not None and atr_percent > 0:
        spread_ratio = spread_percent / atr_percent
        if spread_ratio > 0.5:
            regime = "unsuitable"
            reasons.append(
                f"spread {spread_percent:.4f}% of price > 50% of ATR {atr_percent:.4f}%"
            )

    if regime == "abnormal":
        reasons.append("abnormally volatile; directional signals unsafe")
    return RegimeAssessment(
        regime, atr_value, atr_ratio, bb_width, realized_vol, trend_strength, tuple(reasons)
    )


def candle_range_statistics(candles) -> dict[str, float]:
    if not candles:
        return {"mean_range": 0.0, "median_range": 0.0, "max_range": 0.0}
    ranges = np.array([c.range for c in candles], dtype=np.float64)
    return {
        "mean_range": float(np.mean(ranges)),
        "median_range": float(np.median(ranges)),
        "max_range": float(np.max(ranges)),
    }


def regime_from_candles(candles, *, atr_period: int = 14, spread: float | None = None) -> RegimeAssessment:
    """Compute a regime label from completed candles (point-in-time safe)."""
    from binary_bot.indicators import momentum as mi

    if len(candles) < 30:
        return RegimeAssessment("unsuitable", None, None, None, None, None, ("insufficient candles",))
    high = np.array([c.high for c in candles], dtype=np.float64)
    low = np.array([c.low for c in candles], dtype=np.float64)
    close = np.array([c.close for c in candles], dtype=np.float64)
    atr_values = atr(high, low, close, atr_period)
    atr_value = float(atr_values[-1])
    atr_average = float(np.nanmean(atr_values[-100:]))
    atr_ratio = atr_value / atr_average if atr_average > 0 else 0.0
    bb_width = float(bollinger_width(close, 20)[-1])
    returns = np.diff(np.log(np.where(close > 0, close, np.nan)))
    realized = float(np.nanstd(returns[-20:])) if np.isfinite(returns[-20:]).sum() > 2 else None
    adx_value = float(mi.adx(high, low, close, atr_period)[-1])
    close_last = float(close[-1]) if len(close) else 0.0
    spread_percent = (spread / close_last * 100.0) if spread and close_last else None
    atr_percent = (atr_value / close_last * 100.0) if atr_value == atr_value and close_last else None
    return classify_regime(
        atr_value=atr_value,
        atr_ratio=atr_ratio,
        bb_width=bb_width,
        realized_vol=realized,
        trend_strength=adx_value,
        spread_percent=spread_percent,
        atr_percent=atr_percent,
    )
