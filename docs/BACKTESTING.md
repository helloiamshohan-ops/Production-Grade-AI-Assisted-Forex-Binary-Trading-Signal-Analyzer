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

1. **Signal generation** uses only completed candles available when the live
   engine decides. The live precompute runs *before* the boundary (default lead
   3 s), so the candle that closes exactly at the boundary is still forming and
   is excluded by default (`include_pre_boundary_candle=False`). The candle that
   closed one minute earlier is the last one used.
2. **Entry price** is the open of candle `i` — the first observable price of
   the entry minute (or the first tick at/after that minute when a tick series
   is supplied).
3. **Expiry evaluation** uses the **first observable price at or after**
   `candles[i].time + expiry_seconds`:
   * with ticks: the first valid tick at/after the expiry timestamp
     (`research.expiry.evaluate_tick_expiry`);
   * with OHLC only: the open of candle `i + 1` (`mode="next_open"`), which is
     the first observable price of the next minute.
   The legacy `mode="same_close"` (close of candle `i`) is retained only to
   reproduce older reports and is an approximation: the close is the last tick
   *before* the expiry timestamp.
4. **Outcome**: CALL wins if exit > entry; PUT wins if exit < entry; otherwise
   tie (stake returned).

The entry and exit are separate steps and can never be confused. No future
candle is read for the decision; the following candle is read only for the
expiry price, which lies after the entry instant.

`Backtester.run_symbol` accepts `ticks=`, `exit_price_mode=`,
`include_pre_boundary_candle=` and `expiry_seconds=` so each choice is explicit.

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

- With OHLC only, `next_open` is an approximation of the tick rule. The two can
  disagree when price crosses the entry level in the final seconds of the entry
  minute. Where ticks are available, prefer `evaluate_tick_expiry`.
- Ties are void (stake returned). `win_rate` and `sample_size` exclude ties;
  `expected_value_per_unit` assumes void ties. A tie does not break the
  maximum-losing-streak count.
- The live precompute reads live context state asynchronously, so the exact
  history at a boundary can vary with scheduling. This is not look-ahead but it
  is not perfectly reproducible.
- A 1-minute candle outcome is a directional proxy, not a binary contract
  settlement on an external platform.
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
