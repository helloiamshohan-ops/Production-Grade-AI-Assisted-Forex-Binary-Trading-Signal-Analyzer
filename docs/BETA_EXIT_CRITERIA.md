# Beta Exit Criteria — Binary Bot 0.1.0 Controlled Beta

**Status of this document:** a gate, not a verdict. Nothing here declares the
software "production ready". It defines the evidence that must exist — and be
signed off by named humans — before anyone may *consider* moving from
controlled beta to production use. Until every applicable criterion below is
met and accepted in writing, Binary Bot remains a **controlled beta,
signal-only research tool**, and no profitability, accuracy, or readiness
claim may be made.

**How to read it.** Each criterion is measurable, names its evidence, and has
a verdict column to fill in during review (`PASS` / `FAIL` / `BLOCKED` /
`N/A` + reason). Four independent tracks exist; **all applicable tracks must
pass**. A pass in engineering does not compensate for a fail in strategy
validation.

**Sign-off roles** (fill in at review time):

- Engineering lead: ______________________
- Beta coordinator: ______________________
- Independent reviewer (no authorship of the code under review): ______________
- Risk/compliance acknowledgement (required before any real-money use): ______________

---

## Track A — Engineering validation

| # | Criterion | Evidence | Verdict |
|---|---|---|---|
| A1 | CI green on the release commit (lint, type-check, Ubuntu + Windows tests, packaging smoke, dependency audit, secret scan) | GitHub Actions run URLs archived in the release issue | |
| A2 | Zero CRITICAL and zero HIGH findings open in the current independent audit | `docs/FINAL_RELEASE_AUDIT.md` (or its successor), all HIGH items closed with fixes and regression tests | |
| A3 | All MEDIUM findings either fixed or explicitly waived with written justification | Audit § findings table, waiver notes attached | |
| A4 | `mypy src` clean; `ruff check src tests scripts` clean | CI log at the release commit | |
| A5 | Full test suite passes: unit, strategies, research, integration, GUI (Windows), including the five-pair monitoring and reconnect tests | CI Windows jobs; `pytest` output attached | |
| A6 | Deterministic research regression reproduces identical results (`scripts/run_fixture_regression.py`) | CI research job log | |
| A7 | No look-ahead / future-leak / repaint: expiry settlement uses first observable price at/after expiry; backtest and live agree on candle visibility | `research/expiry.py` + `research/backtester.py` audit; fixture regression diff | |
| A8 | Graceful shutdown and crash resilience: closing the app during monitoring never corrupts the database (WAL), and `PRAGMA integrity_check` passes on next startup | Windows validation log §9 | |
| A9 | Database recovery: backup verified by restore into a scratch file and integrity-checked (not production restore) | Backup/restore log, `diagnostics` artefacts | |
| A10 | No unbounded resource growth in a ≥ 60-minute five-pair soak (memory plateaus, CPU modest) | Task Manager / perf notes from Windows run | |

## Track B — Live MT5 integration validation

Executed per [WINDOWS_BETA_VALIDATION.md](WINDOWS_BETA_VALIDATION.md) on the
release build, on a real Windows machine with a broker login (demo preferred).

| # | Criterion | Evidence | Verdict |
|---|---|---|---|
| B1 | Environment diagnostic complete: all dependencies present, source `mt5`, five symbols resolved | `--diagnose` output attached | |
| B2 | Terminal detection and path configuration work (auto-detect and explicit `terminal64.exe`) | Windows validation §4 checklist | |
| B3 | All five pairs mapped to broker symbols and **subscribed** for tick streaming (5/5) | Symbol mapping screenshot; log lines; diagnostics bundle | |
| B4 | Live ticks fresh: bid received at least every 10 s during liquid hours on all five pairs | Windows validation §6 sheet | |
| B5 | M1 synchronisation: no signal published before its candle boundary across the observation window; boundary confirmation is tick-driven; misses are suppressed with reasons | Windows validation §7 log slice | |
| B6 | Publication latency recorded per signal; ≥ 90% of published signals in the window within the 8 s budget, or flagged `late` honestly | History page + `signal_events.publication_latency_ms` distribution | |
| B7 | Interruption handling: disconnect detected, backoff reconnection, automatic re-subscription and re-warm on recovery — no app restart | Windows validation §8 transitions log | |
| B8 | Restart persistence: history/performance/beta events survive an app restart; no duplicate `(pair, candle_id)` after restart | Windows validation §9 | |
| B9 | GUI responsive; passes at 100% / 125% / 150% display scaling; no clipped or unreachable controls | Windows validation §10 screenshots | |
| B10 | Diagnostics bundle + performance report exported and attached; logs readable; no credentials present anywhere in artefacts | Artefacts attached to the beta issue | |

