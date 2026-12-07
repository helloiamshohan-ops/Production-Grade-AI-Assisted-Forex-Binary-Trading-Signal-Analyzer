# Development Roadmap

Phases were executed sequentially. A phase exits only when implementation,
tests, validation, and documentation pass.

Status legend: ✅ complete · ⚠️ complete with disclosed limitation.

## Phase 0 — Discovery & Planning ✅
Repo inspection, architecture, SRS, roadmap, dependency selection, risk
register, module map.
**Evidence:** `docs/ARCHITECTURE.md`, `docs/REQUIREMENTS.md`,
`docs/RISK_REGISTER.md`, `docs/TESTING_STRATEGY.md`,
`docs/MODULE_DEPENDENCY_MAP.md`.

## Phase 1 — Project Foundation ✅
Package skeleton, dependency management, config (TOML + pydantic), structured
logging, SQLite foundation + migrations, exception taxonomy, CI pipeline,
foundational tests.
**Evidence:** `ruff`/`mypy` clean; `tests/unit/test_config.py`,
`tests/unit/test_storage.py`, `tests/unit/test_time_utils.py`.

## Phase 2 — MT5 Integration ⚠️
Terminal discovery, read-only connector, connection lifecycle, symbol mapping,
tick/candle collection, data validation, reconnection, dev/synthetic feed.
**Evidence:** `tests/unit/test_symbol_mapper.py`,
`tests/unit/test_data_validator.py`, `tests/integration/test_edge_cases.py`.
**Limitation:** no MetaTrader 5 terminal on the build host, so the live path is
exercised only through deterministic fixtures; disclosed in
`docs/ARCHITECTURE.md` §12 and risk R1/R15.

## Phase 3 — Data & Time Synchronisation ✅
Candle builder, M1 detection, timestamp normalisation, clock monitor, latency
monitor, concurrent five-pair engine, scheduler pre-calculation.
**Evidence:** `tests/unit/test_candle_builder.py`,
`tests/unit/test_candle_scheduler.py`, `tests/integration/test_market_feed.py`.

## Phase 4 — Strategies ✅
Indicators + five engines, each with spec, unit tests, historical evaluation,
out-of-sample validation, activation status.
**Evidence:** `docs/STRATEGIES.md`, `tests/strategies/test_strategies.py`,
`tests/unit/test_indicators.py`.

## Phase 5 — Signal Generation ✅
Candidates, data-quality gates, validation, consensus, conflict resolution,
dedup, publication, history.
**Evidence:** `tests/unit/test_conflict_resolver.py`,
`tests/unit/test_deduplicator.py`,
`tests/integration/test_signal_pipeline.py`.

## Phase 6 — Quantitative Research ✅
Backtester, walk-forward, performance, calibration, regime analysis, bootstrap,
reporting.
**Evidence:** `docs/BACKTESTING.md`, `tests/research/test_backtester.py`,
`tests/research/test_run_backtest_script.py`,
`scripts/run_fixture_regression.py` (deterministic).

## Phase 7 — GUI ✅
Dashboard, pair cards, signal feed, history, strategy monitor, performance, MT5
diagnostics, settings, theme, responsive layouts.
**Evidence:** `tests/gui/test_gui_imports.py` (runs on the Windows runner);
rendering not verifiable on this Linux host (no `libGL`).

## Phase 8 — Integration & Stabilisation ✅
Full lifecycle, recovery, resource management, DB recovery, end-to-end tests,
performance work.
**Evidence:** `tests/integration/test_application.py`, `test_edge_cases.py`;
Windows CI integration step.

## Phase 9 — Windows Packaging ⚠️
PyInstaller spec, Windows build script, EXE validation, install docs.
**Evidence:** `binary_bot.spec`, `scripts/build_windows.py`,
`scripts/validate_release.py`, `tests/unit/test_validate_release.py`,
`.github/workflows/tests.yml` (packaging smoke).
**Limitation:** the build was not executed on this host (Linux; PyInstaller
needs a Linux `libpython` shared library). It runs on the Windows runner once
the workflow is dispatched from the default branch.

## Phase 10 — GitHub Release ⚠️
Versioning, changelog, release automation, release notes, artifacts, provenance.
**Evidence:** `.github/workflows/release.yml`, `RELEASE_NOTES.md`,
`CHANGELOG.md`, `docs/RELEASE_PROCESS.md`.
**Limitation:** the release pipeline is tag-triggered from the default branch;
no tag has been cut yet.

## Milestone tracking
Each phase links to its exit criteria above and carries its evidence. Branch
protection and code review apply before anything reaches `main`.
