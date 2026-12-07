"""Causal indicator primitives.

Every function returns an array aligned to the input where element ``i`` is
computed **only** from data ``0..i``. No function looks ahead. NaN/inf inputs
are sanitised defensively.
"""

from __future__ import annotations

import numpy as np


def as_series(values) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64)
    return np.where(np.isfinite(array), array, np.nan)


def rolling_mean(series: np.ndarray, period: int) -> np.ndarray:
    series = as_series(series)
    if period <= 0:
        raise ValueError("period must be positive")
    out = np.full(series.shape, np.nan, dtype=np.float64)
    cumsum = np.nancumsum(np.nan_to_num(series, nan=0.0))
    counts = np.cumsum(np.isfinite(series).astype(np.float64))
    if len(series) >= period:
        sums = cumsum[period - 1 :] - np.concatenate(([0.0], cumsum[:-period]))
        nums = counts[period - 1 :] - np.concatenate(([0.0], counts[:-period]))
        out[period - 1 :] = np.where(nums > 0, sums / np.where(nums > 0, nums, 1), np.nan)
    return out


def rolling_std(series: np.ndarray, period: int) -> np.ndarray:
    series = as_series(series)
    if period <= 0:
        raise ValueError("period must be positive")
    out = np.full(series.shape, np.nan, dtype=np.float64)
    for i in range(period - 1, len(series)):
        window = series[i - period + 1 : i + 1]
        valid = window[np.isfinite(window)]
        if valid.size >= 2:
            out[i] = float(np.std(valid, ddof=1))
    return out


def rolling_max(series: np.ndarray, period: int) -> np.ndarray:
    series = as_series(series)
    out = np.full(series.shape, np.nan, dtype=np.float64)
    for i in range(period - 1, len(series)):
        window = series[i - period + 1 : i + 1]
        valid = window[np.isfinite(window)]
        if valid.size:
            out[i] = float(np.max(valid))
    return out


def rolling_min(series: np.ndarray, period: int) -> np.ndarray:
    series = as_series(series)
    out = np.full(series.shape, np.nan, dtype=np.float64)
    for i in range(period - 1, len(series)):
        window = series[i - period + 1 : i + 1]
        valid = window[np.isfinite(window)]
        if valid.size:
            out[i] = float(np.min(valid))
    return out


def true_range(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    high = as_series(high)
    low = as_series(low)
    close = as_series(close)
    prev_close = np.concatenate(([np.nan], close[:-1]))
    tr = np.maximum(
        high - low,
        np.maximum(np.abs(high - prev_close), np.abs(low - prev_close)),
    )
    return tr


def wilder_smooth(series: np.ndarray, period: int) -> np.ndarray:
    """Wilder's smoothing (used by ATR, ADX, RSI)."""
    series = as_series(series)
    out = np.full(series.shape, np.nan, dtype=np.float64)
    if len(series) == 0:
        return out
    first = np.nanmean(series[:period])
    out[period - 1] = first
    alpha = 1.0 / period
    for i in range(period, len(series)):
        value = series[i]
        if not np.isfinite(value):
            out[i] = out[i - 1]
        else:
            out[i] = out[i - 1] + alpha * (value - out[i - 1])
    return out


def ema(series: np.ndarray, period: int) -> np.ndarray:
    series = as_series(series)
    out = np.full(series.shape, np.nan, dtype=np.float64)
    if len(series) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    out[period - 1] = np.nanmean(series[:period])
    for i in range(period, len(series)):
        value = series[i]
        out[i] = out[i - 1] if not np.isfinite(value) else alpha * value + (1 - alpha) * out[i - 1]
    return out


def slope(series: np.ndarray, period: int) -> np.ndarray:
    """Least-squares slope over the trailing window, per bar."""
    series = as_series(series)
    out = np.full(series.shape, np.nan, dtype=np.float64)
    x = np.arange(period, dtype=np.float64)
    x_mean = x.mean()
    denominator = float(np.sum((x - x_mean) ** 2))
    for i in range(period - 1, len(series)):
        window = series[i - period + 1 : i + 1]
        valid = np.isfinite(window)
        if valid.sum() < period // 2:
            continue
        y = np.nan_to_num(window, nan=np.nanmean(window[valid]))
        out[i] = float(np.sum((x - x_mean) * (y - y.mean())) / denominator)
    return out


def safe_divide(numerator: np.ndarray, denominator: np.ndarray, *, default: float = 0.0) -> np.ndarray:
    numerator = as_series(numerator)
    denominator = as_series(denominator)
    result = np.full(numerator.shape, default, dtype=np.float64)
    valid = np.isfinite(numerator) & np.isfinite(denominator) & (denominator != 0)
    result[valid] = numerator[valid] / denominator[valid]
    return result


def last_valid(series: np.ndarray) -> float | None:
    if series is None or len(series) == 0:
        return None
    valid = series[np.isfinite(series)]
    return float(valid[-1]) if valid.size else None
