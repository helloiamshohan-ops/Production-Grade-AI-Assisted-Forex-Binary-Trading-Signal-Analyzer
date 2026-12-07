# Binary Bot — Technical Architecture

> Status: **Phase 0 baseline — approved for implementation.**
> This document is the authoritative description of the system design. Where
> implementation diverges, this document must be updated in the same change.

## 1. Scope and non-goals

Binary Bot is a **signal-only** Windows desktop application. It connects to an
existing MetaTrader 5 (MT5) terminal, reads live and historical Forex market
data, evaluates five independent quantitative strategies on five currency
pairs, and publishes validated CALL/PUT candidates for a 1-minute horizon.

**Non-goals (hard constraints):**

- No order placement, no trade execution, no broker account control.
- No clicking or automation of any external trading platform.
- No paid data feeds, no cloud services, no telemetry.
- No machine-learning black boxes without documented training/validation.

These constraints are enforced structurally: no module in `src/binary_bot`
may import an order-placement API. The MT5 connector exposes read-only
operations only.

## 2. Design principles

1. **Correctness over appearance.** No fabricated prices, signals, or metrics.
2. **No future information.** Every calculation receives only data with
   timestamps `<=` the decision timestamp.
3. **Fail closed.** Missing, stale, or invalid data suppresses signals rather
   than producing a low-quality one.
4. **Separation of concerns.** GUI never performs blocking market-data work.
5. **Explicit over implicit.** Every published signal carries its evidence,
   regime, data-quality status, and measured publication latency.
6. **Reproducibility.** Backtests and research are deterministic given a
   dataset and a configuration.

## 3. Runtime topology

```
┌───────────────────────────── Windows Desktop ─────────────────────────────┐
│                                                                            │
│  ┌──────────────────────────── GUI (PySide6, main thread) ───────────────┐ │
│  │  Dashboard · Signal feed · History · Strategy monitor · Performance   │ │
│  │  MT5 diagnostics · Settings                                           │ │
│  └───────────────▲───────────────────────────────────────┬──────────────┘ │
│                  │ thread-safe snapshots / commands        │                │
│  ┌───────────────┴───────────────────────────────────────▼──────────────┐ │
│  │                    Core Application (orchestrator)                   │ │
│  │  lifecycle · event bus · config · logging · health · metrics         │ │
│  └───┬───────────────┬───────────────┬───────────────┬─────────────────┘ │
│      │               │               │               │                    │
│  ┌───▼────┐   ┌──────▼─────┐   ┌─────▼──────┐  ┌─────▼──────┐            │
│  │Market  │   │Candle      │   │Strategy    │  │Signal      │            │
│  │Data    │   │Sync        │   │Manager     │  │Pipeline    │            │
│  │Workers │   │Scheduler   │   │(5 engines) │  │            │            │
│  └───┬────┘   └──────┬─────┘   └─────┬──────┘  └─────┬──────┘            │
│      │               │               │               │                    │
│  ┌───▼───────────────▼───────────────▼───────────────▼────────────────┐  │
│  │              Storage (SQLite) · Research · Monitoring               │  │
│  └─────────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────────┘
              │ read-only
              ▼
      ┌───────────────────┐
      │  MetaTrader 5     │
      │  terminal (local) │
      └───────────────────┘
```

## 4. Threading model

| Thread | Owner | Responsibility |
|---|---|---|
| Main / Qt GUI | Qt | Rendering, user input, snapshot polling |
| MT5 reader | data layer | Blocking MT5 calls; pushes ticks/candles to queues |
| Per-symbol analysis | strategy manager | One worker per symbol (5 total) |
| Candle scheduler | synchronization | Boundary detection and pre-calculation trigger |
| Signal publisher | signals | Dedup, persistence, publication event |
| Reconnect monitor | data.reconnect | Supervises the source, exponential-backoff reconnect, recovery callback |
| Outcome resolver | signals.outcomes | Settles expired signals from the first observable tick at/after expiry |
| Research/backtest | on demand | Long-running, cancellable |

Cross-thread communication uses `queue.Queue` with bounded sizes and immutable
snapshot objects. The GUI never calls MT5 or strategy code directly; it reads
versioned snapshots and posts commands through an event bus.

## 5. Module dependency map

