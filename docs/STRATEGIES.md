# Strategies

Five independent engines evaluate every pair. Each has a documented hypothesis,
mathematical definition, entry/confirmation/invalidation rules, data
requirements, and a validation status. A strategy returns a **research strength
score** in `[0, 1]` — not a probability.

Common rules:

- Only completed candles at or before the decision cutoff are used.
- A strategy may abstain (`NEUTRAL`) for any reason.
- Correlated strategies are discounted in the consensus (see
  [signal consensus](#consensus-and-conflict-resolution)).
- A strategy is only activated in production if it passes the
  [BACKTESTING.md](BACKTESTING.md) acceptance criteria.

---

## 1. Market Structure and Price Action (`structure`)

**Hypothesis.** Confirmed breaks of structure (BOS) and changes of character
(CHoCH), backed by candle body strength, indicate short-term continuation.

**Method.**
- Causal swing detection: a swing at bar `i` is only *confirmed* at bar
  `i + order` (default `order=3`). The confirmation-indexed masks make the
  signal non-repainting.
- Structure state: last two confirmed swing highs/lows, higher highs/lows,
  lower highs/lows, BOS/CHoCH flags.
- Candle body/wick ratio over the last 10 bars.

**Entry.**
- CALL: uptrend, BOS/CHoCH up, higher lows, last bar bullish, body ratio ≥ 0.5.
- PUT: mirror.

**Invalidation.** Close back through the swing level that justified the entry.

**Data.** ≥ 60 M1 candles. Regimes: trending, volatility expansion, ranging.

---

## 2. Trend, Momentum and Acceleration (`momentum`)

**Hypothesis.** Directional momentum with positive acceleration and trend
persistence continues over a few minutes.

**Method.** ADX, +DI/−DI, RSI, rate of change, fast/slow slope acceleration,
trend persistence.

**Entry.**
- CALL: ADX ≥ 18, +DI > −DI, ROC > 0, acceleration ≥ 0, RSI not extreme.
- PUT: mirror.

**Abstention.** ADX < 18 (range); RSI ≥ 78 or ≤ 22 (exhaustion risk).

**Invalidation.** DI crossover against the position; ADX < 18.

**Data.** ≥ 60 M1 candles. Regimes: trending, volatility expansion.

---

## 3. Volatility and Market Regime (`volatility`)

**Hypothesis.** Directional breaks of the outer Bollinger band during
volatility expansion mark a short-term impulse.

**Method.** ATR (Wilder), ATR/ATR-average ratio, Bollinger width, realized
volatility, ADX, spread relative to ATR. Regime classification is
priority-ordered so `abnormal`/`unsuitable` are never overwritten.

**Entry.**
- CALL: ATR ratio ≥ 1.05, close above the upper band, ROC > 0.
- PUT: mirror.

**Abstention.** ATR ratio < 1.05; regimes `abnormal`, `unsuitable`,
`volatility_contraction`.

**Invalidation.** Close back inside the bands; ATR ratio < 1.0.

**Data.** ≥ 60 M1 candles. Regimes: volatility expansion, trending.

---

## 4. Liquidity and Key Price-Level Behaviour (`liquidity`)

**Hypothesis.** Active rejection at objectively identifiable levels indicates
short-term continuation away from the level.

**Honest scope.** MT5 retail tick volume is **not** centralized exchange volume.
This strategy observes *inferred price behaviour*. It does not claim to see
institutional order flow, and a wick is not proof of institutional activity.

**Method.** Confirmed-swing clustering into support/resistance, touch counts,
equal highs/lows, prior extremes, rejection displacement.

**Entry.**
- CALL: rejection at a support level with positive displacement.
- PUT: rejection at a resistance level with positive displacement.

**Abstention.** Price not at a key level; absorption rather than rejection.

**Invalidation.** Close through the level.

**Data.** ≥ 80 M1 candles. Regimes: trending, ranging, volatility expansion.

---

## 5. Quantitative Statistical Patterns (`statistical`)

**Hypothesis.** Rolling conditional return probabilities and short-term
persistence contain weak, short-lived information at the one-minute scale.

**Method.** Rolling return distribution, autocorrelation, z-score,
momentum persistence, conditional win rate, bootstrap confidence interval.

**Entry.**
- Continuation: last return and persistence ≥ 0.55, conditional probability ≥
  configured threshold.
- Mean reversion: |z| ≥ 2 against the rolling mean with confirming return sign.

**Abstention.** Sample below minimum; weak persistence; no statistical edge.

**Invalidation.** Conditional probability falls below 0.52.

**Data.** ≥ 80 M1 candles; minimum sample enforced. Regimes: trending, ranging,
volatility expansion.

**Anti-overfitting.** No machine learning. Bootstrap CI is reported. The
strategy is one of five and is gated out-of-sample, not by its own in-sample
numbers.

---

## Consensus and conflict resolution

Weights: `strength × confidence × reliability_factor`, where reliability grows
with sample size. Correlated groups `{structure, liquidity}` and
`{momentum, statistical}` are discounted by 0.7 for the second and later
contributors.

1. Sum weights per direction.
2. Resolve only if the winning weight ≥ `consensus_min_weight` and the winner's
   share ≥ `consensus_min_ratio`.
3. If both directions carry weight and the trailer's share >
   `conflict_suppress_ratio`, **suppress** (material conflict).
4. Otherwise the stronger direction wins.
5. Validation additionally requires at least `consensus_min_agreement` agreeing
   strategies, unless a single candidate is strong enough to stand alone.

One published signal per pair per M1 candle is enforced by the deduplicator
(in memory and in SQLite).
