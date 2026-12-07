# Testing Strategy

## 1. Levels

| Level | Scope | Runner | MT5 needed |
|---|---|---|---|
| Unit | Indicators, candles, timestamps, validation, strategies, signals, conflict, dedup, expiry, metrics | local Linux + CI | No |
| Integration | MT5 adapter (fixtures), data pipeline, strategy manager, signal pipeline, DB, config | local + CI | Optional |
| Research | Backtester, walk-forward, calibration, regime, bootstrap | local + CI | No (fixtures) |
| GUI | Startup, dashboard, resize, settings, feed, history, dialogs, shutdown | Windows CI + user | No (dev feed) |
| Edge cases | The 15 enumerated critical scenarios | local + CI | Simulated |
| Packaging | EXE build, launch, smoke | Windows CI | No |

## 2. Fixtures and test doubles

- `tests/fixtures/` holds deterministic OHLC/CSV datasets with known outcomes.
- `SyntheticDataSource` generates labelled synthetic ticks/candles for
  integration tests. It is **never** used in the live path and is tagged in
  logs/records as `source="synthetic"`.
- MT5 connector is tested against a recording adapter (no real terminal).

## 3. Determinism

- No wall-clock dependence in unit tests; clocks are injected.
- Randomness is seeded; bootstrap uses a fixed seed and reports it.
- Floating-point comparisons use tolerances.

## 4. Look-ahead guards

A dedicated test asserts that every strategy, given a dataset and a decision
timestamp `T`, returns the same result when the dataset is truncated to rows
with `time <= T` versus the full dataset. Any strategy that reads future rows
fails this test.

## 5. Coverage

`pytest-cov` measures coverage. Targets: core/strategies/signals ≥ 85%,
overall ≥ 75%. Coverage is reported in CI; no test is excluded to inflate it.

## 6. Quality gates (CI)

1. `ruff check` clean.
2. `mypy` clean (no new errors).
3. Unit + integration + research tests pass.
4. GUI tests pass on `windows-latest`.
5. `pip-audit` no high/critical.
6. Secret scan clean.
7. PyInstaller build produces an EXE that launches.

## 7. Edge-case matrix

| # | Scenario | Test |
|---|---|---|
| 1 | MT5 not installed | `test_mt5_not_installed_reported` |
| 2 | Installed, not running | `test_mt5_not_running_reported` |
| 3 | Disconnected | `test_mt5_disconnected_suspends` |
| 4 | One symbol missing | `test_missing_symbol_reported_and_others_continue` |
| 5 | No recent ticks | `test_stale_ticks_suppress` |
| 6 | Insufficient history | `test_insufficient_history_suppresses` |
| 7 | Late tick | `test_late_tick_handled_no_lookahead` |
| 8 | Opposite signals | `test_material_conflict_suppresses` |
| 9 | Simultaneous triggers | `test_multi_strategy_consensus` |
| 10 | Duplicate candle event | `test_duplicate_candle_idempotent` |
| 11 | Windows clock change | `test_clock_change_reanchors` |
| 12 | Unexpected restart | `test_recovery_after_restart` |
| 13 | DB access fails | `test_db_failure_degrades_gracefully` |
| 14 | GUI worker crash | `test_worker_crash_does_not_freeze_gui` |
| 15 | New candle during analysis | `test_candle_during_analysis_serialised` |

## 8. Honest reporting

Tests that require a real MT5 terminal are marked `@pytest.mark.integration`
and skipped when the terminal is absent. The completion report marks
live-market and GUI-rendering validation according to actual evidence only.
