# Final Independent Release Audit — Binary Bot

**Audit date:** 2026-12-06
**Audited revision:** branch `arena/7ba5e8b9-production-grade-ai-assisted-f`, tip `f2dcbda`
(23 commits ahead of `origin/main` = `abdc816`), PR #1 (open, mergeable).
**Correction commits:** `d762856` carries all code, test and documentation
fixes. Later commits (`31730a3`, `3afdecc`, `3389f02`, `1dab731`) are validation
triggering and evidence updates only — **no code changed after `d762856`**.
**Scope:** independent re-verification before merge/release. Green CI was **not**
treated as evidence of correctness.
**Method:** full source read of every `src/` module, the test suite, the scripts,
the PyInstaller spec, all workflow files, all docs, and the complete PR diff;
plus targeted re-runs of the lint/type/test gates in the workspace and a clean
clone.

---

## 1. Executive summary

The codebase is genuinely signal-only: a repository-wide search found **no**
order, position, trade or broker-execution call in `src/`, `scripts/` or
`main.py`. There is no fabricated price, no hardcoded win rate and no
guaranteed-profit claim. The architecture (per-symbol reader threads, immutable
snapshots, cutoff-filtered strategy context, candle-boundary scheduler,
durable dedup) is sound and the honest-abstention design is consistent.

The audit did find real defects, including two that affected the **integrity of
the research claims** and one that made the **documented release pipeline
unusable**. All CRITICAL/HIGH findings are fixed in this pass with regression
tests. No CRITICAL severity finding was found.

| Severity | Total | Fixed | Remaining |
| --- | --- | --- | --- |
| CRITICAL | 0 | 0 | 0 |
| HIGH | 5 | 5 | 0 |
| MEDIUM | 11 | 1 | 10 |
| LOW | 8 | 0 | 8 |
| INFORMATIONAL | 3 | 0 | 3 |

**Recommendation: READY FOR CONTROLLED BETA** — see §10. The software-
engineering gate is satisfied; the live-market and trading-performance gate is
**not** and cannot be satisfied from this sandbox.

---

## 2. Repository audit

### 2.1 Verification performed

* 160 tracked files; 23 commits; full `git log`/diff read.
* `grep -rniE "order_(send|close|modify|delete)|position_(open|close)|trade_(buy|sell)|market_order|place_order|execute_trade"` over `src/ scripts/ main.py` → **empty**.
* `grep -rn "mt5\.order|mt5\.position|mt5\.trade" src/` → **empty**.
* Hardcoded-win-rate scan → only computed values and UI labels; no constants.
* `grep -rnE "import (pandas|scipy|pyqtgraph)"` → **none** (see M-3).
* Placeholder scan (`TODO|FIXME|XXX|HACK|NotImplemented`) → only one docstring
  word ("placeholder win rate" in `performance_page.py`, which describes the
  *empty* state, not a fake value).
* All required files present: `pyproject.toml`, `requirements.lock`,
  `binary_bot.spec`, `main.py`, `README.md`, `LICENSE`, `CHANGELOG.md`,
  `SECURITY.md`, `RELEASE_NOTES.md`, 13 docs, 3 workflow files, PR/issue
  templates, `assets/icons/app.ico`, `config/default_config.toml`.

### 2.2 Findings

**R-1 — Release pipeline is broken (HIGH, FIXED).**
`release.yml` referenced `needs.build.outputs.version`, but the `build` job only
wrote `$GITHUB_ENV`, never `$GITHUB_OUTPUT`. The `publish` job therefore
resolved an empty version, downloaded an artifact named `release-`, and could
never publish. Independently, `sed -i` was run on `windows-latest` without
`shell: bash` (default PowerShell → `sed` missing), and the release action was
an unpinned third party (`softprops/action-gh-release@v2`).
*Reproduction:* read `.github/workflows/release.yml` at `f2dcbda`; `grep outputs`.
*Correction:* `release.yml` rebuilt — version gate against `binary_bot.__version__`,
explicit job output, `shell: bash` everywhere, `--clean` build, SHA-256 +
`provenance.json`, and `gh release create` (first-party CLI) instead of the
third-party action.
*Test evidence:* `tests/unit/test_validate_release.py`; workflow YAML validated
by the CI lint job; the version-gate snippet was executed locally and exits 1 on
a mismatched version and 0 on a match.

**R-2 — `tests.yml` upload could silently succeed with no artifact (LOW, FIXED).**
Added `if-no-files-found: error`.

