# Strategy Abstention & Timestamp Diagnostics Audit

**Date:** 2026-12-07 · **Branch:** `arena/51acc438-production-grade-ai-assisted-f` (descendant of the audited `798d60d`) · **Status:** fixes applied, tests green; **no release, no tag, PR #3 untouched**

## 1. Executive summary

On the rebuilt temporary validation build, MT5 connected cleanly (live prices, 100% data
quality, M1 candles updating, no future-timestamp rejections) and yet **every one of the
five strategies abstained on every candle with the same reason — “regime unsuitable” —
and the publication log showed repeated `signal_suppressed … no candidate prepared`.

Root cause is a single defect in the market-regime classifier
(`src/binary_bot/indicators/volatility.py`, `classify_regime` / `regime_from_candles`):
the spread gate compared quantities in **different units** and forced
`regime = "unsuitable"` on essentially every live candle of every FX pair. Because the
regime gate is shared by all five strategies, one defect silenced the entire engine.
The suppression surfaced at the publication stage as `no candidate prepared`, which made
it look like five independent strategy failures plus a publication bug. They were neither.

A second, independent defect left the MT5 page showing a **blank “Last tick (UTC)”** and a
stale **“Server UTC offset +0.0h”**: the page renders the application’s cached connection
snapshot, which was captured once at startup and never refreshed while the feed was live.

Both are fixed and covered by deterministic regression tests (§8). No validation threshold,
consensus rule, regime boundary, or candidate-preparation gate was weakened to produce
signals. Objective remained: *reliable, explainable* signal generation, not signal count.

## 2. Expected vs defective behaviour

| Behaviour | Expected | Defective (observed) |
|---|---|---|
| Regime classification | ATR-ratio / Bollinger / ADX logic decides; spread gate only when **spread cost exceeds a like-unit ATR** | Spread (percent of price) divided by ATR (price) inflated the ratio ~100×, so `spread_ratio > 0.5` held for ~every candle → `unsuitable` |
| Strategy abstention | Per-strategy abstention with its own reason (ADX, RSI, no levels, insufficient samples, …) | All five strategies hit the shared regime gate first and returned identical NEUTRAL results; strength 0.0, `passed=False` |
| Consensus / preparation | Conflict resolver sees real directional candidates when strategies emit them | Resolver received zero candidates → `SELECT_CANDIDATE: no directional candidates` → generator returned `None` |
| Publication | Candidate either published or rejected with a specific reason | `SignalPublisher` received `candidate=None` → suppressed with `no candidate prepared` |
| Last tick (UTC) display | Refreshes while live (probe every poll) | Blank/frozen: application cached the one-shot startup `ConnectionState`; `ConnectionChanged` is only published on *transitions*, never while healthy |
| Server UTC offset display | Shows the empirically detected mode/offset | Stale `+0.0h` (pre-detection seed or genuine native UTC — indistinguishable from the GUI; see §5) |

## 3. Answers to the brief

**Why did all five strategies abstain?** One shared gate, one defect. The regime classifier
forced `unsuitable` on every candle (spread-gate unit mismatch, §4). All five strategies
support only directional regimes, none supports `unsuitable`, so every strategy returned
the regime-gate neutral.

**Why did diagnostics show `signal_suppressed … no candidate prepared`?** That string is
emitted by `SignalPublisher.publish()` when `candidate is None`
(`signals/publisher.py`, candidate-null branch) and by `SignalValidator.validate()` as the
fallback reason. With every strategy NEUTRAL, the conflict resolver had no directional
candidates, so `SignalGenerator.generate()` returned `None`, so suppression fired. **The
publication stage was not broken; it was truthfully reporting that no candidate arrived.**
The actionable root cause was upstream (classifier), now fixed.

**Is `unsuitable` being applied correctly?** No — it was applied unconditionally due to the
defect. `unsuitable` remains correct in two cases: (a) genuinely cost-dominated markets
(spread > 50% of like-unit ATR), and (b) fewer than 30 completed candles (returns
`unsuitable` with `insufficient candles`). Both are intentional.