```
main → core.application → core.lifecycle
                          → config.settings
                          → data.market_feed → data.mt5_connector
                                            → data.symbol_mapper
                                            → data.data_validator
                                            → data.candle_builder
                          → synchronization.candle_scheduler → synchronization.clock
                                                             → synchronization.latency_monitor
                          → strategies.strategy_manager → strategies.* (5 engines)
                                                       → indicators.*
                          → signals.generator → signals.validator
                                            → signals.conflict_resolver
                                            → signals.deduplicator
                                            → signals.publisher
                          → storage.repositories → storage.database
                          → monitoring.health / diagnostics / metrics
                          → gui.app → gui.dashboard / pages / components
```

Dependency rule: dependencies point **downward only**. `gui` may depend on
`core`/`signals` snapshots, never the reverse. `data` never imports
`strategies`. `strategies` never imports `signals`.

## 6. Data flow (live signal)

1. MT5 tick arrives → validated → appended to per-symbol tick buffer.
2. Tick updates the current M1 candle via `candle_builder`.
3. On scheduler pre-calculation trigger, each symbol worker:
   - freezes a timestamped data snapshot (no future rows),
   - computes indicators,
   - runs all five strategies,
   - emits candidate evaluations.
4. `signals.generator` collects candidates for the candle.
5. `signals.validator` applies data-quality, regime, and reliability gates.
6. `signals.conflict_resolver` resolves direction.
7. `signals.deduplicator` enforces one signal per pair per candle.
8. `signals.publisher` records latency, persists, and emits a publication event.
9. GUI renders from a snapshot; history reads from SQLite.

## 7. Time model

| Clock | Use |
|---|---|
| MT5 server time | Candle truth, signal timestamps, expiry |
| UTC | Internal storage and computation |
| Windows local | Display only |

Candle boundaries are derived from MT5 candle timestamps, not the Windows
clock. The Windows clock is used only for scheduling wake-ups and display.
`clock.py` detects Windows clock changes and re-anchors scheduling.

## 8. Signal lifecycle and states

```
CANDIDATE → VALIDATED → RESOLVED → AUTHORIZED → PUBLISHED
     │            │           │            │
     └─ rejected  └─ suppressed (conflict/quality/dedup)
```

Terminal publication state: `PUBLISHED`. No outcome is ever recorded from an
external platform automatically; outcomes are only produced by the internal
backtester against MT5 reference data and are labelled as such.

## 9. Persistence design

SQLite (WAL mode, foreign keys on, busy timeout). See `docs/ARCHITECTURE.md`
§9 in `storage/database.py` for the schema. Migrations are versioned and
idempotent. All tables use UTC integer/float timestamps plus ISO-8601 text for
portability.

## 10. Error recovery

- MT5: exponential backoff with jitter, capped retries, health monitoring,
  historical resynchronisation, idempotent event ingestion.
  `data/reconnect.py::ReconnectManager` supervises `connection_state()` and
  re-initialises the source on failure; on recovery it re-subscribes symbols,
  re-warms history and starts the engine if it never started.
- Outcomes: `signals/outcomes.py::OutcomeResolver` settles each expired signal
  from the first valid tick at/after its expiry and records the result. A signal
  with no observable settlement price stays unresolved and is retried — it is
  never guessed.
- Database: WAL, busy timeout, transactional writes, integrity check on start.
- GUI: workers are isolated; a worker exception surfaces in the diagnostics
  panel and never blocks the Qt event loop.
- Process: signal handlers trigger graceful shutdown; in-flight publication is
  either committed or rolled back before exit.

## 11. Security

- No credentials stored or requested. MT5 integration is read-only.
- No network listeners, no remote code execution.
- Dependency pinning, vulnerability scanning, and secret scanning in CI.
- User data lives under `%LOCALAPPDATA%\BinaryBot`, never in the install dir.

## 12. Environment limitations (honest disclosure)

The primary development sandbox is Linux without `libGL` and without an MT5
terminal. Therefore:

- Live MT5 connectivity, live tick ingestion, and GUI rendering **cannot be
  validated in this sandbox** and are validated on the Windows CI runner and
  by the user on a real Windows machine.
- All non-GUI logic is unit/integration tested locally with deterministic
  fixtures and a synthetic feed explicitly marked as development-only.