**R-3 — Tag pushes did not run CI (LOW, FIXED).** `ci.yml` filtered
`push.branches` only; a release tag bypassed the test suite. Added
`push.tags: ["v*"]`.

**R-4 — Dead code (MEDIUM, not fixed).** `synchronization/time_sync.py`
(`TimeSynchronizer`), `research/reporting.py::render_walk_forward_report` /
`render_calibration_report`, `core/events.py::DiagnosticsMessage`,
`data/types.py::SignalStatus`, `gui/dialogs/error_dialog.py::ErrorDialog`, and
`data/candle_builder.py::is_partial_candle` (production code used only by
tests) are unreferenced. `CandleScheduler._last_minute` and
`_processed_candles` are written but never read. ~20 helpers/exceptions are
defined but never used.
*Correction (recommended):* delete, or wire the reporting functions into the
`--backtest` CLI so walk-forward/calibration are actually reachable.

**R-5 — `WalkForwardAnalyzer` is unreachable and untested (MEDIUM, not fixed).**
FR-6.2 lists walk-forward validation, and `research/walk_forward.py` implements
it, but nothing calls it and no test covers it. The "walk-forward" claim in the
ROADMAP is therefore unsupported by executed evidence.
*Correction (recommended):* expose it via `scripts/run_backtest.py --walk-forward`
and add `tests/research/test_walk_forward.py`, or downgrade the claim.

---

## 3. Quantitative research audit

### 3.1 One-minute expiry — the central question (HIGH, FIXED)

**Question:** does `entry_candle.open → entry_candle.close` accurately represent
a 1-minute expiry?

**Answer: no, not exactly.** The contract is entered at the boundary ``T`` (the
live publisher uses the first observed tick at the boundary) and expires at
``T + 60s``. The settlement price is the **first observable price at or after**
``T + 60s``. `entry_candle.close` is the *last tick before* ``T + 60s``, i.e. it
is sampled up to one tick early. At a boundary where price crosses the entry
level in the final seconds of the minute, the two rules can disagree. The old
rule is therefore an approximation, and it was presented in
`docs/BACKTESTING.md` as if it were the settlement.

**Correction implemented** (`research/expiry.py`):

* `evaluate_tick_expiry(...)` — settles on the first **valid** tick with
  `time >= expiry_time` (the exact rule requested). Invalid ticks (bid > ask,
  future-dated, non-finite) are rejected by the same validator the live ingest
  path uses.
* `evaluate_ohlc_expiry(..., mode="next_open")` — OHLC-only approximation that
  uses the **open of the following candle**, which is the first observable price
  at or after the expiry timestamp. This is the new default.
* `evaluate_ohlc_expiry(..., mode="same_close")` — the legacy rule, retained only
  to reproduce older reports and explicitly labelled an approximation.
* `first_tick_at_or_after(...)` returns `None` when nothing observable exists;
  callers must retry, never guess.

`Backtester.run_symbol` now accepts `ticks=`, `exit_price_mode=`,
`include_pre_boundary_candle=` and `expiry_seconds=`, and records the actual
`exit_time`/`exit_price` on every `TradeOutcome`.

*Reproduction (before):* `python -c "from binary_bot.research.backtester import Backtester; ..."`
on the fixture showed `exit_price == entry_candle.close`.
*Test evidence:* `tests/research/test_expiry.py` — 15 cases covering the first
observable tick, invalid-tick rejection, the `None`-when-unobserved path, the
`next_open` and `same_close` OHLC modes, tie handling, the backtester wiring in
both modes, and rejection of an unknown mode.

### 3.2 Backtest/live history alignment (HIGH, FIXED)

The live precompute is dispatched **before** the boundary (default lead 3 s), so
the candle that closes *at* the boundary is still forming and is not in
`SymbolContext.candles`. The live strategy therefore decides on history ending
at candle ``i-2``. The backtester used `candles[0:i]`, i.e. it quietly granted
itself candle ``i-1`` — one extra completed candle the live engine cannot see.
The backtest was thus slightly more informed than the live system it claimed to
reproduce.

**Correction:** `Backtester.run_symbol(..., include_pre_boundary_candle=False)`
is now the default and excludes candle ``i-1``; the behaviour is asserted by
`test_backtest_history_excludes_pre_boundary_candle_by_default` and the opt-in
variant by `test_backtest_history_can_include_pre_boundary_candle`.

