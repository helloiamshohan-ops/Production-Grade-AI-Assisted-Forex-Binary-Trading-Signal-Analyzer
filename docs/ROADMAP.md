# Development Roadmap

Phases are executed sequentially. A phase exits only when implementation,
tests, validation, and documentation pass.

## Phase 0 — Discovery & Planning ✅
Repo inspection, architecture, SRS, roadmap, dependency selection, risk
register, module map. Committed planning baseline.

## Phase 1 — Project Foundation
Package skeleton, dependency management, config (TOML + pydantic), structured
logging, SQLite foundation + migrations, exception taxonomy, CI pipeline,
foundational tests.

**Exit:** clean install, `ruff`/`mypy` clean, foundation tests green.

## Phase 2 — MT5 Integration
Terminal discovery, read-only connector, connection lifecycle, symbol mapping,
tick/candle collection, data validation, reconnection, dev/synthetic feed.

**Exit:** connector tests with fixtures; honest "not validated live" status.

## Phase 3 — Data & Time Synchronisation
Candle builder, M1 detection, timestamp normalisation, clock monitor,
latency monitor, concurrent five-pair engine, scheduler pre-calculation.

**Exit:** timestamp/candle/concurrency tests pass deterministically.

## Phase 4 — Strategies
Indicators + five engines, each with spec, unit tests, historical evaluation,
out-of-sample validation, activation status.

**Exit:** every strategy has reproducible results + documented status.

## Phase 5 — Signal Generation
Candidates, data-quality gates, validation, consensus, conflict resolution,
dedup, publication, history.

**Exit:** end-to-end pipeline validated on reproducible data.

## Phase 6 — Quantitative Research
Backtester, walk-forward, performance, calibration, regime analysis,
bootstrap, reporting.

**Exit:** no unverified performance claims; acceptance criteria enforced.

## Phase 7 — GUI
Dashboard, pair cards, signal feed, history, strategy monitor, performance,
MT5 diagnostics, settings, theme, responsive layouts.

**Exit:** GUI functional on Windows; tests on Windows runner.

## Phase 8 — Integration & Stabilisation
Full lifecycle, recovery, resource management, DB recovery, end-to-end tests,
performance work.

**Exit:** critical integration tests pass.

## Phase 9 — Windows Packaging
PyInstaller spec, Windows build workflow, EXE validation, install docs.

**Exit:** working 64-bit executable, unsigned disclosure.

## Phase 10 — GitHub Release
Versioning, changelog, release automation, release notes, artifacts,
provenance.

**Exit:** verified GitHub release with Windows artifacts.

## Milestone tracking
Tracked as GitHub issues/project board. Each issue links to the phase exit
criteria and carries an evidence label.
