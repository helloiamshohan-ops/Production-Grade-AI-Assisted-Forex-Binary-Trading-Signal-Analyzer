"""Quantitative statistical indicators.

These are descriptive, not predictive claims. Every estimator reports its
sample size and uncertainty so downstream strategies can refuse to act when
the evidence is thin.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from binary_bot.indicators.base import as_series, rolling_mean, rolling_std


@dataclass(slots=True)
class ReturnDistribution:
    mean: float
    std: float
    skew: float
    count: int
    positive_ratio: float
    z_score_last: float


@dataclass(slots=True)
class StatisticalAssessment:
    mean_reversion: float | None
    momentum_persistence: float | None
    autocorrelation: float | None
    conditional_call_prob: float | None
    conditional_put_prob: float | None
    sample_size: int
    reasons: tuple[str, ...]


def rolling_return_distribution(returns, window: int = 60) -> ReturnDistribution | None:
    returns = as_series(returns)
    valid = returns[np.isfinite(returns)]
    if valid.size < window:
        return None
    window_values = valid[-window:]
    std = float(np.std(window_values, ddof=1))
    mean = float(np.mean(window_values))
    if std == 0:
        skew = 0.0
        z = 0.0
    else:
        skew = float(np.mean(((window_values - mean) / std) ** 3))
        z = float((window_values[-1] - mean) / std)
    return ReturnDistribution(
        mean=mean,
        std=std,
        skew=skew,
        count=int(window_values.size),
        positive_ratio=float(np.mean(window_values > 0)),
        z_score_last=z,
    )


def autocorrelation(returns, lag: int = 1) -> float | None:
    returns = as_series(returns)
    valid = returns[np.isfinite(returns)]
    if valid.size < lag + 10:
        return None
    x = valid[:-lag]
    y = valid[lag:]
    if np.std(x) == 0 or np.std(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def zscore(series, window: int = 60) -> np.ndarray:
    series = as_series(series)
    mean = rolling_mean(series, window)
    std = rolling_std(series, window)
    return (series - mean) / np.where(std == 0, np.nan, std)


def mean_reversion_score(close, window: int = 60) -> float | None:
    """Negative z-score: positive when price is below its rolling mean."""
    z = zscore(close, window)
    valid = z[np.isfinite(z)]
    if valid.size == 0:
        return None
    return float(-valid[-1])


def conditional_win_rate(
    returns,
    signal_mask,
    *,
    min_samples: int = 30,
) -> tuple[float | None, int]:
    """Empirical P(return > 0 | signal condition) and its sample size."""
    returns = as_series(returns)
    mask = np.asarray(signal_mask, dtype=bool)
    n = min(len(returns), len(mask))
    returns = returns[-n:]
    mask = mask[-n:]
    selected = returns[mask & np.isfinite(returns)]
    if selected.size < min_samples:
        return None, int(selected.size)
    return float(np.mean(selected > 0)), int(selected.size)


def momentum_persistence(returns, lookback: int = 10) -> float | None:
    """Fraction of the last ``lookback`` bars whose sign matched the prior bar."""
    returns = as_series(returns)
    valid = returns[np.isfinite(returns)]
    if valid.size < lookback + 2:
        return None
    recent = valid[-lookback - 1 :]
    signs = np.sign(recent)
    matches = np.mean(signs[1:] == signs[:-1])
    return float(matches)


def bootstrap_win_rate_ci(
    returns,
    mask,
    *,
    samples: int = 2000,
    confidence: float = 0.95,
    seed: int = 1234,
) -> tuple[float, float, float] | None:
    """Bootstrap CI for a conditional win rate. Returns (low, point, high)."""
    returns = as_series(returns)
    mask = np.asarray(mask, dtype=bool)
    n = min(len(returns), len(mask))
    selected = returns[-n:][mask[-n:] & np.isfinite(returns[-n:])]
    if selected.size < 10:
        return None
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, selected.size, size=(samples, selected.size))
    boot = np.mean(selected[draws] > 0.0, axis=1)
    alpha = (1.0 - confidence) / 2.0
    low = float(np.quantile(boot, alpha))
    high = float(np.quantile(boot, 1 - alpha))
    return low, float(np.mean(selected > 0)), high


def statistical_assessment(returns, *, window: int = 60, min_samples: int = 30) -> StatisticalAssessment:
    returns = as_series(returns)
    valid = returns[np.isfinite(returns)]
    reasons: list[str] = []
    if valid.size < window:
        reasons.append(f"only {valid.size} returns (< {window})")
        return StatisticalAssessment(None, None, None, None, None, int(valid.size), tuple(reasons))

    mr = mean_reversion_score(np.cumsum(valid), window)
    mp = momentum_persistence(valid)
    ac = autocorrelation(valid, 1)

    # Condition on the sign of the most recent return (simple, transparent).
    last_sign = valid[-1] > 0
    mask = valid > 0 if last_sign else valid < 0
    call_prob, call_n = conditional_win_rate(valid[:-1], mask[:-1], min_samples=min_samples)
    put_prob = 1.0 - call_prob if call_prob is not None else None
    if call_prob is None:
        reasons.append(f"conditional sample {call_n} < {min_samples}")
    if mp is not None and mp < 0.52:
        reasons.append("weak momentum persistence")

    return StatisticalAssessment(
        mean_reversion=mr,
        momentum_persistence=mp,
        autocorrelation=ac,
        conditional_call_prob=call_prob,
        conditional_put_prob=put_prob,
        sample_size=int(valid.size),
        reasons=tuple(reasons),
    )
