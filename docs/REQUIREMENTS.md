# Software Requirements Specification — Binary Bot

Version 0.1 · Status: Baseline

## 1. Functional requirements

### FR-1 Market data (MT5)
- FR-1.1 Discover an installed MT5 terminal (registry / default paths / configured path).
- FR-1.2 Detect a running terminal and connect to it; optionally launch it when configured and approved.
- FR-1.3 Verify terminal init, broker connection, symbol availability, tick freshness, history availability, session state.
- FR-1.4 Distinguish and report: not installed, not running, disconnected, broker disconnected, symbol unavailable, stale ticks, insufficient history, market closed.
- FR-1.5 Map broker-specific symbol names to canonical pairs (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD).
- FR-1.6 Collect ticks (bid, ask, time, volume, spread) and M1 OHLC; validate and reject NaN/inf/negative/out-of-order/stale data.
- FR-1.7 Use UTC internally, display Windows local time.
- FR-1.8 Automatic reconnection with exponential backoff, retry caps, resync, and duplicate suppression.
- FR-1.9 Never generate a signal when required data is unavailable or invalid.

### FR-2 Five-pair concurrent monitoring
- FR-2.1 Monitor the five pairs simultaneously with independent per-symbol contexts.
- FR-2.2 A slow symbol must not block the others.
- FR-2.3 Each context holds price, tick history, candle history, current candle, regime, indicator state, strategy results, signal history, data quality, last analysis time.
- FR-2.4 Bounded queues and clean shutdown.

### FR-3 One-minute candle synchronisation
- FR-3.1 Detect new M1 candles from MT5 market timestamps and observed ticks, not the Windows clock alone.
- FR-3.2 Pre-calculate indicators/strategies/candidates before the boundary using only data available before it.
- FR-3.3 On boundary: confirm the candle started, capture the opening tick, validate the timestamp, recheck quality, publish if valid.
- FR-3.4 Never fabricate an opening price.
- FR-3.5 Record true publication time and latency; never backdate.
- FR-3.6 Record expected boundary, observed candle time, prep time, publication time, latency, price observation time, local and UTC timestamps.
- FR-3.7 Suppress when synchronisation is uncertain.
- FR-3.8 Store signal candle id, entry observation time, entry price, intended expiry, actual evaluation time.

### FR-4 Strategies
- FR-4.1 Five independent engines: structure/price-action, trend/momentum/acceleration, volatility/regime, liquidity/key-levels, statistical patterns.
- FR-4.2 Each has a documented hypothesis, math definition, regime assumptions, entry/confirmation/invalidation conditions, data requirements, risk conditions, and backtest.
- FR-4.3 Use only information available at decision time.

### FR-5 Signals
- FR-5.1 Independent evaluation; candidates pass global validation.
- FR-5.2 Data-quality, regime-suitability, and reliability gates.
- FR-5.3 Documented conflict-resolution algorithm weighing reliability, sample size, regime, independence.
- FR-5.4 Suppress on material conflict.
- FR-5.5 One published signal per pair per M1 candle; idempotent publication; controlled cooldown that does not suppress later candles.
- FR-5.6 Structured record with all fields in §10 of the prompt.
- FR-5.7 Confidence is a labelled research strength score unless calibrated out-of-sample; never called a win probability without calibration.

### FR-6 Research
- FR-6.1 Historical M1 backtesting reproducing live logic, strictly point-in-time.
- FR-6.2 In-sample, out-of-sample, walk-forward, rolling windows, regime analysis, parameter sensitivity, bootstrap uncertainty.
- FR-6.3 Performance metrics: counts, win rate, frequency, per-strategy, per-pair, per-regime, max losing streak, calibration, sample size, uncertainty.
- FR-6.4 Break-even win rate = 1/(1+payout ratio), stated payout assumptions.
- FR-6.5 MT5 is the reference feed; external platform prices are not assumed.
- FR-6.6 Pre-registered acceptance criteria before evaluation.

### FR-7 GUI
- FR-7.1 Premium dark PySide6 terminal UI.
- FR-7.2 Header, five pair cards, live signal feed, history with search/filter/sort/export, strategy monitor, performance dashboard, MT5 panel, settings.
- FR-7.3 Responsive at 1920×1080, 1600×900, 1366×768, 125%/150% scaling.
- FR-7.4 No frozen GUI; no overlap/clipping.

### FR-8 Persistence
- FR-8.1 SQLite with config, signals, strategy evaluations, market snapshots, performance, connection events, logs, research experiments.
- FR-8.2 Migrations, transactions, indexes, retention, safe shutdown, crash recovery, backup/restore.
- FR-8.3 No credentials stored.

### FR-9 Quality
- FR-9.1 Unit, integration, GUI, edge-case tests; coverage measured.
- FR-9.2 Edge cases enumerated in the prompt (MT5 absent/not running/disconnected, missing symbol, stale ticks, insufficient history, late tick, opposite signals, simultaneous triggers, duplicate candle, clock change, crash, DB failure, worker crash, candle during analysis).
- FR-9.3 Quality gates in CI.

## 2. Non-functional requirements

- NFR-1 Windows 10/11 64-bit.
- NFR-2 Python 3.11, pinned dependencies.
- NFR-3 Startup < 10 s, GUI responsive < 100 ms during monitoring.
- NFR-4 Memory bounded; queues bounded; no unbounded growth.
- NFR-5 Structured, rotated, configurable logs; no secrets.
- NFR-6 No paid dependencies or external services.

## 3. Safety requirements (non-negotiable)

- SR-1 Never place an order or execute a trade, directly or indirectly.
- SR-2 No fabricated data, signals, or statistics.
- SR-3 No guaranteed-profit claims.
- SR-4 No look-ahead bias or repainting.
- SR-5 No hardcoded performance numbers in production paths.
- SR-6 Mock data only in tests and explicitly labelled dev mode.

## 4. Assumptions

- A.1 The user has a working MT5 terminal and a broker login already configured in MT5.
- A.2 The broker offers the five pairs under some symbol naming convention.
- A.3 The user executes signals manually on their chosen platform.
- A.4 External platform payout and timing conventions are user-supplied for research only.

## 5. Out of scope

- Trade execution, money management, broker APIs, cloud sync, mobile apps,
  multi-asset classes beyond the five Forex pairs, ML model serving.