## Track C — Strategy performance validation

Everything in this track is computed from `signal_events` with
`--source mt5` **only**. Synthetic and fixture results are structurally
excluded by the report tool. No claim in this track may be made on fewer than
the stated samples, and none of it constitutes investment advice.

Measurement rules (fixed):

- Win rate = wins / (wins + losses); ties are excluded from the denominator.
- Uncertainty is reported as the Wilson 95% interval, always paired with the
  sample size.
- Break-even win rate = 1 / (1 + payout) at the **actual available payout**
  (0.80 default → 0.5556). State the payout used; do not mix payouts.
- EV per unit = win_rate × payout − (1 − win_rate). Report it; do not round
  it away.
- Slices (pair / strategy / regime) are reported over the same pool; a slice
  below the stated minimum sample is reported as *insufficient data*, never
  as a rate.
- Pending/unresolved signals are reported separately and never counted as
  wins, losses, or ties.

| # | Criterion | Threshold (proposed, to be ratified at sign-off) | Evidence | Verdict |
|---|---|---|---|---|
| C1 | Minimum resolved sample for the overall call on the strategy set | ≥ 300 `mt5`-source resolved events, spanning ≥ 10 trading days | `performance_report.py --source mt5` output | |
| C2 | Per-slice minimum before interpreting any pair/strategy/regime slice | ≥ 50 resolved events per slice, else "insufficient data" | Same report | |
| C3 | Overall win rate reported with Wilson 95% CI; CI and sample size published together | Reported, not thresholded (a CI is information, not a pass/fail) | Report attached | |
| C4 | No slice (pair/strategy/regime) shows a Wilson CI entirely **below** break-even without being flagged for retirement/disablement | Flagging mandatory; remediation is disable or re-price, never re-tune on the test pool | Report + review note | |
| C5 | Outcome resolution rate | ≥ 90% of published signals resolvable to a first observable post-expiry tick; the rest stay `UNRESOLVED`, never guessed | `signal_events` export | |
| C6 | Publication quality | ≥ 90% of published signals `validity = valid` (within the 8 s budget); late rate and latency distribution reported | `signal_events` | |
| C7 | Regime coverage: results span at least two market regimes (e.g. trending and ranging) with both slices above C2 | Or the missing regime is documented and the strategies are labelled regime-specific | Report by_regime | |
| C8 | Calibration honesty: any probability/confidence shown in the UI is derived only out-of-sample; raw strength is never presented as a probability | Code review of calibration path; UI copy review | Review note | |
| C9 | No curve-fitting during the beta: strategy parameters frozen from the audited build; any post-beta change invalidates C1–C7 and restarts the clock | Config/commit hash recorded at beta start; diff at review | Audit + git log | |
| C10 | Backtest–live coherence: live outcome rates are directionally consistent (not identical) with the audited backtest on the same regimes; large divergence is investigated, not explained away | Backtest report vs live report side by side | Review note | |

**What this track deliberately does not contain:** a "win rate above X%" or
"profitable strategy" requirement. No such threshold is imposed because binary
options economics are payout-dependent and sample-sensitive; imposing one
would manufacture a claim the data cannot support. The track requires honest
measurement, adequate samples, frozen parameters, and a written judgement —
plus, for anything involving real money, independent risk sign-off.

## Track D — External binary-platform compatibility (informational)

Binary Bot emits no orders and touches no external platform. This track exists
because users often assume the MT5 price is the price their binary platform
settles on. It almost never is.

