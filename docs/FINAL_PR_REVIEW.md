# Final PR Review — Binary Bot (PR #1)

**Review date:** 2026-12-06
**Branch:** `arena/7ba5e8b9-production-grade-ai-assisted-f`
**Commit range reviewed:** `abdc816` (`main`, "Initial commit", 1 file: `README.md`)
→ `507a04f` (PR head). 38 commits. 177 files changed, +19,650 / −1.
**PR:** #1, OPEN, `MERGEABLE`, base `main`. Branch protection was not
modified. **No merge is performed as part of this review.**
**Scope of this document:** the final gate review required before any merge
decision is even discussed. It does not authorise a release, and it does not
constitute production readiness (see `docs/BETA_EXIT_CRITERIA.md`).

---

## 1. Method

Every area named in the review request was inspected against the current
branch tip (not against green CI), with the relevant code path read in full
and its tests identified:

- `src/binary_bot/research/expiry.py` — outcome classification and expiry
  settlement semantics.
- `src/binary_bot/research/backtester.py` — history visibility and expiry
  evaluation wiring.
- `src/binary_bot/signals/outcomes.py` — live outcome resolution.
- `src/binary_bot/data/reconnect.py` — connection supervision and recovery.
- MT5 symbol-subscription changes (`MarketDataSource.select_symbol`,
  `MT5Connector.select_symbol`, `Application._prepare_symbols`).
- Database outcome resolution (`storage/migrations.py`, `models.py`,
  `repositories.py::SignalOutcomeRepository` / `SignalEventRepository`,
  `signals/outcomes.py` mirror writes, `BetaSignalLogger`).
- `.github/workflows/release.yml` (in full) and the complete diff of all
  workflow files against the branch baseline that introduced them
  (`88ef190`), plus `origin/main` (which contains **only** `README.md`, so
  the workflows are new, not replacements).
- GitHub Actions permissions on all four workflows.
- Local gates re-run at the review tip: `ruff check src tests scripts main.py`
  clean; `mypy src` clean (94 files); full `pytest` → **183 passed,
  2 skipped** (GUI skip = no Qt/libGL; MT5 lifecycle skip = Windows-only);
  `scripts/run_fixture_regression.py` deterministic; `main.py --version` and
  `--diagnose` smoke OK.

---

## 2. Fix integration verification

