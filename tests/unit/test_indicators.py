import numpy as np
import pytest

from binary_bot.indicators import liquidity as li
from binary_bot.indicators import momentum as mi
from binary_bot.indicators import statistics as si
from binary_bot.indicators import structure as st
from binary_bot.indicators import volatility as vi
from binary_bot.indicators.base import rolling_mean


@pytest.fixture
def series():
    rng = np.random.default_rng(3)
    close = np.cumsum(rng.normal(0, 1, 200)) + 100
    high = close + np.abs(rng.normal(0, 0.5, 200))
    low = close - np.abs(rng.normal(0, 0.5, 200))
    return high, low, close


def test_rolling_mean_correct():
    values = np.arange(1.0, 11.0)
    result = rolling_mean(values, 5)
    assert result[4] == pytest.approx(3.0)
    assert result[-1] == pytest.approx(8.0)


def test_causal_truncation_rsi(series):
    _, _, close = series
    full = mi.rsi(close, 14)
    truncated = mi.rsi(close[:120], 14)
    assert np.isclose(full[119], truncated[-1])


def test_causal_truncation_atr(series):
    high, low, close = series
    full = vi.atr(high, low, close, 14)
    truncated = vi.atr(high[:120], low[:120], close[:120], 14)
    assert np.isclose(full[119], truncated[-1])


def test_causal_truncation_adx(series):
    high, low, close = series
    full = mi.adx(high, low, close, 14)
    truncated = mi.adx(high[:120], low[:120], close[:120], 14)
    assert np.isclose(full[119], truncated[-1])


def test_swings_are_causal(series):
    high, low, _ = series
    swing_high, swing_low = st.detect_swings_causal(high, low, 3)
    assert len(swing_high) == len(high)
    # A confirmation at index j cannot depend on bars after j.
    full = st.detect_swings_causal(high, low, 3)[0][:150]
    truncated = st.detect_swings_causal(high[:150], low[:150], 3)[0]
    assert np.array_equal(full, truncated)


def test_structure_state(series):
    high, low, close = series
    state = st.analyse_structure(high, low, close, order=3)
    assert state.trend in {"up", "down", "range"}


def test_regime_classification_abstains():
    regime = vi.classify_regime(
        atr_value=0.001,
        atr_ratio=3.0,
        bb_width=0.05,
        realized_vol=None,
        trend_strength=10.0,
        spread_percent=None,
    )
    assert regime.regime == "abnormal"


def test_statistical_assessment_requires_samples():
    returns = np.array([0.001] * 10)
    assessment = si.statistical_assessment(returns, window=60, min_samples=30)
    assert assessment.sample_size < 60
    assert assessment.conditional_call_prob is None


def test_bootstrap_ci_bounded():
    rng = np.random.default_rng(5)
    returns = rng.normal(0, 0.001, 200)
    mask = returns > 0
    ci = si.bootstrap_win_rate_ci(returns, mask, samples=200, seed=1)
    assert ci is not None
    low, point, high = ci
    assert 0.0 <= low <= point <= high <= 1.0


def test_liquidity_levels_causal():
    rng = np.random.default_rng(8)
    close = np.cumsum(rng.normal(0, 1, 200)) + 100
    high = close + np.abs(rng.normal(0, 0.5, 200))
    low = close - np.abs(rng.normal(0, 0.5, 200))
    assessment = li.evaluate_levels(high, low, close, [])
    assert isinstance(assessment.levels, list)


def test_zscore_mean_zero():
    rng = np.random.default_rng(9)
    values = rng.normal(0, 1, 200)
    z = si.zscore(values, 60)
    valid = z[np.isfinite(z)]
    assert abs(np.mean(valid)) < 1.0
