# Direct Engineering Review — Binary Bot

**Review date:** 2026-12-08  
**Reviewed PR:** #3 — MT5 live timestamp validation  
**Reviewed PR head at review start:** `c767bafa530298902d97d898b0a41151d037aa87`  
**Review branch:** `fix/per-pair-strategy-monitor` (stacked on the PR #3 head)  
**Scope:** repository state, live-validation report, regime research report, regime classifier, five strategy implementations, strategy manager, GUI monitoring, signal generator/validator, expiry and backtest code.

## Executive decision

- PR #3 remains open and unmerged.
- No tag or release was created by this review.
- The production regime classifier and all signal thresholds remain unchanged.
- Four additional implementation issues were found and addressed on the review branch:
  1. Strategy Monitor was presenting an arbitrary first-symbol result as the result for each strategy.
  2. Strategy-specific parameter dictionaries were applied by mutating one shared StrategyContext, permitting parameter leakage from one strategy evaluation into the next.
3. Historical broker-DST season selection compared the UTC clock hour against broker wall-clock transition hours, creating one-hour misclassification windows around spring/autumn transitions.
4. The backtester omitted historical ticks from StrategyContext and called the regime classifier without the live spread input, so its stated live-decision parity missed the spread/ATR suitability gate.
- CI and Windows GUI validation for this follow-up branch are pending. No production merge or beta.2 release is authorized by this report.

## Finding 1 — Strategy Monitor conflated symbol results

**Severity:** HIGH (diagnostic correctness)  
**Location:** `src/binary_bot/gui/pages/strategies_page.py`

The old page iterated over `snapshot["symbols"]`, copied the first available result for a strategy, and immediately `break`-ed. A single row labelled only by strategy could therefore display EURUSD's result while the other four pairs had different regimes, samples, directions, or abstention reasons. The aggregation was not labelled with the source pair.

This is materially misleading in a five-pair monitor and makes it difficult to diagnose why a particular symbol did not prepare a candidate.

**Correction on this branch:**
- Added a Qt-independent row builder in `src/binary_bot/gui/strategy_monitor.py`.
- The Strategy Monitor now emits one row for each (symbol, strategy) pair.
- Rows distinguish `PASS`, `ABSTAIN`, and `PENDING`.
- A pending pair uses its own `missing_reason` / candle count; it never borrows another pair's result.
- The selected row displays its complete reason in the selectable details panel; the reason is also in the cell tooltip.
- The Enabled column is informational text; strategy toggles remain in Settings, where the existing Save settings action persists them.

**Tests added:**
- Pure unit tests prove pair-specific PASS/ABSTAIN/PENDING attribution.
- A Windows-capable Qt test proves 2 symbols render as 10 separate rows and selected-row details refer to the right pair.

## Finding 2 — Strategy parameters could leak between engines

**Severity:** MEDIUM (configuration isolation)  
**Location:** `src/binary_bot/strategies/strategy_manager.py`

The old evaluation loop merged each strategy's parameters into `context.params` in place. The same StrategyContext instance was then passed to subsequent strategies. A key supplied for one strategy could remain visible to a later strategy that did not configure that key, silently overriding that later strategy's own default.

**Correction on this branch:**
- Each strategy now receives a shallow dataclass replacement with an independently constructed parameter mapping.
- The market data arrays/lists and point-in-time cutoff remain the same immutable-by-contract inputs.
- The caller's StrategyContext is not mutated.

**Test added:**
- Three probe strategies with overlapping and unique parameter names verify that each sees only base parameters plus its own configured overrides.

## Finding 3 — Historical DST season anchor mixed UTC and broker wall time

**Severity:** MEDIUM (historical timestamp integrity at DST boundaries)  
**Location:** `src/binary_bot/utils/dst_history.py`

The connector supplies an aware UTC `now` to the history converter. The old implementation passed that instant to `_is_summer_day`, which interprets its argument as a broker wall-clock label. This mixes two time domains and can derive the wrong winter offset near the DST switch. For example, a U.S. Eastern broker at 06:30 UTC on the spring transition Sunday is still on UTC−5 until 07:00 UTC, but comparing the UTC hour (`06`) to the broker's 02:00 wall-clock rule incorrectly identifies summer time. A wrong winter offset then shifts historical rows in the other seasonal segment by one hour.

**Correction on this branch:**
- Current season is now derived from UTC transition instants (EU: 01:00 UTC; U.S. Eastern: 07:00 UTC spring, 06:00 UTC autumn).
- Individual historical rows are still classified from their broker wall-clock labels, using the derived winter offset.
- If no `now` is supplied, the converter estimates a UTC anchor by subtracting the trusted current offset from the newest broker-wall epoch.

**Tests added:** EU spring boundary and U.S. spring/autumn boundaries explicitly check pre/post-transition UTC instants.

## Finding 4 — Backtests skipped live spread gating and point-in-time tick context

**Severity:** HIGH (backtest/live parity)  
**Location:** `src/binary_bot/research/backtester.py`

The backtester accepted a tick history for expiry settlement but passed an empty tick list into every StrategyContext and called `regime_from_candles()` without the last observable spread. It also assigned a fixed 0.95/0.7 data-quality proxy even when historical ticks were supplied. The live StrategyManager uses the latest tick's spread and the feed's point-in-time quality assessment. As a result, tick-backed historical evaluations could omit live spread/ATR and data-quality gates and report candidate/outcome behavior from a different decision path.

**Correction on this branch:**
- Filter supplied ticks to the requested symbol, sort once, then use `bisect_right` at each decision cutoff to obtain only ticks observable at that cutoff.
- Apply the live tick validator before selecting the spread and passing the latest 2,000 valid visible ticks to StrategyContext.
- When ticks are supplied, calculate `DataQuality` at the historical cutoff using the same tick age, candle age, and minimum-history rules as the live feed; pass its score to candidate validation.
- Future ticks remain available to expiry settlement only; they cannot leak into the signal decision.
- When no ticks are supplied, the backtester keeps its candle-count quality proxy and OHLC expiry approximation. That research mode is explicitly documented as **not** exact live-feed parity.

**Test added:** supplies one tick exactly at the cutoff, another 30 seconds later, and a same-time tick for a different symbol; verifies that only the requested symbol's cutoff-visible tick and spread are used, the later/foreign ticks are excluded, the invalid tick is discarded, and the same minimum-history quality penalty is applied.

## Strategy abstention and regime calibration

The five strategy implementations explicitly reject `volatility_contraction`. That behavior is consistent with the current documented design; it is not appropriate to manufacture a candidate or lower strategy thresholds just to generate a signal.

The current production classifier uses fixed ATR and Bollinger-width thresholds. The research report compares alternatives on deterministic synthetic datasets only. Its headline metrics (including the 89.2% strategy-eligibility proxy for ATR-primary) are **not evidence of real-market predictive performance** and do not justify a production classifier change.

**Decision:** retain the baseline classifier until an equivalent causal comparison is run on real exported MT5 M1 history and then observed prospectively. Do not use eligibility percentage as an optimization target. Eligibility is not signal quality, expectancy, or a win probability.

## Live MT5 evidence available from the user

The screenshots supplied in the conversation show:
- MT5 status connected and health OK.
- Five configured pairs with non-empty, changing prices.
- Data-quality labels showing 100%.
- Offset mode reported as `server-clock (tick-detection(future-tick))`, offset +2.0 h.
- Last tick (UTC) populated in the later screenshot.
- All five pair regimes labelled `volatility_contraction`.
- Strategy Monitor showing all five engines abstaining.

This is useful live evidence, but the screenshots do not contain the raw `tick_diag` lines needed to independently calculate raw epoch minus PC UTC time. The +2.0 h offset is plausible and consistent with the detector source, but must still be cross-checked against raw tick epochs before timestamp sign-off.

The user's supplied suppression log lines show a per-pair, per-minute `no candidate prepared` event. This is consistent with five strategy abstentions under the currently configured contraction regime. It does not, by itself, identify each strategy's detailed reason; the per-pair Strategy Monitor correction addresses that diagnostic ambiguity.

## Other reviewed logic

- The spread/ATR gate compares percentages on the same price basis; the threshold was not changed in this review.
- Strategy suitability lists are explicit in each strategy implementation.
- The signal generator and validator retain their consensus and quality gates.
- Tick expiry settlement uses the first valid tick at or after expiry; OHLC next-open remains an approximation when ticks are unavailable.
- No strategy thresholds, regime boundaries, consensus requirements, timestamp validation tolerances, or publication gates were changed in this review.
- The signal-only requirement remains mandatory.

## Verification status

At the time this report was created:
- The follow-up unit and GUI regression tests have been added, including DST transition-boundary and point-in-time backtest spread regressions.
- GitHub Actions CI for the follow-up branch has not yet completed.
- Windows visual/DPI testing of the new per-pair 25-row Strategy Monitor is pending.
- No live-market profitability or accuracy claim is supported.

## Required next gates

1. Green CI on the follow-up branch (Ubuntu + Windows, Ruff, mypy, dependency and secret checks).
2. Windows GUI verification that all five pairs each have five strategy rows, reasons are selectable, and no table clipping occurs.
3. Confirm raw `tick_diag` values on the user's terminal: stable offset across all five symbols, accepted ticks, sane tick age, no unexplained future-timestamp rejections.
4. Preserve the baseline classifier until real MT5 historical and prospective validation support any recalibration.
5. Only after these gates should the stacked code be incorporated into PR #3 and separately reviewed for merge. Beta.2 remains a distinct, later release decision.