**Was a single classifier output suppressing otherwise valid strategies?** Yes — the
spread-gate output. Verified by code inspection and by a deterministic failing→passing
test pair (§8, `test_spread_gate_*`). `StrategyContext.regime` carries one regime string to
all five strategies by design; that design is sound **provided the classifier is correct**.
The classifier is now correct; the shared gate stays (documented, §6), including the
independent validator backstop for `abnormal`/`unsuitable`.

**Software/config defect or expected market behaviour?** Defect (classifier units), plus a
display-path defect (stale connection snapshot). Expected market behaviour would abstain
*some* strategies *some* of the time with *different* reasons; five identical reasons on
every sample is not plausible market behaviour.

## 4. Task 3 — regime classifier review (`indicators/volatility.py`)

Reviewed: ATR-ratio gates, Bollinger-width gates, ADX-based trending/range logic, minimum
sample size, forced-`unsuitable` paths, transition behaviour.

| Rule | Behaviour | Assessment |
|---|---|---|
| `len(candles) < 30` | `unsuitable` (`insufficient candles`) | OK — hard floor, unchanged |
| ATR ratio ≥ 1.5 | `abnormal` | OK, unchanged |
| ATR ratio ≥ 1.2 | `volatility_expansion` | OK, unchanged |
| ATR ratio ≤ 0.6 | `volatility_contraction` | OK, unchanged |
| BB width gates (expansion/contraction) | as coded | OK, unchanged |
| ADX ≥ 25 | overrides `ranging`/`volatility_expansion` → `trending` | OK, unchanged |
| **Spread gate** | **was:** `spread_percent / atr_value > 0.5` → `unsuitable` | **DEFECT — fixed (below)** |

**The defect.** `regime_from_candles` computed `spread_percent = spread / close * 100`
(percent of price) but compared it with `atr_value` (price). For EURUSD at 1.1000 with a
1-pip spread (`spread_percent ≈ 0.0091`) and M1 ATR ≈ 0.0015 the old ratio was ≈ 6.1
(> 0.5) — `unsuitable` every candle. For pairs with wider ATR ratios it was still ≥ 1.
Result: a configuration would *never* produce a directional regime.

**The fix.** `classify_regime` now accepts `atr_percent` (percent of price). The gate is
`spread_percent / atr_percent > 0.5`, both sides in percent of price. `regime_from_candles`
computes `atr_percent = atr_value / close * 100` and passes it through. The `0.5` threshold
is **unchanged** — only the units were corrected. For the example above the ratio is now
≈ 0.067 and the gate stays silent; it still fires when spread genuinely exceeds half of ATR
(cost-dominated, legitimately untradeable for direction). If `atr_percent` is unavailable
(legacy callers) the gate is skipped rather than mis-fired.

**Unchanged gates:** abnormal/expansion/contraction boundaries, BB-width gates, ADX 25,
30-candle floor. Nothing was loosened.

**Transition stability (reported, not changed).** The regime is re-derived from the last
≤500 closed candles on every evaluation with no hysteresis or minimum-regime-dwell. Near a
boundary (e.g. ATR ratio ≈ 0.6 / 1.2) the label may flip between adjacent candles, flipping
all strategies between eligible and abstain. This is a real limitation, documented in §9 as
a recommendation; changing it alters strategy eligibility and was therefore **not** done in
this fix.

**Single-classifier suppression.** The validator independently rejects candidates when
`regime in {abnormal, unsuitable}` — that backstop is retained and is correct. What was
*incorrect* was the classifier itself producing `unsuitable` spuriously; that path is fixed
and pinned by tests (§8).

## 5. Task 1 — timestamp diagnostics (Last tick UTC blank; Offset +0.0h)