**Residual (documented, MEDIUM):** the live precompute reads mutable
`SymbolContext` state from a worker thread, so the *exact* history at a given
boundary depends on when the asynchronous job happens to run. A late-running
job can include candle ``i-1``. This is not look-ahead (nothing after the cutoff
is readable) but it is non-deterministic. Recommended follow-up: freeze a
snapshot at dispatch.

### 3.3 Look-ahead / repaint review (no defect found)

* `indicators/base.py` — every primitive is causal by construction; `ema`,
  `wilder_smooth`, `rolling_*`, `slope`, `true_range` only read `0..i`.
* `indicators/structure.py::detect_swings_causal` indexes swings by their
  **confirmation bar** (`swing_high[i+order]` for the extremum at `i`), so a
  mask read up to bar `t` never exposes `t+1`. `analyse_structure` compares the
  last confirmed swing with `close[n-1]`.
* `StrategyManager.evaluate_symbol` filters `candles`/`ticks` by
  `as_utc(t) <= cutoff` under `symbol_context._lock`, requires ≥ 30 candles and
  computes the regime from the same truncated series.
* `CandleBuilder` exposes only **completed** candles for analysis; the trailing
  candle is `current_candle` and is excluded. `_warm_up` drops candles with
  `time >= now`.
* `Backtester` never reads `candles[index+1]` for the *decision*; the next
  candle is used only for the expiry price, which is after the entry instant.
* `liquidity.py::evaluate_levels` uses `close[-1]` and confirmed swings only.

### 3.4 Statistical validity (MEDIUM, partly addressed)

* `compute_metrics` excludes ties from `win_rate`/`sample_size`. For a binary
  contract a tie returns the stake (void), so excluding ties from the denominator
  is defensible, but it must be stated. `expected_value_per_unit` uses
  `win_rate*p - (1-win_rate)`, which is correct **only** under void ties.
  Documented in `docs/BACKTESTING.md`.
* `max_losing_streak` ignores ties (a tie breaks the streak). Acceptable but now
  documented.
* No per-direction (CALL vs PUT) breakdown is surfaced in the GUI; the research
  layer can compute it (`aggregate_by`) but nothing calls it. Recommended.
* `statistical_strategy` has a duplicated `call_prob is not None` guard and
  computes `si.zscore(closes, window)[-1]` twice (LOW, not fixed).
* The bootstrap CI (`bootstrap_win_rate_ci`) is seeded and deterministic. Good.

### 3.5 Reproducibility

`SyntheticDataSource` is seeded; `run_fixture_regression.py` runs the backtest
twice and compares, asserting determinism. The expiry change keeps this
property (the regression compares the code against itself). Walk-forward and
calibration remain unreachable (R-5).

---

## 4. Signal timing audit

Verified in `synchronization/candle_scheduler.py`, `signals/publisher.py`,
`signals/deduplicator.py`, `data/market_feed.py`.

* **Precompute before the boundary:** `boundary = floor_minute(last_tick)+1min`;
  dispatch starts at `boundary - 3s`; `cutoff = boundary - 1min`. ✅
* **No future candle access:** `evaluate_symbol` filters `<= cutoff`;
  `context.candles` contains completed candles only. ✅
* **Publication waits for an observable new candle:** publish requires
  `floor_minute(last_tick) >= boundary`; otherwise it waits and finally
  suppresses after `max_publication_latency` (8 s). ✅
