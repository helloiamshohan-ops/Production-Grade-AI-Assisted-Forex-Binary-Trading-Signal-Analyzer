"""Research comparison for M1-FX regime calibration. NOT production code.

Compares the production regime classifier (BB-width threshold gate) against two
alternatives on deterministic, regime-tagged synthetic M1 datasets:

* Baseline  - production ``classify_regime`` (BB contraction gate ``<= 0.004``).
* Alt 1     - pair-specific rolling BB-width percentiles (contraction < p20,
              expansion > p80), ATR gates unchanged.
* Alt 2     - ATR-primary classification with BB width as supporting evidence
              (contraction requires ATR ratio <= 0.6 AND BB <= rolling p50);
              no BB-only contraction override.

Datasets: seeded Markov-volatility random walks with session-modulated sigma
and hidden volatility states (low/normal/high). The hidden state is used ONLY
for evaluation, never for classification. All estimators are causal.

Objective: calibration fidelity and stability - NOT signal count, NOT win rate.
The production classifier is not modified by this script.

Usage: python scripts/regime_calibration_research.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from binary_bot.indicators import momentum as mi  # noqa: E402
from binary_bot.indicators import volatility as vi  # noqa: E402

DAYS = 40
BARS_PER_DAY = 1440
N = DAYS * BARS_PER_DAY
EVAL_START = N // 2  # out-of-sample: second half

PAIRS = {
    "EURUSD": dict(seed=101, vol_mult=1.00),
    "GBPUSD": dict(seed=202, vol_mult=1.15),
    "USDJPY": dict(seed=303, vol_mult=0.95),
    "USDCHF": dict(seed=404, vol_mult=0.90),
    "AUDUSD": dict(seed=505, vol_mult=0.85),
}

# Hidden volatility regimes (per-bar sigma), with session modulation.
SIGMA = {0: 2.4e-4, 1: 4.5e-4, 2: 9.2e-4}  # low / normal / high
P_STAY = 0.995
STATE_P = np.array([[0.995, 0.004, 0.001],
                    [0.003, 0.994, 0.003],
                    [0.001, 0.006, 0.993]])

SESSIONS = [  # (name, start_hour, end_hour)
    ("Asia 00-07", 0, 7),
    ("London 07-13", 7, 13),
    ("Overlap 13-16", 13, 16),
    ("New York 16-21", 16, 21),
    ("Off-hours 21-24", 21, 24),
]


def session_of(hour: int) -> str:
    for name, start, end in SESSIONS:
        if start <= hour < end:
            return name
    return "Off-hours 21-24"


SESSION_UTC_FACTOR = {"Asia 00-07": 0.75, "London 07-13": 1.15,
                      "Overlap 13-16": 1.35, "New York 16-21": 1.10,
                      "Off-hours 21-24": 0.70}


def generate(seed: int, vol_mult: float):
    rng = np.random.default_rng(seed)
    states = np.empty(N, dtype=np.int64)
    state = 1
    for i in range(N):
        state = rng.choice(3, p=STATE_P[state])
        states[i] = state
    hour = (np.arange(N) // 60) % 24
    session_factor = np.array([SESSION_UTC_FACTOR[session_of(int(h))] for h in hour])
    sigma = np.array([SIGMA[s] for s in states]) * vol_mult * session_factor
    returns = rng.normal(0.0, sigma)
    price = 1.1000 + np.cumsum(returns)
    open_ = np.concatenate(([1.1000], price[:-1]))
    high = np.maximum(open_, price) + np.abs(rng.normal(0, sigma * 0.6))
    low = np.minimum(open_, price) - np.abs(rng.normal(0, sigma * 0.6))
    hours = (np.arange(N) // 60) % 24
    days = np.arange(N) // BARS_PER_DAY
    return open_, high, low, price, states, hours, days


def features(high, low, close):
    atr = vi.atr(high, low, close, 14)
    atr_avg = pd.Series(atr).rolling(100, min_periods=30).mean().to_numpy()
    atr_ratio = np.divide(atr, atr_avg, out=np.full_like(atr, np.nan), where=atr_avg > 0)
    bb_width = vi.bollinger_width(close, 20, 2.0)
    adx = mi.adx(high, low, close, 14)
    return atr, atr_ratio, bb_width, adx


def label_bars(atr_ratio, bb_width, adx, bb_lo, bb_hi, bb_med, method: str):
    """Vectorized version of the decision ladder (mirrors classify_regime)."""
    n = len(atr_ratio)
    out = np.full(n, "ranging", dtype=object)
    reasons = np.full(n, "", dtype=object)
    valid = np.isfinite(atr_ratio)
    # abnormal / expansion / contraction from ATR (all methods share this)
    out = np.where(atr_ratio >= 1.5, "abnormal", out)
    out = np.where((atr_ratio >= 1.2) & (atr_ratio < 1.5), "volatility_expansion", out)
    atr_contract = atr_ratio <= 0.6
    if method == "baseline":
        bb_contract = bb_width <= 0.004
        bb_expand = bb_width >= 0.02
        contract = atr_contract | bb_contract
        out = np.where(contract & (out == "ranging"), "volatility_contraction", out)
        out = np.where(bb_expand & (out != "abnormal") & ~contract, "volatility_expansion", out)
    elif method == "alt1":
        bb_contract = bb_width < bb_lo
        bb_expand = bb_width > bb_hi
        contract = atr_contract | bb_contract
        out = np.where(contract & (out == "ranging"), "volatility_contraction", out)
        out = np.where(bb_expand & (out != "abnormal") & ~contract, "volatility_expansion", out)
    elif method == "alt2":
        # ATR-primary: contraction requires ATR ratio <= 0.6 AND BB <= rolling p50
        contract = atr_contract & (bb_width <= bb_med)
        out = np.where(contract & (out == "ranging"), "volatility_contraction", out)
        # BB never forces expansion on its own; ATR >= 1.2 already handled.
    else:
        raise ValueError(method)
    # ADX >= 25 promotes ranging / volatility_expansion -> trending (production rule)
    adx_ok = np.isfinite(adx) & (adx >= 25.0)
    out = np.where(adx_ok & ((out == "ranging") | (out == "volatility_expansion")),
                   "trending", out)
    out = np.where(~valid, "unsuitable", out)
    return out


def rolling_quantiles(series: np.ndarray, window=1000):
    s = pd.Series(series)
    lo = s.rolling(window, min_periods=200).quantile(0.20).to_numpy()
    hi = s.rolling(window, min_periods=200).quantile(0.80).to_numpy()
    med = s.rolling(window, min_periods=200).median().to_numpy()
    return lo, hi, med


def transitions_per_day(labels, days):
    flips = (labels[1:] != labels[:-1]).astype(np.int64)
    by_day = pd.Series(flips).groupby(days[1:]).sum()
    return by_day


def tenure(labels):
    if len(labels) == 0:
        return 0.0
    change = np.flatnonzero(labels[1:] != labels[:-1])
    runs = np.split(np.arange(len(labels)), change + 1)
    return float(np.mean([len(r) for r in runs]))


ELIGIBLE = {
    "momentum": {"trending", "volatility_expansion"},
    "structure": {"trending", "volatility_expansion", "ranging"},
    "volatility": {"trending", "volatility_expansion"},
    "liquidity": {"trending", "volatility_expansion", "ranging"},
    "statistical": {"trending", "volatility_expansion", "ranging"},
}


def report(name, open_, high, low, close, states, hours, days):
    atr, atr_ratio, bb_width, adx = features(high, low, close)
    bb_lo, bb_hi, bb_med = rolling_quantiles(bb_width)
    labels = {
        "baseline": label_bars(atr_ratio, bb_width, adx, None, None, None, "baseline"),
        "alt1": label_bars(atr_ratio, bb_width, adx, bb_lo, bb_hi, bb_med, "alt1"),
        "alt2": label_bars(atr_ratio, bb_width, adx, bb_lo, bb_hi, bb_med, "alt2"),
    }
    sl = slice(EVAL_START, N)
    st = states[sl]
    sess = np.array([session_of(int(h)) for h in hours[sl]])
    dy = days[sl]
    print(f"\n=== {name} (OOS bars: {sl.stop - sl.start:,}) ===")
    for method, lab in labels.items():
        lab_o = lab[sl]
        dist = pd.Series(lab_o).value_counts(normalize=True).sort_index()
        dist_str = ", ".join(f"{k}:{v*100:.1f}%" for k, v in dist.items())
        flips = transitions_per_day(lab_o, dy)
        ten = tenure(lab_o)
        fc = float(np.mean((lab_o == "volatility_contraction")[st == 2])) if (st == 2).any() else float("nan")
        fe = float(np.mean((lab_o == "volatility_expansion")[st == 0])) if (st == 0).any() else float("nan")
        elig = {s: float(np.mean(np.isin(lab_o, list(v)))) for s, v in ELIGIBLE.items()}
        any_elig = float(np.mean(np.array([np.isin(lab_o, list(v)) for v in ELIGIBLE.values()]).any(axis=0)))
        print(f"[{method}] dist: {dist_str}")
        print(f"    flips/day mean={flips.mean():.2f} median={flips.median():.1f} | mean regime tenure={ten:.1f} bars")
        print(f"    false contraction (label=contraction | hidden high-vol) = {fc:.3f}")
        print(f"    false expansion   (label=expansion   | hidden low-vol)  = {fe:.3f}")
        elig_str = ", ".join(f"{s}:{v*100:.1f}%" for s, v in elig.items())
        print(f"    strategy eligibility: {elig_str} | >=1 strategy eligible: {any_elig*100:.1f}%")
        for s_name, _, _ in SESSIONS:
            m = sess == s_name
            if m.sum():
                d = pd.Series(lab_o[m]).value_counts(normalize=True)
                print(f"      {s_name:18s} contraction={d.get('volatility_contraction', 0)*100:5.1f}% range/trend/exp={d.get('ranging', 0)*100:5.1f}%/{d.get('trending', 0)*100:5.1f}%/{d.get('volatility_expansion', 0)*100:5.1f}%")
    return


def main():
    for pair, cfg in PAIRS.items():
        open_, high, low, close, states, hours, days = generate(cfg["seed"], cfg["vol_mult"])
        report(pair, open_, high, low, close, states, hours, days)


if __name__ == "__main__":
    main()
