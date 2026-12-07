# Post-Live-Validation Report — PR #3 / Temporary Validation Build

**Date:** 2026-12-07 · **Build under test:** `validation-binarybot-e00b47a545ef2117f7e76183854c6207cae005b4`
(product tree identical to commit `80347cf3911a1d47639f03184a4380b602ba46c8`) · **Status:** follow-up fixes in
commit `80347cf` → new commit; **awaiting user review — no merge, no tag, no release**

Constraints honoured: no validation gate weakened, no strategy threshold changed, no signal
fabricated, no synthetic data introduced into MT5 validation, PR #3 open, `v0.1.0-beta.1` untouched.

## 0. Reported Windows results (acknowledged)

MT5 CONNECTED · Health OK · five pairs live · data quality 100% · broker MetaQuotes Ltd. ·
MetaQuotes-Demo · **offset +2.0h, source `server-clock (tick-detection(future-tick))`** · regimes all
`volatility_contraction` · all strategies enabled, sample 239, abstain · **Last tick (UTC) still blank** ·
diagnostics `no candidate prepared`.

Progress vs the first run: connection-state refresh now reaches the GUI (Offset +2.0h + mode/source
are visible — proof the `on_live_state` path works), and regime is no longer spuriously `unsuitable`.

## 1. Task — verify the detected +2.0h offset

**Do not trust any displayed offset — verify from evidence.** What the detection implies, and how to
check it on the terminal:

1. **Plausibility.** In December the broker-side MetaQuotes-Demo typically runs EET (UTC+2, winter),
   flipping to EEST (UTC+3) at the EU DST boundary. A consistent +2.0h in December is coherent with
   that convention and with prior community observations for this demo server. It is *plausible*, not
   *proven* — plausibility is not verification.
2. **What detection actually proves.** The connector switches to `server-clock` only when it observes
   a tick whose epoch is ahead of the PC's UTC clock by an exact quarter-hour multiple, within
   ±30 s of it, and beyond the 90 s jitter tolerance (`_FUTURE_TOLERANCE_SECONDS`,
   `_OFFSET_ALIGNMENT_SECONDS`, `_OFFSET_QUANTUM_SECONDS` in `mt5_connector.py`). An arbitrary,
   misaligned PC clock error is therefore rejected and does **not** become a "broker offset". The
   +2.0h seen in the GUI is such an aligned observation, accepted at some tick and held across the 300 s recheck cadence (`_OFFSET_RECHECK_SECONDS`), with jumps > 1 h refused.
3. **Independent cross-check (do this on the terminal).** In `binary_bot.log`, locate `tick_diag`
   lines and compare raw vs interpreted epochs against the PC UTC clock:
   `python -c "import time; print(time.time())"` (or PowerShell `Get-Date`) vs `raw_time`/`time_msc`.
   Expected for a correct detection: `raw_epoch − pc_epoch ≈ +7200 s` within ~1–2 s, stable across all
   five pairs, with `future_diff_ms ≈ +7200000` and `time_mode=server-clock`. If instead the delta is
   ≈ 0, the +2.0h display would be stale — but the source field would then read `unresolved`, which it
   does not. If the delta is, say, +10800 (+3h) for some pairs and +7200 for others (DST-transition
   week), the recheck logic will converge them; report if it doesn't.
4. **Dependency that is not escapable here:** detection trusts the PC clock. "Set time automatically"
   must remain ON (already required by `docs/WINDOWS_BETA_VALIDATION.md` §6.2). If the PC clock is
   wrong, the empirical detector protects nothing.
5. **Asymmetry to know:** only *positive* (future) skews are auto-detected. A broker running behind UTC
   (negative offset, e.g. some US brokers) cannot be detected from ticks; it would show as
   native-UTC + stale-lag rejections, and requires `mt5.server_utc_offset_hours` in config.

**Status:** consistent with all available evidence (detection is evidence-based, source shown, source is
not `unresolved`). **Not yet independently verified against raw epochs on this terminal** — the
cross-check in (3) is mandatory before any release sign-off. No conclusion about broker clock is drawn
from the display alone.

## 2. Task — why “Last tick (UTC)” stayed blank, and the fix

**Confirmed defect (display-path, not feed-path).** `Application.snapshot()` returned the cached
`application._connection` object. `ReconnectManager` now refreshes that object every poll, and the
connector's probe does run — but `_build_state()` probed `accessible[0]` from `symbols_get()`, whose
order is broker-defined and frequently starts with an instrument with **no usable tick stream** (index,
illiquid FX, or a non-FX instrument). `symbol_info_tick()` then returned None/zero-epoch, `get_tick`
correctly refused it, `last_tick_time` stayed `None`, and the page showed a dash. The five *subscribed
pairs were streaming into `SymbolContext.last_tick_time` the whole time; the display simply never read
them.* The detection +2.0h worked because the *reader threads* probe the five pairs directly.

