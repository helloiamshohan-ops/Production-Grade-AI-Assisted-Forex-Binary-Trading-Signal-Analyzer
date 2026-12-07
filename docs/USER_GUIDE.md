# User Guide

## What Binary Bot does

Binary Bot connects to your local MetaTrader 5 terminal, reads live Forex data
for five currency pairs, runs five independent quantitative strategies on
one-minute candles, and shows validated CALL/PUT research signals.

It **does not** place trades, click anything, or control your broker account.

## Dashboard

### Header

- **Connection badge** — MT5 status (`ready`, `not_running`, `broker_disconnected`, …).
- **Health badge** — aggregate system health.
- **Clock** — Windows local time.

### Pair cards

Each card shows: pair, reference price, direction, regime, current candle time,
active strategies, data quality, last signal, and data health. A red badge
means the pair has no usable data; a warning means data is thin or stale.

### Live signal feed

Each row: publication time, pair, direction, entry price, intended expiry,
triggered strategy (+ supporting count), strength score, and publication
latency.

### Tabs

- **History** — search/filter by pair, direction, strategy, and date; export CSV.
- **Strategies** — per-strategy state, last direction, strength, status, reason.
- **Performance** — real calculated statistics from recorded signals/outcomes.
- **MT5** — terminal/broker details, symbol mapping, diagnostics, export.
- **Settings** — terminal path, symbol mapping, strategy toggles, thresholds,
  logging, retention.

## Reading a signal

A signal is a research candidate for the **next one-minute interval**:

- **CALL** — the analysis favours an upward move over the next minute.
- **PUT** — the analysis favours a downward move.

Fields: signal id, pair, direction, signal time, candle time, entry observation
price, intended expiry, triggered strategy, supporting strategies, regime, data
quality, strength score, explanation, publication latency, validity.

**Strength score** is a research score in `[0, 1]`, **not** a probability of
winning. Only a calibrated out-of-sample score may be shown as a probability,
and the app says so explicitly if that is the case.

## Why signals are sometimes missing

Every suppression is recorded with a reason in **MT5 → diagnostics**. Common
reasons:

- `no candidate prepared` — no strategy aligned.
- `material conflict` — opposing directions with comparable weight.
- `data quality … below …` — ticks/candles insufficient or stale.
- `regime … unsuitable` — abnormal volatility or spread.
- `no tick observed within … of boundary` — the M1 candle could not be confirmed.
- `duplicate candle …` — one signal per pair per candle.

## Acting on signals

You execute manually on your chosen platform. Be aware:

- MT5 is the **reference feed**; your platform's price and timing may differ.
- A one-minute candle is not necessarily a one-minute binary contract on your
  platform.
- Record your own outcomes separately; the app never mixes unverified external
  outcomes into its MT5 research statistics.

## Risk

Trading forex and binary options carries a high risk of loss. Research signals
do not change that. Never trade money you cannot afford to lose.