| # | Audit finding | Fix (commit) | Integration verified |
|---|---|---|---|
| 1 | Expiry settlement could use a pre-expiry close (HIGH) | `research/expiry.py`; `resolve_outcome` tie rule; first-valid-tick-at-or-after rule (`d762856`) | Wired into `Backtester._evaluate_expiry` (tick mode + `next_open` default) and `OutcomeResolver.run_once`. Tests: `tests/research/test_expiry.py` (15), `tests/unit/test_outcomes.py` (6). **Integrated** |
| 2 | Backtester granted itself the boundary-closing candle (HIGH) | `Backtester.run_symbol(..., include_pre_boundary_candle=False)` default (`d762856`) | Live precompute runs pre-boundary, so exclusion matches live visibility. Tests in `tests/research/test_backtester.py`. **Integrated** |
| 3 | Live signals never settled — performance unverifiable (HIGH) | `signals/outcomes.py::OutcomeResolver`; `list_expired_unresolved`; `SignalResolved` event; `signal_outcomes` upsert; beta-log mirror (`d762856`) | Started in `Application.start()` after the engine, stopped in `stop()` before the scheduler tears down. Unresolvable signals stay `UNRESOLVED` (never guessed); `update_outcome` has no status guard, so a later observation rescues an `UNRESOLVED` row idempotently. Tests: `tests/integration/test_beta_lifecycle.py`, `test_beta_stability.py`. **Integrated** |
| 4 | No reconnection on MT5 drop (HIGH) | `data/reconnect.py::ReconnectManager`: capped exponential backoff + jitter (1s→2s→4s…≤60s, max 12 attempts then capped-delay parking), `ConnectionChanged` transitions, health updates, `on_recovered` re-subscribe/re-warm callback; wired in `start()`/`stop()` with recovery-vs-shutdown lock ordering (`d762856`) | `Application._on_recovered` re-runs `_prepare_symbols` + `_warm_up` (or starts the engine if it never ran). Tests: `tests/unit/test_reconnect.py` (4), recovery via `on_recovered` callback verified; integration test `test_reconnect_publishes_transitions_and_recovers`. **Integrated** |
| 5 | Symbols present in Market Watch never received ticks (HIGH; MT5-1) | `SymbolReader` requires ticks; `MT5Connector.select_symbol` → `symbol_select(broker, True)` best-effort; default no-op for synthetic/recording sources; called for every resolved pair in `_prepare_symbols` with `subscribed N/M` diagnostics on partial failure (`d762856`) | Re-verified on recovery path too (`_on_recovered` → `_prepare_symbols`). Tests: `tests/unit/test_application_wiring.py`. **Integrated** |
| 6 | Release pipeline unrunnable (HIGH) | `release.yml` rebuilt: version gate accepting prerelease tags whose PEP-440 base matches the package base — `scripts/verify_release_version.py` (originally exact-equality; relaxed in the PR #2 fix) — `$GITHUB_OUTPUT` wiring, `shell: bash`, `--clean` build, SHA-256 + `provenance.json`, first-party `gh release create`, `--target $GITHUB_SHA` (`d762856`, `3ee9e17`, `507a04f`, PR #2) | YAML validated; `gh release create` confirmed in the file; gate unit-tested (`tests/unit/test_verify_release_version.py`) and executed locally (exit 0 for `0.1.0-beta.1` vs `0.1.0`, exit 1 for `1.0.0`). **Integrated** |
| 7 | Windows integration-test failures invisible (HIGH) | CI `Report integration output` step posts the captured log as a check-run; `Enforce integration result` still fails the job on failure (`366f5cf`, `14b768d`…) | Present at tip; `checks: write` permission is granted to CI for exactly this step. **Integrated** |
| 8 | Validator-rejected candidates logged as `SUPPRESSED`, conflating failure classes (this review cycle) | `SignalSuppressed.kind: "rejected" | "suppressed"`; publisher sets `rejected` on gate failure; app maps to `EVENT_REJECTED` vs `EVENT_SUPPRESSED` (`507a04f`) | Beta lifecycle test asserts the discriminator end-to-end. **Integrated** |
| 9 | Corrupt database surfaced as raw `sqlite3` error (this review cycle) | `Database._new_connection` wraps open/pragma failures in `DatabaseError` after closing the handle (`2bad6b1`) | Test: `test_corrupted_database_fails_loudly`. **Integrated** |
| 10 | Diagnostics bundle lacked the beta event log; sources unverifiable externally | `DiagnosticsCollector.export(..., repositories=...)` embeds connection events + beta rows grouped by `source`, never pooled (`2bad6b1`) | `SignalEventRepository.export_rows` flat export. Exercised in-process; live check pending Windows run. **Integrated** |

## 3. No original workflow functionality lost

`origin/main` contains exactly one tracked file (`README.md`, "Initial commit").
All four workflow files are therefore **new on this branch**, authored in
`88ef190`. Diffing tip against `88ef190`:

### `ci.yml`
Added: `tags: ["v*"]` trigger; `checks: write` (only for the check-run
reporter); workflow-YAML validation step; `--cov-report=xml`; Windows job
split into `Unit tests` → `Strategy and research tests` → `Integration tests`
(continue-on-error + log capture into a check-run + **enforcing** follow-up
step) → `GUI tests`.
Behavioural tightening: `mypy src || true` → `mypy src` (type errors now
fail). **No job or step removed**; Ubuntu coverage job intact; GUI step intact.

### `tests.yml`
Only change: artifact upload now uses `if-no-files-found: error`. Triggers,
research regression job and Windows packaging smoke job unchanged.

### `security.yml`
pip-audit now upgrades packaging tools, installs the project, emits a JSON
report artifact; still fails on findings (`pip-audit` non-zero exit). Secret
scan unchanged. **No scan removed.**

### `release.yml`
Original (`88ef190`) defects, previously fixed and retained at tip:
step-output mismatch (`outputs.version` now produced by the `version` step),
`sed` run on `pwsh` (removed; the build now *verifies* the package version
instead of mutating it), unpinned third-party `softprops/action-gh-release@v2`
replaced by first-party `gh release create`, artifact always-prerelease
replaced by explicit `0.*` → `--prerelease`, missing `if-no-files-found`,
`Compress-Archive`-only zip replaced by portable `python -m zipfile`,
provenance upgraded from a text stub to SHA-256 + size + commit + UTC
timestamp `provenance.json`, `--target $GITHUB_SHA` added so a manually
dispatched run tags exactly the vetted commit (`507a04f`).
**Retained from the original:** tag/`workflow_dispatch` triggers, Windows
build, tests, `validate_release.py` EXE validation, artifact upload, publish
job gating on the build job. The one intentional capability loss is the
in-place `__version__` source rewrite — deliberately removed because mutating
sources at release time breaks reproducibility; version consistency is now a
build-time gate.

### `concurrency` / `permissions` summary

| Workflow | Triggers | Permissions | Why |
|---|---|---|---|
| `ci.yml` | push (all branches + tags), PR → main | `contents: read`, `checks: write` | `checks: write` only for the failure check-run reporter |
| `security.yml` | push, PR → main, weekly cron | `contents: read` | artifact upload only |
| `tests.yml` | `workflow_dispatch`, weekly cron | `contents: read` | research regression + packaging smoke |
| `release.yml` | tags `v*.*.*`, `workflow_dispatch` | `contents: write` | `gh release create` |

No workflow runs with `id-token`, `actions: write`, `packages: write`,
`issues: write`, or `pull-requests: write`. Release/preview triggers are
never reachable from pull requests (tags and manual dispatch only), so fork
PRs cannot obtain write tokens. All actions are official first-party actions
pinned to major version tags (`checkout@v4`, `setup-python@v5`,
`upload-artifact@v4`, `download-artifact@v4`) — **not** SHA-pinned (known
MEDIUM audit item S-1; accepted for the beta phase, recorded in
`docs/FINAL_RELEASE_AUDIT.md`).

## 4. Code-path notes (reviewed, accepted, recorded)

- `signals/outcomes.py` reads `context._lock` (private) to snapshot ticks —
  same pattern used elsewhere in the codebase; encapsulating it would be
  cosmetic. No correctness issue.
- Live pre-compute reads the mutable `SymbolContext` at job time; the
  boundary-closing candle can therefore drift into history if a job starts
  late. This is **not** look-ahead (the data never precedes the boundary in
  time order) but it makes exact live history timing-dependent. Recorded as a
  residual MEDIUM (Q-3 in the audit); fix requires snapshotting the context
  at precompute start and is out of scope for this review.
- `mark_unresolved` overwrites the beta-log `reason` with a fixed string;
  informational only.
- `SignalRecord.created_at` defaults to naive `datetime.now()` in the dataclass
  (storage DTO); all production call sites pass explicit `signal_time`. Noted.
- `main.py --version` prints a literal `0.1.0` rather than `__version__`
  (LOW audit item, recorded).
- Live MT5 feed cannot be exercised here (no terminal, non-Windows); all
  live-market claims remain **unverified** until the Windows runbook passes.

## 5. Residual risks carried into the beta (unchanged from audit)

- No live MT5 session observed; subscription, reconnect and tick-freshness
  paths are fixture-verified only.
- Backtest over available history is far below the pre-registered research
  sample criteria; no edge or profitability claim is supportable.
- GUI rendering/DPI scaling unverified (headless sandbox; validated only on
  Windows CI for imports, not for appearance).
- Unused declared dependencies (`pandas`, `scipy`, `pyqtgraph`) — MEDIUM M-3,
  unresolved; either a runtime need is discovered or they should be dropped.
- Whole-hour server-offset assumption; zero-spread handling; walk-forward /
  calibration modules absent (`research/experiments.py`) though FR-8.1
  references them — MEDIUM, disclosed.

## 6. Verdict

**Engineering review: PASS — the PR is review-complete and mergeable, provided
the `507a04f` CI run finishes green.** This covers code correctness, fix
integration, workflow preservation and permissions only.

**This review does not and cannot authorise:**

- Merging without the user's explicit instruction (branch protection is not
  to be bypassed, and no merge is performed in this change);
- A production release (no tag may be cut; `release.yml` is untriggered);
- Any profitability, accuracy, or "ready for production" claim — for that,
  `docs/WINDOWS_BETA_VALIDATION.md` must be executed on a real Windows
  terminal with live MT5, and `docs/BETA_EXIT_CRITERIA.md` must be satisfied
  with written, independent sign-off;
- Pooling MT5 and synthetic results in any report.

**Recommendation:** merge PR #1 only after CI on `507a04f` is green and the
user has accepted (a) that the live market path is unvalidated and (b) that
the branch contains a complete controlled-beta harness, not a
production-verified system. The Windows runbook and beta exit criteria are
the next gates, in that order.
