# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Broker DST calendar rules for historical candles** (`utils/dst_history.py`,
  `mt5.broker_dst_rule`): MT5 history loaded across a broker DST transition
  is assigned per-segment offsets. With `"eu"` (last Sunday of March → last
  Sunday of October) or `"us"` configured, each row is classified
  summer/winter from its wall date, the winter offset is derived from the
  trusted current offset, and the duplicated autumn fall-back hour is
  resolved from the raw carried-epoch step-back. Without a rule no correction
  is guessed — a seam warning is logged and candle order is preserved.
  is settled on the first valid observable price at or after the expiry
  timestamp. Tick-based settlement when ticks are available; next-candle-open
  for OHLC-only research; the legacy same-candle-close rule is retained as a
  labelled approximation.
- **Live outcome resolution** (`signals/outcomes.py`): expired signals are
  settled from observed ticks and recorded in `signal_outcomes`, so the
  Performance page can report realised results instead of "no outcomes".
- **Connection supervision** (`data/reconnect.py`): exponential-backoff
  reconnection with a retry cap, health/event transitions and a recovery
  callback that re-subscribes symbols and re-warms history (FR-1.8).
- **Market Watch subscription**: every resolved pair is subscribed at startup
  and on recovery (audit finding MT5-1).

### Fixed
- **Live MT5 timestamp handling (beta blocker)**: the connector misread MT5's
  Unix-shaped epochs. MT5 terminals encode times either as absolute UTC epochs
  or as the broker server's wall clock carried as an epoch (e.g. 3 h ahead on a
  UTC+3 broker); the code applied a server-offset correction on top and, in
  practice, read a `terminal_info().timezone` attribute the Python binding
  does not expose, so the offset silently stayed 0 and every tick surfaced as
  hours "in the future" and was rejected by the validator ("invalid tick:
  future timestamp"), starving prices, candles, strategies and regimes. The
  connector now detects the clock mode empirically from live tick epochs
  (quarter-hour alignment, ≤90 s tolerance) and from newest future candle
  opens, converts everything to aware UTC exactly once, prefers `time_msc`
  for millisecond precision, shifts query bounds into the broker clock domain,
  re-anchors the offset periodically and on repeated rejections (broker DST),
  keeps validation strict (no tolerance changes), and logs a per-tick
  `tick_diag` diagnostic line (raw epoch, interpreted UTC, Windows local, age,
  futures-diff, verdict). The validator itself is unchanged. See
  `docs/WINDOWS_BETA_VALIDATION.md` Part 6.1 for the re-test procedure.
- **Warm-up detection bound**: when the broker clock mode is not yet known,
  MT5 time queries now look ahead by the maximum broker offset (14 h) instead
  of `now`; the forming broker bar is then visible and rates-based detection
  can fire at warm-up. Query bounds are passed as unambiguous epoch seconds;
  range APIs filter results back to the requested window.
- **DST re-anchor clamp**: a periodically re-detected offset differing by
  more than 1 h from the active one is refused loudly (logged and unchanged)
  instead of being applied to subsequent ticks — EU/US DST moves are exactly
  1 h, so anything larger is not a DST transition.
- **Phantom "degraded" health**: one-shot health checks (database/engine/symbol
  mapping) no longer decay to stale and drag the aggregate to degraded; the
  reconnect supervision now refreshes the `mt5` component on every pass so
  liveness no longer looks identical to failure. The health badge tooltip now
  lists the exact unhealthy/stale components.
- **GUI**: History/Strategies tables no longer clip column headers (resize
  policies + minimum section widths); pair cards show "no evaluation yet"
  instead of "0/0 active" when no evaluation has run.
- **Backtest/live history alignment**: the backtester no longer grants itself
  the candle that closes exactly at the entry boundary, which the live engine
  cannot see at decision time.
- **Release pipeline**: the publish job referenced a version output that was
  never produced, and a `sed` step ran under PowerShell. The pipeline now
  verifies the tag against the package version, builds with `--clean`, and
  publishes via `gh` with a SHA-256 and `provenance.json`.
- **History date filter**: the GUI date range is converted to UTC before
  querying, so filtering is correct on any UTC offset.
- `tests.yml` artifact upload now fails when the build produced no artifact;
  tag pushes now trigger CI.

### Audit
- Independent release audit completed; see `docs/FINAL_RELEASE_AUDIT.md`.
  Recommendation: **ready for controlled beta**, not a production release.

### Added — controlled beta
- **Final PR review** (`docs/FINAL_PR_REVIEW.md`): verification matrix for the
  audit fixes, workflow-functionality preservation analysis, Actions
  permissions audit, and the residual-risk register for the controlled beta.
- **Controlled-beta event log** (schema v2: `signal_events`,
  `strategy_evaluation_events`): every eligible candidate, every rejection and
  suppression with reason, per-strategy evaluations, regime, data quality,
  candle timestamps, publication latency, entry/expiry reference prices and
  resolved/unresolved outcomes. Rows are tagged by source (`mt5` vs `synthetic`)
  and the two are never pooled.
- **Performance report** (`scripts/performance_report.py`): single-source
  report with total/resolved/pending, CALL/PUT split, pair/strategy/regime
  slices, win rate (ties excluded) with Wilson 95% CI, break-even at the
  assumed payout, EV per unit. No profitability claim is made.
- **Diagnostics bundle** now includes recent connection events and the beta
  event log grouped by source.
- **Docs:** `docs/WINDOWS_BETA_VALIDATION.md` (live Windows validation
  runbook), `docs/BETA_EXIT_CRITERIA.md` (human-sign-off exit gate);
  `docs/FINAL_RELEASE_AUDIT.md` gained a post-audit addendum.
- **Stability tests:** `tests/integration/test_beta_stability.py` — five-pair
  monitoring run, snapshot poll budget, missing/delayed ticks, duplicate
  boundary events, backup/restore round-trip, corruption refusal, reconnect
  recovery, graceful shutdown.

- Candidates that fail validation gates are now recorded in the beta log as
  `REJECTED` (via a new `SignalSuppressed.kind` discriminator);
  `SUPPRESSED` remains reserved for passed-but-not-published outcomes
  (conflict, duplicate, missing price, missed boundary).

### Fixed — controlled beta
- **Release version gate accepts prereleases:** the release workflow compared
  the tag (minus `v`) against `binary_bot.__version__` with exact string
  equality, so no beta tag (e.g. `v0.1.0-beta.1`) could ever build. The gate is
  now a tested script — `scripts/verify_release_version.py` — which accepts a
  requested version when its PEP-440-style base equals the package base
  (`0.1.0-beta.1` matches `0.1.0`) and fails closed on base mismatch or
  malformed input. Regression coverage: `tests/unit/test_verify_release_version.py`.
- Database opening/pragma failures now raise a consistent `DatabaseError`
  instead of a raw `sqlite3` exception.

## [0.1.0] - 2026-12-06

First production release. Signal-only Forex binary-options research analyzer.

### Added
- **Read-only MT5 integration** (`data/mt5_connector.py`, `data/mt5_discovery.py`):
  terminal auto-discovery (install paths, registry, running process), optional
  approved auto-start, symbol mapping with broker-suffix matching, tick and M1
  rate reads, connection-state reporting. No order, trade, or position APIs.
- **Deterministic market pipeline** (`data/candle_builder.py`,
  `data/data_validator.py`, `data/market_feed.py`): tick → M1 candle builder
  with the "open = first observed tick in the minute" invariant, partial-candle
  exclusion, staleness/quality assessment, and a reader thread publishing
  immutable snapshots.
- **One-minute synchronisation** (`synchronization/`): system/simulated clocks,
  clock-jump monitor, latency monitor, and a candle scheduler that pre-computes
  strictly before the boundary and publishes only on a tick-confirmed new
  minute, suppressing (never fabricating) on missed boundaries or overruns.
- **Indicators** (`indicators/`): causal swing detection (confirmation-indexed,
  non-repainting), ATR/Bollinger/ADX/RSI/ROC, realised volatility, rolling
  statistics and bootstrap intervals.
- **Five independent strategies** (`strategies/`): market structure/price action,
  trend/momentum/acceleration, volatility/regime, liquidity/key-levels, and
  quantitative statistical patterns. Each returns a research strength score in
  `[0, 1]` — explicitly not a probability.
- **Signal pipeline** (`signals/`): candidate generation, weighted consensus
  with correlated-group discount, conflict suppression, data-quality and regime
  gates, one-signal-per-pair-per-candle deduplication (memory + SQLite), and a
  publisher that records suppression reasons.
- **Research engine** (`research/`): reproducible backtester (entry = entry-candle
  open, exit = same-candle close), walk-forward, out-of-sample reporting,
  calibration (ECE/Brier), regime breakdowns, and bootstrap uncertainty.
- **Monitoring** (`monitoring/`): metrics registry, health monitor, diagnostics
  collector with JSON export.
- **PySide6 dark GUI** (`gui/`): dashboard with five pair cards, live signal
  feed, history (search/filter/CSV export), strategy monitor, performance,
  MT5 diagnostics and settings pages.
- **SQLite persistence** (`storage/`): schema v1 with migrations, WAL, foreign
  keys, integrity checks, retention trim, backup/restore, and repositories for
  signals, evaluations, snapshots, and performance.
- **Tooling**: `main.py` CLI (GUI, headless, `--synthetic`, `--diagnose`,
  `--backtest`), `scripts/` (environment check, backtest runner, deterministic
  fixture regression, Windows build, release validation), PyInstaller spec,
  default TOML config.
- **CI/CD** (`.github/workflows/`): lint + type-check, Ubuntu and Windows test
  matrices, dependency audit, secret scan, research/packaging regression, and a
  tag-triggered Windows release pipeline with provenance.
- **Tests**: 124 passing across unit, strategy, research, integration and GUI
  layers, plus deterministic fixture regression.

### Fixed
- `.gitignore` no longer ignores `src/binary_bot/data/` (the `data/` pattern
  matched the source package, so it was never committed).
- `scripts/build_windows.py` no longer passes `--name`/`--onefile` to
  PyInstaller, which rejects makespec options when a `.spec` file is supplied.

### Known limitations
- Live behaviour against a real MetaTrader 5 terminal has not been validated in
  this environment (no MT5 on the build host); the MT5 path is covered by
  deterministic fixtures and synthetic data.
- The release executable is not code-signed.
- GUI rendering is validated on the Windows CI runner, not on this Linux host
  (no `libGL`).