**Fixes (this commit):**
- `Application.snapshot()` overlays the freshest accepted `last_tick_time` across feed contexts onto a
  **display copy** of the connection state (`dataclasses.replace`). The cached detection state object is
  untouched. If the connector probe yields a fresher tick than the contexts, the probe value is kept.
- `MT5Connector._build_state()` probes up to five accessible symbols instead of `accessible[0]` only, so
  the generic diagnostics path no longer depends on `symbols_get()` order.
- Regression tests added (§8): snapshot overlay (2), probe-fallback (1).

**Expected result on next run:** MT5 page "Last tick (UTC)" advances every poll (~5 s) and matches the
freshest `tick_diag` accept line; if it is ever blank again, the feed itself is not delivering ticks —
that is materially different and must be reported with logs.

## 3. Task — strategy abstention reasons were truncated; now inspectable

The Strategy Monitor's "Latest reason" column uses Qt `Stretch`/clip rendering — the item stores the
full text but the cell visibly cuts it off, and hovering showed nothing (no tooltip was set).

**Fix (this commit):** `strategies_page.py` (no threshold changes):
- every reason cell carries the **full text as tooltip**;
- a **details panel below the table** shows the complete reason for the selected row
  (selectable/copyable text), updated on row selection and on refresh.

No strategy logic, strength, confidence, or gating was touched.

## 4. Task — why everything abstains under `volatility_contraction`

**Per-strategy compatibility (documented, from source):** this label is excluded by *every* strategy:

| Strategy | Suitable regimes | Behaviour in `volatility_contraction` |
|---|---|---|
| momentum | trending, volatility_expansion | abstains (by design) |
| structure | trending, volatility_expansion, ranging | abstains (by design) |
| volatility | volatility_expansion, trending | abstains (by design) |
| liquidity | trending, ranging, volatility_expansion | abstains (by design) |
| statistical | trending, ranging, volatility_expansion | abstains (by design) |

So once the regime reads `volatility_contraction`, five abstentions with identical cause are the
**documented, intended** outcome — not five independent failures and not a publication bug.

**Why does the regime read `volatility_contraction` on all five pairs?** Classifier mechanics
(`indicators/volatility.py`): regime starts as `ranging`; then ATR ratio ≤ 0.6 forces contraction,
and the **Bollinger-width gate** fires contraction at `bb_width ≤ 0.004` (fraction of price), overriding
`ranging`. Two structural aggravators on M1:

1. `bb_width` on quiet M1 FX is typically ~0.002–0.006 (fraction of price); the gate threshold
   `0.004` sits in the middle of the usual distribution. Synthetic check with a seeded 4.5-pip M1 series:
   ATR(14) ≈ 0.00062 (0.053% of price), ATR ratio ≈ 0.99 (not contraction), **BB width ≈ 0.00406 — and
   45 of the last 60 bars ≤ 0.004**. The BB gate therefore dominates the ATR path and pins the label.
2. Contraction is **sticky**: once labelled contraction, the ADX≥25 override does **not** promote it
   (the override applies only to `ranging`/`volatility_expansion`). Contraction can only leave via the
   abnormal/expansion paths or a narrow-gate miss.