**Detection machinery (context, unchanged).** `MT5Connector.get_tick` normalises tick
epochs to UTC via `_offset_hours_for()`: empirical detection from live ticks/rates (a future
aligned skew implies a broker server-clock; otherwise native UTC), quarter-hour alignment,
>1h jump rejection (broker re-anchoring is *not* silently re-based), DST re-anchoring on
recheck, and an explicit config pin (`mt5.server_utc_offset_hours`). This logic is sound and
was already covered by the `798d60d` audit. Accepted ticks flow to `SymbolContext` with
`tick_diag` log lines recording `raw_time`, `raw_time_msc`, `time_mode`, `offset_h`,
`interpreted_utc`, `future_diff_ms`, and the accept/reject result.

**Why “Last tick (UTC)” was blank.** The MT5 page renders `snapshot["connection"]`, which
comes from `application._connection`. That object is assigned (i) once in `start()` from the
connect-time `connection_state()` probe and (ii) on every `ConnectionChanged` event — which
`ReconnectManager` only publishes on *loss/recovery transitions*, never while healthy.
So on a healthy connection the page displayed the startup probe forever. If the startup
probe found no tick (symbols not yet subscribed / market closed / tick unavailable at that
instant), `last_tick_time` was `None` → blank. The same is true of the offset: a stale seed.
**Live ticks were flowing all along; only the diagnostic display was frozen.**

**Why “+0.0h” cannot be trusted at face value.** `+0.0h` is the pre-detection seed of
`_server_offset_hours`; unless/until the connector actually detected a broker offset (and
logged it), it simply means “not yet detected / assumed UTC”. It is *not* evidence that
MetaQuotes-Demo runs a native-UTC clock. Independent measurements (MetaQuotes-Demo build
6259) have in the past shown server epochs ≈ PC UTC + 3h; other builds report native UTC.
**Whether this broker/terminal is native UTC or server-clock +3h must be read from the
`tick_diag` log lines (`offset_h`, `time_mode`, `future_diff_ms`) and from the new
“Offset mode / source” row introduced in this audit — never from the bare `+0.0h` label.**
If `future_diff_ms` is consistently ≈ +10,800,000 ms, the broker is server-clock +3h and the
connector will have switched to `server-clock` mode within the first tick batch (and logged
`Detected MT5 broker server clock…`). If |diff| is small, native UTC is real.

**Fixes applied.**
1. `ReconnectManager` accepts `on_live_state: Callable[[ConnectionState], None]` and invokes
   it on every live poll with the freshly probed state (the connector’s `connection_state()`
   probes `get_tick`, so `last_tick_time` advances and `server_timezone_offset_hours`,
   `time_mode`, `offset_source` are current). No events are published; healthy-feed
   supervision is unchanged. Callback failures are logged and swallowed.
2. `Application` passes `_on_live_connection` which replaces the cached
   `application._connection` (under the application lock, only while running). The GUI MT5
   page therefore refreshes Last tick (UTC), Server UTC offset, and the new **Offset mode /
   source** row every poll (~5 s).
3. `ConnectionState` gained additive `time_mode` and `offset_source` fields; the MT5 page
   now displays them (`Offset mode / source: server-clock (tick-detection(future-tick))`,
   `native-utc (unresolved)`, `server-clock (config)`). Distinguishes *why* `+0.0h` shows.

**Verification status.** Unit/wiring tests green (§8). **Live verification on the real
MetaQuotes-Demo terminal requires the Windows validation build** and is the user’s next
step (§10). This audit does not claim the broker is UTC; it makes the display honest and
fresh.

## 6. Task 4 — candidate pipeline trace and stage responsibility

Pipeline: **Market data → Candle builder → Regime classifier → Strategy evaluation →
Candidate preparation (SignalGenerator) → Conflict resolution → Signal validation →
Publication (SignalPublisher)**

| Stage | Behaviour before fix | Status |
|---|---|---|
| Market data / ticks | Flowing; quality 100%; future-timestamp validation passing | OK |
| Candle builder | Candles completing normally | OK |
| **Regime classifier** | **Forced `unsuitable` every candle (spread-gate unit defect)** | **ROOT CAUSE — FIXED** |
| Strategy evaluation (×5) | All NEUTRAL via shared regime gate; 0 candidates; reasons logged per strategy | Defect removed at source; per-strategy diagnostics made precise (§7) |
| Conflict resolution | “no directional candidates” (correct behaviour given zero candidates) | OK, unchanged |
| Candidate preparation | Returned `None` | OK, unchanged |
| Signal validation | Not reached (candidate None) | OK, unchanged |
| Publication | Logged `signal_suppressed … no candidate prepared` — truthful report of upstream emptiness | OK, unchanged; reason string now reaches diagnostics with full upstream context |