* **Entry price is not fabricated:** `entry_price = context.last_price`
  (the last validated tick's bid). If `None`, the signal is suppressed. ✅
* **True publication time / latency:** `signal_time = observed`,
  `latency_ms = (observed - boundary)*1000`, clamped at 0; `validity` is
  `valid`/`late` against `max_publication_latency_seconds`. Never backdated. ✅
* **Missing/delayed ticks suppress:** `validate_tick` rejects stale (> 10 s),
  future (> 30 s), non-finite, non-positive and `bid > ask` ticks; the reader
  sets `missing_reason` and the scheduler suppresses. ✅
* **Duplicates impossible:** in-memory `_seen` + durable
  `UNIQUE(pair, candle_id)` enforced inside `BEGIN IMMEDIATE`
  (`insert_with_evaluations` returns `False` → "duplicate (race)"). ✅
* **Every failure path emits a reason** (`SignalSuppressed` + diagnostics). ✅

**T-1 — Live outcomes were never resolved (HIGH, FIXED).** FR-3.8 requires the
"actual evaluation time" to be stored, and `signal_outcomes` existed with a
repository, but nothing ever wrote to it. The Performance page could therefore
never show a live result and the product could not measure its own accuracy.

**Correction:** `signals/outcomes.py::OutcomeResolver` (daemon thread) queries
`SignalRepository.list_expired_unresolved(now)` and settles each signal from
the first valid tick at/after `expiry_time`, writing `signal_outcomes` and
publishing `SignalResolved`. A signal with no observable tick stays unresolved
and is retried. Wired into `Application.start()/stop()`.
*Test evidence:* `tests/unit/test_outcomes.py` (6 cases: first-observable-tick
settlement, unresolved-when-unobserved, idempotence, PUT direction, event
publication, and the expired/unresolved query) and
`tests/unit/test_application_wiring.py::test_application_starts_supervisors`.

**T-2 — GUI history filter used local time as UTC (MEDIUM, FIXED).**
`QDateTimeEdit.dateTime().toPython()` returns naive **local** wall-clock time;
`list_signals` then treated it as UTC via `as_utc`, so on any machine not on UTC
the date-range filter was shifted by the UTC offset. Fixed with
`.toUTC().toPython()`. Not unit-testable on this host (no Qt); flagged for the
Windows checklist (§6.3).

---

## 5. MT5 integration audit

### 5.1 What is implemented

`data/mt5_discovery.py` (registry/default paths/process check/launch),
`data/mt5_connector.py` (lazy `MetaTrader5` import, `initialize`, symbol
discovery and suffix matching, `symbol_info_tick`, `copy_ticks_range`,
`copy_rates_from`, `copy_rates_range`, server-time→UTC conversion, state
reporting), `data/symbol_mapper.py`, `data/historical_data.py`,
`data/data_validator.py`, `data/candle_builder.py`, `data/market_feed.py`.

### 5.2 Findings

**MT5-1 — `symbol_select` was never called (HIGH, FIXED).** `MT5Connector`
exposes `select_symbol()` (Market Watch subscription) but nothing called it, and
`discover_symbols` does not subscribe either. On a real terminal, ticks for
symbols absent from Market Watch are frequently unavailable or stale, so the
live feed could silently produce nothing while the UI claimed to be running.
**Correction:** `select_symbol` added to the `MarketDataSource` ABC (default
no-op) and called for every resolved pair in `Application._prepare_symbols`;
partial failures are recorded in diagnostics.
*Test evidence:* `tests/unit/test_application_wiring.py`
(`test_prepare_symbols_subscribes_every_pair`,
`test_select_symbol_failure_is_reported_not_raised`).

**MT5-2 — FR-1.8 reconnection was not implemented (HIGH, FIXED).** The
`reconnect_*` settings, their validation and the Settings UI existed, but no
code performed reconnection; `RECONNECT_*` constants were dead. A terminal that
dropped mid-session stayed dead until restart.
**Correction:** `data/reconnect.py::ReconnectManager` — periodic
`connection_state()` supervision, exponential backoff with cap and optional
jitter, retry cap, `ConnectionChanged`/`HealthMonitor` transitions, and an
`on_recovered` callback that re-subscribes symbols, re-warms history and starts
the engine if it was never started.
*Test evidence:* `tests/unit/test_reconnect.py` (4 cases: live no-op, backoff
growth then recovery, cap holds at max delay, callback failure is contained).

**MT5-3 — `copy_rates_from` is passed UTC time (LOW, not fixed).**
`get_candles` passes `utc_now()` to `copy_rates_from`, which MT5 interprets in
server time. Because the common broker offsets are whole hours, M1 boundary
alignment is unaffected; a whole-hour server offset still returns the intended
minute grid. Half-hour/DST offsets could shift the window. The configurable
`mt5.server_utc_offset_hours` override exists. Recommended: convert to server
time before the call.

**MT5-4 — server-time conversion assumes a whole-hour offset (LOW, not fixed).**
`_resolve_server_offset` reads `terminal_info().timezone` / `account_info()
.timezone` and subtracts whole hours. MT5 does not expose DST separately, so a
broker that changes offset seasonally needs `server_utc_offset_hours` set
manually. Documented in `docs/TROUBLESHOOTING.md`.

**MT5-5 — `get_ticks_range` treats a zero spread as `None` (LOW, not fixed).**
`float(...) - float(...) or None` maps a legitimate `0` spread to `None`.

**MT5-6 — `_symbol_info.canonical` uses `rstrip("0123456789")` (LOW, not fixed).**
`discover_symbols` keys results by the *requested* canonical, so the computed
`canonical` field is informational only; the `rstrip` is odd but harmless.

### 5.3 What was **not** verified

No MetaTrader 5 terminal exists in this sandbox. Therefore the following are
**unverified**, regardless of CI status: `initialize()` against a real terminal,
broker login/session detection, real `symbol_info_tick` freshness, real
`copy_rates_*` alignment, `symbol_select` behaviour, auto-start, and the
reconnect loop against a live drop. CI exercises only the non-Windows paths and
import-level checks. **Live MT5 operation must not be claimed.**

### 5.4 Windows live-validation checklist

Run this on the target Windows 10/11 64-bit machine before any beta use. Record
the observed value for each step.

**A. Environment**
1. Install Python 3.11.x and run `python scripts/environment_check.py`; confirm
   `platform=win32`, Python 3.11, all imports OK, Qt platform plugin available.
2. Confirm MT5 is installed at the default path or set `mt5.terminal_path`.
3. Log in to the broker in MT5 and confirm the five pairs are visible in Market
   Watch. Add any missing pair manually.
4. Note the broker server time vs local time; set `mt5.server_utc_offset_hours`
   if the app's candle grid is offset.

**B. Build / launch**
5. `python scripts/build_windows.py --clean` → `dist/BinaryBot.exe`.
6. `python scripts/validate_release.py dist/BinaryBot.exe` → 64-bit PE.
7. Launch `BinaryBot.exe`; confirm the GUI opens, the header shows
   `connected`/`ready`, and the MT5 page lists broker/server/account.
8. Time the cold start; NFR-3 target is < 10 s.

**C. Data path**
9. Confirm all five pair cards show a live price that changes at least once per
   10 s, and `Data quality` is high (≥ 0.80, not stale).
10. Confirm `Candle` advances exactly on the minute and the candle count grows.
11. Stop the MT5 terminal (or disable the network): confirm the banner turns to
    a disconnected state, signals stop, and **no** signal is published while
    disconnected. Restart MT5: confirm the app reconnects automatically within
    the configured backoff (log line `Reconnected to market data source`).
12. In MT5, remove a pair from Market Watch and re-add it: confirm the app
    subscribes on startup (log `subscribed 5/5 pairs`).

**D. Signal path**
13. Wait for a published signal. Verify in History: entry price equals a real
    observed tick (compare with MT5), latency is a plausible positive number,
    `validity` is `valid`, and the intended expiry is boundary + 60 s.
14. Confirm at most one signal per pair per M1 candle (DB unique constraint).
15. After expiry, open Performance: the "Resolved win rate" tile must populate
    from `signal_outcomes`, and the outcome must match a manual comparison of
    the entry price vs the first tick at/after expiry.
16. Block ticks for > 10 s (pause MT5): confirm the scheduler suppresses with a
    reason in Diagnostics and never fabricates a candle/price.

**E. Time / UI**
17. Change the Windows clock by ±5 min while running: confirm the scheduler
    re-anchors (log `Clock jump detected`) and no boundary is published twice.
18. At 1920×1080, 1600×900 and 1366×768 and 125 %/150 % scaling: confirm no
    clipping/overlap and no frozen UI (NFR-3/FR-7.3).
19. History: set a date range and confirm the filter matches UTC instants
    (regression test for T-2).
20. Close the app: confirm the DB trims, logs rotate, and no orphan reader
    threads remain (process exits).

**F. Research**
21. `python -m binary_bot.main --backtest <csv>` on exported M1 data; confirm
    the report states the payout assumption and break-even rate.
22. Run `python scripts/run_fixture_regression.py` → `OK: deterministic`.
23. Run a tick-level export through `research.expiry.evaluate_tick_expiry` and
    compare with the OHLC `next_open` result; record the disagreement rate as a
    measure of approximation error.

---

## 6. Windows application audit

### 6.1 Packaging

`binary_bot.spec` is a one-file EXE (`console=False`, `icon=app.ico`), with
`collect_submodules("PySide6")` hidden imports, `dark.qss` + icon datas, and
exclusions for `pytest`, `mypy`, `ruff`, `scipy.stats`, `tkinter`, `matplotlib`.
`scripts/build_windows.py` correctly forwards only `--distpath/--workpath/
--clean/--noconfirm` (PyInstaller rejects `--name/--onefile` with a spec).
`scripts/validate_release.py` checks MZ/PE, AMD64 machine and a 1 MB floor.

**Verified:** the `Packaging smoke (Windows)` job built `dist/BinaryBot.exe` on
`windows-latest` and `validate_release.py` confirmed a 64-bit PE (run
`47758078764`, both jobs green).

**Not verified locally:** the EXE cannot be built or run here (Linux, no
`libpython3.11.so.1.0`). Low: `block_cipher = None` and the optional
`assets/version.txt` version resource are absent; `validate_release.py` cannot
check the embedded version resource or code signing.

### 6.2 Runtime

* DB init + migrations + integrity check at startup; WAL, foreign keys, busy
  timeout, per-operation connections, `BEGIN IMMEDIATE` transactions. ✅
* Settings persistence via TOML (`save_settings`/`load_settings`), config dir
  under `%LOCALAPPDATA%\BinaryBot`. ✅
* Logging: rotating file + optional JSON, console; no secrets by design. ✅
* Shutdown: scheduler → feed readers → source → retention trim; GUI `closeEvent`
  confirms and stops the application. ✅
* GUI: PySide6 dark theme, dashboard, five pair cards, signal feed, history
  (search/filter/sort/export), strategy monitor, performance, MT5, settings.
  ✅ (code-level)

**Only CI-tested / not verifiable here:** any actual Qt rendering, layout at the
four required resolutions, DPI scaling, and the GUI tests
(`tests/gui/test_gui_imports.py` skips locally for lack of `libGL`). The GUI
test job runs on `windows-latest` with `QT_QPA_PLATFORM=offscreen`, which
verifies construction but **not** visual layout.

**W-1 — `PerformancePage` "Resolved win rate" was dead before T-1 (FIXED by
T-1)**: it reads `signal_outcomes`, which is now populated by the resolver.

**W-2 — `PairCard.direction` shows the first candidate strategy's direction,
not the consensus (LOW, not fixed).** `StrategyManager.evaluate_symbol` sets
`symbol_context.direction` from `candidates[0]`. The published signal uses the
consensus, so the card can disagree with the feed. Recommended: derive the card
direction from the last published signal.

---

## 7. Security / CI-CD audit

### 7.1 Actions permissions

* `ci.yml`: `contents: read`, `checks: write` — least privilege. ✅
* `security.yml`: `contents: read`. ✅
* `tests.yml`: `contents: read`. ✅
* `release.yml`: `contents: write` — required to create a release; scoped to the
  release job's needs. ✅

### 7.2 Third-party action pinning (MEDIUM, not fixed)

All actions use mutable major tags: `actions/checkout@v4`,
`actions/setup-python@v5`, `actions/upload-artifact@v4`. GitHub's own actions
are first-party and low risk, but supply-chain best practice is to pin to a full
commit SHA. *Recommended:* pin and add a renovate/dependabot config. Not changed
here because an incorrect SHA would break the pipeline.

### 7.3 Secrets

`security.yml` runs a pattern scan over tracked files (excluding `*.md`,
`tests/**`, `docs/**`). Manual review of the diff found no credentials, tokens
or keys. `config/user_config.toml` and `local_config.toml` are git-ignored; the
app stores no broker credentials (it reads the already-logged-in terminal). ✅

### 7.4 Dependencies

`pip-audit` runs on every push/PR and weekly. `requirements.lock` pins 35
packages. **M-3:** `pandas`, `scipy` and `pyqtgraph` are declared runtime
dependencies but never imported anywhere in `src/`, `scripts/` or `tests/`. They
add install size and attack surface for no benefit. The user's stated stack
includes them, so they were left in place; the honest recommendation is to
either use `pyqtgraph` for a real price chart or drop all three.

### 7.5 Release tagging / provenance / version consistency

* Version appears in `pyproject.toml` (`0.1.0`), `binary_bot/__init__.py`
  (`0.1.0`), `CHANGELOG.md`, `RELEASE_NOTES.md`. ✅
* `main.py --version` hardcodes `"0.1.0"` instead of importing `__version__`
  (LOW, not fixed) — a future bump will silently drift.
* `release.yml` now **fails** if the tag/input version does not equal
  `binary_bot.__version__`, so a mismatched release cannot be cut.
* Provenance: `provenance.json` (artifact, SHA-256, size, version, commit,
  timestamp, runner, tool) plus a `.sha256` sidecar. No SBOM is generated
  (MEDIUM, not fixed — `pip-licenses` was in the old workflow but never wired to
  an artifact).

### 7.6 PR protection

Branch protection settings cannot be read from this sandbox. The repo has a PR
template and issue templates. PR #1 is open and mergeable with all checks green.
**Not verified:** required reviewers / status checks on `main`.

---

## 8. Detailed findings register

| ID | Severity | Module | Status |
| --- | --- | --- | --- |
| R-1 | HIGH | `.github/workflows/release.yml` | Fixed |
| R-2 | LOW | `.github/workflows/tests.yml` | Fixed |
| R-3 | LOW | `.github/workflows/ci.yml` | Fixed |
| R-4 | MEDIUM | `synchronization/time_sync.py`, `research/reporting.py`, `core/events.py`, `data/types.py`, `gui/dialogs`, `candle_scheduler.py` | Open |
| R-5 | MEDIUM | `research/walk_forward.py` | Open |
| Q-1 | HIGH | `research/backtester.py`, new `research/expiry.py` | Fixed |
| Q-2 | HIGH | `research/backtester.py` | Fixed |
| Q-3 | MEDIUM | `research/backtester.py` (live snapshot non-determinism) | Open |
| Q-4 | MEDIUM | `research/performance.py` (tie handling) | Documented |
| Q-5 | LOW | `strategies/statistical_strategy.py` | Open |
| T-1 | HIGH | new `signals/outcomes.py`, `storage/repositories.py` | Fixed |
| T-2 | MEDIUM | `gui/pages/history_page.py` | Fixed |
| MT5-1 | HIGH | `data/mt5_connector.py`, `core/application.py` | Fixed |
| MT5-2 | HIGH | new `data/reconnect.py`, `core/application.py` | Fixed |
| MT5-3 | LOW | `data/mt5_connector.py` | Open |
| MT5-4 | LOW | `data/mt5_connector.py` | Open |
| MT5-5 | LOW | `data/mt5_connector.py` | Open |
| MT5-6 | LOW | `data/mt5_connector.py` | Open |
| W-1 | MEDIUM | `gui/pages/performance_page.py` | Fixed (via T-1) |
| W-2 | LOW | `data/symbol_context.py`, `gui/components/pair_card.py` | Open |
| S-1 | MEDIUM | `.github/workflows/*` (action pinning) | Open |
| S-2 | MEDIUM | `.github/workflows/release.yml` (no SBOM) | Open |
| S-3 | LOW | `src/binary_bot/main.py` (`--version`) | Open |

---

## 9. Verification evidence (this pass)

Commands run in the workspace unless noted.

| Gate | Command | Result |
| --- | --- | --- |
| Lint | `ruff check src tests scripts main.py` | All checks passed |
| Types | `mypy src` | Success: no issues in 92 files |
| Tests | `QT_QPA_PLATFORM=offscreen pytest -q` | **151 passed, 2 skipped** |
| New expiry tests | `pytest tests/research/test_expiry.py` | 15 passed |
| New outcome tests | `pytest tests/unit/test_outcomes.py` | 6 passed |
| New reconnect tests | `pytest tests/unit/test_reconnect.py` | 4 passed |
| New wiring tests | `pytest tests/unit/test_application_wiring.py` | 3 passed |
| Clean clone (pre-audit) | `pytest -m "not gui" --cov` in `/tmp/bbfinal` at `e5a0ba8` | 124 passed, 2 skipped, TOTAL 65 % |
| CI (pre-audit) | runs `47758761447` + `47758761406` (`e5a0ba8`), `47759652609` + `47759652620` (PR #1) | all success |
| CI (post-fix) | runs `47767033803` + `47767033871` (`d762856`) | all success |
| CI (final tip) | runs `47768442257` + `47768442301` (`3afdecc`) | all success |
| PR #1 checks (final) | runs `47768936605` (CI) + `47768936620` (Security) at `3389f02` | 5/5 pass, PR CLEAN/MERGEABLE |
| Tests workflow | run `47767632299` (`d762856`): research regression + packaging smoke | both jobs success, 64-bit PE validated |
| Packaging smoke (pre-audit) | run `47758078764` | both jobs success |
| Workflow YAML | `yaml.safe_load(...)` for all 4 files | ok |
| Release archive/provenance | local execution of the `release.yml` archive + provenance block | ZIP, `.sha256`, `provenance.json` produced |
| Version gate | local execution of the release version check | exit 0 on match, exit 1 on mismatch |

The 2 skips are `tests/gui/test_gui_imports.py` (no `libGL` on this host) and
`tests/integration/test_application.py::test_application_reports_missing_mt5`
(MT5 is Windows-only). Both run on the Windows CI job.

---

## 10. Recommendation

### READY FOR CONTROLLED BETA — not yet a production release

**Software-engineering readiness: satisfied.** Lint, types and 151 tests pass;
the signal-only architecture is real; no fake data or hardcoded statistics; the
five HIGH defects found by this audit are fixed with regression tests; the
release pipeline is now functional and version-gated.

**Live-market and trading-performance validation: NOT satisfied and not
claimable from this environment.**

* No MetaTrader 5 terminal was available, so the entire live data path —
  discovery, `initialize`, symbol subscription, real ticks, reconnection on a
  real drop — is unverified. CI proves imports and non-Windows logic, not market
  operation.
* No real signal has ever been published or settled. The new outcome resolver is
  tested against deterministic fixtures only.
* No out-of-sample performance claim is supported: the available history is a
  240-candle fixture, far below the pre-registered acceptance criteria in
  `docs/BACKTESTING.md`. The 0.1.0 research numbers are **not** evidence of
  future performance.
* GUI layout, DPI scaling and responsiveness are unverified.

**Conditions before a production release:**

1. Complete the §5.4 Windows live-validation checklist on a real terminal and
   record the results.
2. Run at least one full trading week in a non-live (observation) mode with the
   outcome resolver enabled, and confirm realised outcomes match the DB.
3. Close the MEDIUM items that affect claims: expose walk-forward/calibration
   (R-5), decide on the unused dependencies (M-3), and freeze the live precompute
   snapshot (Q-3).
4. Pin third-party actions to commit SHAs (S-1).
5. Do **not** merge PR #1 or cut a release until (1) is done and the user has
   accepted the residual risk.

### Merge guidance

PR #1 is mergeable and green. Merging to `main` is an **engineering** decision
and is reasonable once the user accepts that the branch has not been validated
against a live terminal. It must **not** be accompanied by a production release
or any performance claim. The honest status of `main` after merge is:
*signal-only software, CI-green, live-market-unvalidated.*

---

## Addendum — post-audit controlled-beta work (2026-12-06, tip `cd060ff` and later)

The audit recommendation above was written at `f2dcbda`. The following work has
landed since, still on PR #1, all CI-gated:

* Controlled-beta event log (`storage/migrations.py` v2 → `signal_events` +
  `strategy_evaluation_events`; `storage/models.py`; `storage/repositories.py`):
  every eligible candidate, every rejection/suppression with reason, per-strategy
  evaluation results, regime, data quality, candle timestamps, publication
  latency, entry/expiry reference prices, resolved and unresolved outcomes.
  `source` (`mt5` vs `synthetic`) is recorded per row and the report tool
  enforces single-source reporting.
* Live outcome resolution mirrors into the beta log (`signals/outcomes.py`);
  unresolved signals stay `UNRESOLVED` — never guessed.
* Controlled-beta performance report (`monitoring/performance_report.py`,
  `scripts/performance_report.py`): total/resolved/pending, CALL/PUT split,
  pair/strategy/regime slices, win rate (ties excluded) with Wilson 95% CI,
  break-even at the assumed payout, EV per unit, no profitability banner.
  Synthetic and live results are never pooled.
* Diagnostics export now embeds recent connection events and the beta event log
  **grouped by source** (`monitoring/diagnostics.py`).
* Database layer hardening: opening/pragma failures now raise a consistent
  `DatabaseError` instead of a raw `sqlite3` exception.
* Validator-rejected candidates are recorded as `REJECTED` in the beta log
  (previously `SUPPRESSED`), via a `SignalSuppressed.kind` discriminator;
  `SUPPRESSED` now means passed-but-not-published.
* New final PR review document (`docs/FINAL_PR_REVIEW.md`); runbook and gate documents: `docs/WINDOWS_BETA_VALIDATION.md` (the live
  checklist operationalised on Windows), `docs/BETA_EXIT_CRITERIA.md` (the
  four-track, human-sign-off exit gate), plus a beta stability test module
  (`tests/integration/test_beta_stability.py`, 12 tests: five-pair long run,
  snapshot poll budget, missing/delayed ticks, duplicate boundary events,
  backup/restore round-trip, corruption refusal, reconnect recovery, graceful
  shutdown with pending outcomes).
* Gates at the beta tip: `ruff` clean; `mypy src` clean (94 files);
  full `pytest` **183 passed, 2 skipped** (GUI skip: no Qt/libGL; MT5
  lifecycle skip: Windows-only).

None of this changes the live-market status: the §10 limitations still apply.
The PR remains a controlled-beta candidate — not a production release, not a
performance claim — until `docs/WINDOWS_BETA_VALIDATION.md` is executed on a
real terminal and `docs/BETA_EXIT_CRITERIA.md` is satisfied with sign-off.