**Market vs defect?** The *strategy* behaviour under contraction is correct (abstain — no directional
edge in a contraction regime). The *classifier* pinning quiet M1 to contraction is a **calibration
question, not a unit error and not something this audit may silently change**, because recalibrating
`bb_width` bounds changes which regimes strategies become eligible in — i.e. it changes trading
behaviour. If your `tick_diag`/evaluation reasons show `BB width … narrow` firing while ATR ratio is
~1.0, treat that as evidence for a calibration proposal (e.g. BB bounds expressed as percentiles of the
symbol's own BB-width distribution, or ATR-ratio-primary classification) — to be approved explicitly,
not applied unilaterally.

Note on their live numbers: sample 239 with `abstain` on all five is coherent with a persistent
contraction regime — the evidence is *expected behaviour under this classifier configuration*, with the
classifier miscalibration identified above as the thing to decide on.

## 5. Task — zero candidates: expected or defective?

**Expected under current, documented behaviour — not a defect, and emphatically not to be "fixed" by
lowering gates.** Chain: contraction-locked regime → regime-gate abstention in all five strategies →
zero directional candidates → conflict resolver: `no directional candidates` → generator returns `None`
→ publisher: `no candidate prepared`. Every link is truthful. Statistically, zero candidates during an
M1 contraction is the *designed* output of the system, not malfunction.

However, two caveats:
- The system is currently **parked** in abstain because of the BB-gate miscalibration (§4); after an
  approved recalibration, candidates should begin to appear when strategies' own conditions are met.
- Even then, publication requires consensus (min agreement 2 / ratio 0.6) or a single very strong
  strategy — real abstention will remain frequent and correct.

**Do not manufacture a market signal.** If strategies pass and a candidate publishes on live data, it
will be because their documented conditions aligned — that is the only acceptable path.

## 6. Task — reconciling 16:36 (diagnostics) with 22:36 (dashboard)

Both are correct; they are different clocks by design. Internal/market timestamps are **aware UTC**;
local conversion is **display-only**.

| Surface | Renders | Clock |
|---|---|---|
| `binary_bot.log` / `tick_diag` lines | ISO-8601 with tz | **UTC** (e.g. 16:36Z) |
| Signal/outcome storage (SQLite) | UTC instants | **UTC** |
| Dashboard top-bar clock (`dashboard.py`) | `format_local(utc_now())` | **Local** (Tangail, Asia/Dhaka, UTC+6 → 22:36) |
| Pair cards — candle time | `format_local(...)` | **Local** |
| MT5 page — Last tick (UTC) | `isoformat()` | **UTC** (label is accurate) |
| History page pickers | `format_local` | **Local** for display only |
| MT5 broker epochs | normalised via detected offset | **UTC after normalisation** |

So 16:36 diagnostics = 22:36 local — the same instant, and consistent with the +2.0h broker
(MetaQuotes wall clock ≈ 18:36 at that moment). No defect; documented here to stop future
misreads. (Optional cosmetic: label the dashboard clock "local time". Not implemented — scope.)

## 7. Task — spread/ATR classifier review, with numbers

Units verified end-to-end: `spread_percent = spread/close × 100`, `atr_percent = atr_value/close × 100`
(same `close[-1]` basis), gate `spread_percent / atr_percent > 0.5 → unsuitable`. Seeded demonstration
series (400 M1 bars, σ=0.00045): ATR 0.00062 (0.053% of price):

| Spread (price) | spread_percent | ratio | Verdict |
|---|---|---|---|
| 1.0 pip (0.0001) | 0.0086% | 0.16 | gate silent |
| 2.0 pips (0.0002) | 0.0172% | 0.32 | gate silent |
| 5.0 pips (0.0005) | 0.0430% | 0.81 | **unsuitable (intended)** |

Consistency confirmed. The residual risk is unchanged and disclosed: on an extremely tight ATR day, a
normal 1–2-pip spread approaches the ratio; the gate stays as-is by design (cost-awareness), not loosened.
Real-pair values should be confirmed from your logs: compute
`spread_percent = raw_spread/close×100` vs `atr_percent` for one evaluate per pair; the `unsuitable`
reason string now embeds both (`spread x.xxxx% of price > 50% of ATR y.yyyy%`).

## 8. Task — regression tests added (this commit)

`tests/unit/test_strategy_abstention.py` (now 39 tests) adds:
- `test_snapshot_overlays_freshest_accepted_tick_into_connection` — blank-until-tick defect pinned;
- `test_snapshot_keeps_probe_tick_when_newer_than_contexts` — probe wins when fresher;
- `test_build_state_probes_beyond_first_accessible_symbol` — fake-MT5 probe-fallback pinned.

**Local results:** full suite — 305 collected, 303 passed, 2 pre-existing environment skips
(Qt import absent; Windows-MT5 integration). `ruff check` clean; `mypy` clean (95 files). **CI must
confirm on push.** GUI behaviour (details panel) is syntax/mypy-checked locally; Qt is not importable
here, so visual verification belongs to the next Windows run.

## 9. What this changes / what it does not

Changes: display-path freshness (two code paths), strategies-page reason inspectability, tests, docs.
Does **not** change: strategy thresholds, regime boundaries, BB/ATR/ADX gates, consensus rules,
validator gates, publication logic, broker-clock detection semantics. The +2.0h offset is not "accepted
because shown" — it is detection-based and flagged for independent verification (§1.3).

## 10. Decisions required from you

1. Approve (or reject) a **classifier calibration proposal** for M1 FX (BB-width percentile-based bounds
   or ATR-ratio-primary), or keep current bounds deliberately. Nothing changes until you decide.
2. Next validation build (same artifact-only procedure, new source commit) to verify Fixes in §2–3 live.
3. Review, then explicit instruction on merge / beta.2. This report recommends **neither yet**.

**Evidence to collect on rerun:** five `tick_diag` accept lines/pair, one evaluate cycle's regime reason
per pair, the updated MT5 page, one Strategy Monitor screenshot, dashboard clock vs diagnostics instant.