**Exact stage responsible:** the regime classifier (spread gate). Publication was the
messenger. **No signal thresholds, consensus rules, or validation gates were changed,
removed, or weakened; no candidates are manufactured; no CALL/PUT outcomes are forced.**

## 7. Task 5 & 2 — strategy-by-strategy findings and diagnostics

All five strategies: evaluated per closed candle from `StrategyManager.evaluate_symbol`
(≥30 candles required, results cached per `(symbol, candle_id)`, `StrategyEvaluated` events
published per strategy, candidates = `passed` non-NEUTRAL results). Minimum sample for
publication remains `MIN_HISTORY_CANDLES = 240` in the validator.

Common change: `StrategyContext` carries `regime_reasons` (the classifier’s own reasons);
every strategy’s regime-gate abstention now reports **which** classifier evidence
disqualified the candle and **which** regimes the strategy supports
(`regime unsuitable for <name> (requires …; classifier: …)`). This flows verbatim into the
GUI Strategy Monitor “Latest reason” column and the logs (via `StrategyEvaluated`), and is
also stored in `symbol_context.strategy_results`.

| Strategy | Min candles | Supported regimes | Abstention conditions (after fix) | Live behaviour before fix |
|---|---|---|---|---|
| Momentum | 60 | trending, volatility_expansion | regime gate; ADX < 18; RSI ≥ 78 / ≤ 22; no bullish/bearish alignment | regime gate, every sample, 241+ |
| Structure | 60 | trending, volatility_expansion, ranging | regime gate; no confirmed swings; no structure break | regime gate, every sample |
| Volatility | 60 | volatility_expansion, trending | regime gate; ATR ratio < 1.05 (no expansion); no breakout confirmation | regime gate, every sample |
| Liquidity | 80 | trending, ranging, volatility_expansion | regime gate; no key levels identified; level not rejected/sweep absent | regime gate, every sample |
| Statistical | 80 | trending, ranging, volatility_expansion | regime gate; sample < min_samples; CI/threshold gates | regime gate, every sample |

Warm-up path now explicit: `evaluate_symbol` with <30 candles returns `[]`, logs an info
line, and sets `symbol_context.missing_reason = "insufficient candles: N/30"` (surfaced in
the pair card) instead of failing silently.

Diagnostics now available:
- Per strategy, per candle: reason incl. classifier evidence (`StrategyEvaluated.reason`).
- GUI MT5 page: Last tick (UTC), Server UTC offset, **Offset mode / source** (new).
- GUI Strategy Monitor: unchanged rendering, now fed precise reasons.
- Diagnostics log: `tick_diag` lines with raw/interpreted epochs, offset, mode, and
  accept/reject result; publisher suppression reasons include the triggering stage.
- Disconnection/loss path unchanged (publishes `ConnectionChanged` with full state).

## 8. Task 6 — regression tests & evidence

New file: `tests/unit/test_strategy_abstention.py` — 36 deterministic tests, no forced
CALL/PUT outcomes, no threshold changes:

- Spread gate unit-consistency: EURUSD-like spread vs ATR passes; like-unit huge spread
  still forces `unsuitable` with a spread reason; `regime_from_candles` end-to-end.
- Per strategy (×5), uniformly parametrized: supported regimes (`trending`,
  `volatility_expansion`) must **not** blame the regime gate; unsupported regimes
  (`unsuitable`, `volatility_contraction` — unsupported by every strategy) must yield
  NEUTRAL/strength 0 with the precise reason incl. strategy name and classifier detail;
  insufficient warm-up (10 candles) → NEUTRAL `insufficient candles`; manager warm-up
  shortfall → `[]` + `missing_reason` set.