| # | Criterion | Evidence | Verdict |
|---|---|---|---|
| D1 | Documented, tested assumption about settlement price: beta report uses MT5 bid/first-observable post-expiry tick; the binary platform's actual settlement price is **not** observed by the app | BETA_EXIT_CRITERIA review note; user docs | |
| D2 | Known differences listed where measurable (payout %, expiry exact timing, price feed, quote precision, tie/refund rules) | Compatibility matrix filled by the tester at sign-off | |
| D3 | No claim that MT5-derived results transfer to the external platform | README/RELEASE_NOTES wording review | |
| D4 | If any real-money use is contemplated, an explicit written acceptance of payout/expiry/settlement mismatch risk is obtained first — signal-only status unchanged | Signed risk acknowledgement | |

---

## Global gates (in addition to the tracks)

| # | Gate | Evidence | Verdict |
|---|---|---|---|
| G1 | Branch protection on `main` untouched; merge happened via the reviewed PR; no direct pushes during the beta | PR #1 timeline, branch rules | |
| G2 | No production release published; version remains 0.1.0; tag does not exist | Release list; `git tag` | |
| G3 | Licensing/notices accurate; no paid dependencies introduced | `pyproject.toml`, SBOM/lock review | |
| G4 | Security posture acceptable: dependency audit and secret scan green; no credentials in repo or artefacts; MT5 read-only surface intact | Security workflow runs at release commit | |
| G5 | Documentation current: this file, WINDOWS_BETA_VALIDATION, FINAL_RELEASE_AUDIT, README status block, CHANGELOG updated | Docs review | |
| G6 | Known limitations disclosed in release notes; no guaranteed-profit or accuracy language anywhere user-facing | Release notes diff | |
| G7 | Rollback path documented: how to uninstall, restore the pre-beta database backup, and report an issue | INSTALLATION/TROUBLESHOOTING links | |

---

## Decision procedure

1. **Evidence collection.** Fill every verdict cell above. `N/A` requires a
   written reason. Missing evidence is `BLOCKED`, not `PASS`.
2. **Review.** The independent reviewer re-checks a sample of the evidence
   (at least one CI run, one diagnostics bundle, one performance report, the
   audit document) rather than trusting the coordinator's summary.
3. **Outcome options** (exactly one, recorded in the beta issue):
   - **Stay on controlled beta** — any track has a `FAIL` or `BLOCKED`.
   - **Extend the beta** — sample size (C1/C2) not yet met; define the next
     observation window and stop date.
   - **Conditional consideration of production** — all tracks `PASS` or `N/A`
     with reasons, global gates green, sign-offs obtained. This decision only
     opens a *consideration*; it authorises no claim, no marketing, and no
     real-money trading by itself.
   - **Fix and restart** — a defect found invalidates prior evidence; after
     the fix, affected tracks re-run from scratch.
4. **Record the decision** in the beta tracking issue with dates, signatories,
   and the exact commit hash reviewed.
5. **Communication.** Report the outcome honestly in README/CHANGELOG: either
   "controlled beta continues (reason)" or "conditions for production
   consideration met on <date> for commit <sha>; real-money use still requires
   payout/expiry acceptance".

## Automatic disqualifiers (any one voids a production decision)

- A look-ahead, repaint, or future-leak defect found anywhere in the signal
  path, unfixed.
- A signal published from non-MT5 data labelled as real, or synthetic rows
  pooled with live rows in any report.
- An order/trade/position code path discovered in the app, the EXE, or a
  dependency (read-only surface broken).
- Fabricated or hardcoded performance numbers on any user-facing surface.
- Branch protection bypassed, or a hidden/force-pushed release commit.
- Any claim (in docs, README, release notes, marketing) of guaranteed profit,
  accuracy, or risk-free returns.

## Rollback criteria during the beta itself

Stop the beta immediately and revert to a safe state (close the app; no
further signals) if any of these is observed: crash on start; database
corruption; signals published while disconnected or before their boundary;
systematic wrong-pair data; or any evidence of the automatic disqualifiers.
Report, don't patch silently.

---

*This document is intentionally conservative. Passing every criterion here
means the evidence supports a serious, human-owned discussion about production
— nothing more. Binary Bot remains signal-only; trading risk remains entirely
the user's; no forecast of profit or accuracy is made or implied.*
