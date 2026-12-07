"""Trend, momentum and acceleration indicators."""

from __future__ import annotations

import numpy as np

from binary_bot.indicators.base import (
    as_series,
    ema,
    rolling_mean,
    safe_divide,
    slope,
    true_range,
    wilder_smooth,
)


def rsi(close, period: int = 14) -> np.ndarray:
    close = as_series(close)
    delta = np.diff(close, prepend=np.nan)
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    avg_gain = wilder_smooth(gain, period)
    avg_loss = wilder_smooth(loss, period)
    rs = safe_divide(avg_gain, avg_loss)
    return 100.0 - (100.0 / (1.0 + rs))


def rate_of_change(close, period: int = 10) -> np.ndarray:
    close = as_series(close)
    out = np.full(close.shape, np.nan, dtype=np.float64)
    if len(close) > period:
        previous = np.concatenate((np.full(period, np.nan), close[:-period]))
        out = safe_divide(close - previous, previous) * 100.0
    return out


def momentum_acceleration(close, fast: int = 5, slow: int = 20) -> np.ndarray:
    """Difference of fast/slow slopes, normalised by price (percent per bar)."""
    close = as_series(close)
    fast_slope = slope(close, fast)
    slow_slope = slope(close, slow)
    acceleration = safe_divide(fast_slope - slow_slope, close) * 100.0
    return acceleration


def directional_movement(high, low, close, period: int = 14):
    """Returns +DM, -DM and the directional indicator (+DI, -DI)."""
    high = as_series(high)
    low = as_series(low)
    close = as_series(close)
    up_move = np.diff(high, prepend=np.nan)
    down_move = -np.diff(low, prepend=np.nan)
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr = true_range(high, low, close)
    atr = wilder_smooth(tr, period)
    plus_di = safe_divide(wilder_smooth(plus_dm, period), atr) * 100.0
    minus_di = safe_divide(wilder_smooth(minus_dm, period), atr) * 100.0
    return plus_di, minus_di


def adx(high, low, close, period: int = 14) -> np.ndarray:
    plus_di, minus_di = directional_movement(high, low, close, period)
    di_sum = plus_di + minus_di
    dx = safe_divide(np.abs(plus_di - minus_di), di_sum) * 100.0
    return wilder_smooth(np.nan_to_num(dx, nan=0.0), period)


def trend_persistence(close, period: int = 20) -> np.ndarray:
    """Fraction of the last ``period`` bars that closed above their open."""
    close = as_series(close)
    out = np.full(close.shape, np.nan, dtype=np.float64)
    for i in range(period - 1, len(close)):
        window = close[i - period + 1 : i + 1]
        valid = window[np.isfinite(window)]
        if valid.size >= period // 2:
            out[i] = float(np.mean(np.diff(valid) > 0))
    return out


def relative_strength(close, benchmark, period: int = 20) -> np.ndarray:
    """Ratio of asset return to benchmark return over the window."""
    close = as_series(close)
    benchmark = as_series(benchmark)
    asset_ret = rate_of_change(close, period)
    bench_ret = rate_of_change(benchmark, period)
    return safe_divide(asset_ret, bench_ret)


def rsi_divergence(close, rsi_values, lookback: int = 20) -> float | None:
    """Simple divergence score in [-1, 1]; positive = bullish divergence."""
    close = as_series(close)
    rsi_values = as_series(rsi_values)
    if len(close) < lookback + 1:
        return None
    price_change = float(close[-1] - close[-lookback])
    rsi_change = float(rsi_values[-1] - rsi_values[-lookback])
    if not np.isfinite(price_change) or not np.isfinite(rsi_change):
        return None
    if price_change < 0 and rsi_change > 0:
        return 1.0
    if price_change > 0 and rsi_change < 0:
        return -1.0
    return 0.0


def ema_crossover(close, fast: int = 9, slow: int = 21) -> np.ndarray:
    """+1 when fast EMA above slow, -1 below, 0 when undefined."""
    fast_ema = ema(close, fast)
    slow_ema = ema(close, slow)
    cross = np.sign(fast_ema - slow_ema)
    cross[~np.isfinite(fast_ema) | ~np.isfinite(slow_ema)] = 0.0
    return cross


def rolling_mean_reference():
    return rolling_mean