- Manager end-to-end: huge spread → context regime `unsuitable`; all five results quote
  the spread classifier reason (classifier reasons propagate into strategy diagnostics).
- Candidate preparation: generator returns `None` when all results neutral; assembles a
  valid candidate from aligned synthetic results (assembly behaviour, not market outcome);
  validator rejects a candidate in `unsuitable` regime.
- Suppression: publisher with `candidate=None` records `SignalSuppressed(reason="no candidate prepared")`.
- Timestamp diagnostics: `ReconnectManager.step()` invokes `on_live_state` with the live
  `ConnectionState` (last_tick + offset + time_mode + offset_source verified);
  `Application._on_live_connection` replaces the cached connection in `app.snapshot()`.

**Result (local, Python 3.11):** full suite — **302 tests collected, 300 passed,
2 skipped** (GUI import and Windows-MT5 integration skips, pre-existing). New module:
36/36 passed. `ruff check` clean; `mypy` clean on all touched modules. **CI on the pushed
branch must confirm the same.**

## 9. Residual risks / open items (not fixed, not hidden)

1. **Regime transition stability** — no hysteresis/dwell; regime can flap near boundaries.
   Recommendation (future, behaviour-changing): short dwell or dual-threshold band.
2. **Spread gate design** — compares M1 tick spread against M1 ATR; on very quiet M1
   candles a broker spread may legitimately dominate and still suppress direction. This is
   intended cost-awareness, now unit-correct; the 0.5 factor is a research-tunable constant.
3. **Windows validation pending** — all fixes are unit/wiring-verified only. The live MT5
   page, real broker clock mode (native UTC vs +3h) and end-to-end signal path on
   MetaQuotes-Demo must be re-validated with a new temporary build (§10).
4. **`server_utc_offset_hours` semantics** — `+0.0h` shown before detection is now labelled
   with its source; it must still not be read as “broker is native UTC”.
5. **`missing_reason` overloading** — set by readers/feed and now also by the warm-up
   shortfall path; it is a diagnostic string, not control flow.

## 10. Required next steps (user decisions)

1. To see these fixes on Windows: rebuild the temporary validation artifact from the new
   branch head (same process as Phase A: build → artifact upload → SHA-256). **No tag, no
   release, PR #3 stays open and unmerged, v0.1.0-beta.1 untouched, beta.2 not published.**
2. On rerun, collect: `tick_diag` lines (`time_mode`, `offset_h`, `future_diff_ms`), the
   MT5 page “Offset mode / source” row, Strategy Monitor reasons, and whether directional
   candidates begin to appear *when strategies’ own documented conditions are met*.
3. Await explicit review/approval before merging PR #3 or any release.

## 11. Files changed

- `src/binary_bot/indicators/volatility.py` — spread gate unit fix (`atr_percent`), precise reason text.
- `src/binary_bot/strategies/base.py` — `StrategyContext.regime_reasons`; `regime_unsuitable_reason()`.
- `src/binary_bot/strategies/{momentum,structure,volatility,liquidity,statistical}_strategy.py` — precise abstain reason.
- `src/binary_bot/strategies/strategy_manager.py` — propagate classifier reasons; warm-up shortfall log + `missing_reason`.
- `src/binary_bot/data/reconnect.py` — `on_live_state` callback on live polls.
- `src/binary_bot/data/types.py` — `ConnectionState.time_mode`, `offset_source` (additive).
- `src/binary_bot/data/mt5_connector.py` — populate the new fields in `_build_state`.
- `src/binary_bot/core/application.py` — `_on_live_connection`; wires `on_live_state`.
- `src/binary_bot/gui/pages/mt5_page.py` — renders “Offset mode / source”.
- `tests/unit/test_strategy_abstention.py` — 36 regression tests (new).
- `docs/STRATEGY_ABSTENTION_AUDIT.md` — this document (new).

**Hard stops honoured:** no merge, no tag, no release, no change to `v0.1.0-beta.1`, PR #3 open.
