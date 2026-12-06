# Backtesting and Quantitative Validation

## Purpose

Backtesting verifies that the live decision logic is well-defined and that any
performance claim is evidence-based. It does **not** prove future performance.

## Dataset requirements

- M1 OHLC candles with timezone-aware timestamps.
- Sufficient history: at least 240 candles per pair for warm-up; thousands
  preferred.
- Clean data: no NaN, no negative prices, no duplicate or out-of-order candles.
- A stated source and symbol. Broker server time must be converted to UTC.

## Point-in-time discipline

For each candidate entry candle `i`:

1. **Signal generation** uses only completed candles with open time
   `< candles[i].time`.
2. **Entry price** is the open of candle `i` — the first observable price of
   the entry minute.
3. **Expiry evaluation** uses the close of candle `i` (one minute later).
4. **Outcome**: CALL wins if close > open; PUT wins if close < open; otherwise
   tie.

The entry and exit are separate steps and can never be confused. No future
candle is read.

## Methodology

- **In-sample research** — parameter and hypothesis exploration.
- **Out-of-sample testing** — a held-out tail the strategy never saw.
- **Walk-forward** — sequential, non-overlapping train/test windows
  (`research/walk_forward.py`).
- **Rolling windows** — metrics recomputed per window.
- **Regime analysis** — performance split by regime label.
- **Parameter sensitivity** — re-run with perturbed parameters.
- **Bootstrap uncertainty** — confidence intervals for conditional win rates.
- **Calibration** — score bins vs empirical win rates (ECE, Brier).

## Metrics

Counts (total/CALL/PUT/wins/losses/ties), win rate, Wilson 95% interval,
per-strategy/pair/regime breakdowns, maximum losing streak, sample size,
expected value per unit.

## Binary payout economics

For a fixed payout ratio `p` (profit per unit staked on a win):

```
break-even win rate = 1 / (1 + p)
```

With `p = 0.80`, break-even is **55.56%**. A win rate above break-even is
necessary but not sufficient for profitability; costs and platform differences
still apply. The research report always states the assumed payout.

## Known limitations

- A 1-minute candle outcome is a directional proxy, not a binary contract
  settlement.
- MT5 is the reference feed; the execution platform may differ in price and
  timing.
- Short-horizon statistical edges decay and may be transaction-cost sensitive.
- Past performance does not predict future results.

## Acceptance criteria (pre-registered)

A strategy is promoted out of `research-only` only if it meets **all** of:

- Minimum out-of-sample sample size.
- Out-of-sample win rate above the stated break-even rate.
- Robustness across at least three non-overlapping periods.
- Stability across regime labels (no single-regime dependence).
- Parameter sensitivity within a stated tolerance.
- Bootstrap confidence interval lower bound above break-even.
- No data-integrity violations; reproducible results.

Failures are documented and the strategy is retained as research-only or
disabled. See `docs/RISK_REGISTER.md`.
