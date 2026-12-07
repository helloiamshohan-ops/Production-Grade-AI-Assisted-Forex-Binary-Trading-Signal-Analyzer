# Regime Classifier Calibration — Research Report

**Date:** 2026-12-07 · **Scope:** research only — **production classifier is unchanged** ·
**Objective:** calibration fidelity and stability, **not** signal count and **not** win rate ·
**Reproduce:** `PYTHONPATH=src python research/regime_calibration_research.py` (deterministic, seeded; lives outside the product tree deliberately — CI does not run it)

## 1. Question

The live MT5 run showed all five pairs pinned to `volatility_contraction`. Post-fix spread-gate
analysis confirms the remaining driver is the Bollinger-width gate: `bb_width <= 0.004` (fraction of
price) fires across the normal M1 FX distribution, and contraction cannot be promoted by the ADX rule.
This research compares three regime classifiers on deterministic datasets before any production change.

- **Baseline** — production logic as shipped (BB contraction gate at `0.004`, expansion at `0.02`;
  ATR ratio gates 0.6 / 1.2 / 1.5; ADX ≥ 25 promotion for `ranging`/`volatility_expansion`).
- **Alt 1 — pair-specific rolling BB-width percentile.** Same ladder, except BB contraction/expansion
  bounds are the causal rolling 20th/80th percentile of the pair's own `bb_width` (1000-bar window,
  min 200 observations). ATR gates and ADX rule unchanged.
- **Alt 2 — ATR-primary with BB supporting.** Abnormal ≥ 1.5, expansion ≥ 1.2 (unchanged); contraction
  requires ATR ratio ≤ 0.6 **and** `bb_width ≤` rolling p50 (BB vetoes an ATR-contraction label in
  doubtful cases); **no BB-only contraction override**; ADX promotion unchanged.

## 2. Datasets (and their limits — read this first)

**No usable historical M1 FX sample exists in the repository** (`tests/fixtures/eurusd_m1_sample.csv`
is 240 bars of very high-range synthetic-style bars — used only as a smoke check, see §8). The
research therefore uses **deterministic, regime-tagged synthetic M1 datasets**: five pair-like series
(EURUSD/GBPUSD/USDJPY/USDCHF/AUDUSD seeds and volatility multipliers), 40 days × 1,440 M1 bars each
(57,600 bars), hidden Markov volatility states {low σ=2.4e-4, normal σ=4.5e-4, high σ=9.2e-4,
persistence ≈ 99.3–99.5%}, with session modulation (Asia ×0.75, London ×1.15, Overlap ×1.35,
New York ×1.10, Off-hours ×0.70). Prices are seeded random walks; sessions are indexed by UTC hour.

**Evaluation uses out-of-sample bars only** (second half, 28,800 bars per pair). All estimators are
causal (trailing windows; classification of bar *i* never uses bars *j > i*). The hidden state is used
**only** to score misclassification and never by any classifier. Limitations are in §9; the most
important is that synthetic regimes are cleaner than real microstructure — treat absolute rates as
directional evidence, and validate any approved change on live data.

## 3. Aggregate results (OOS, 5 pairs)

| Metric (mean across 5 pairs) | Baseline | Alt 1 (BB percentile) | Alt 2 (ATR-primary) |
|---|---|---|---|
| `volatility_contraction` share | **66.8%** | 24.0% | **4.1%** |
| `ranging` share | ~7.5–11.6% | 25–30% | ~46–53% |
| `trending` share | ~11–17% | 27–30% | ~32–36% |
| `volatility_expansion` share | 6.0–7.4% | 10.6–13.7% | 6.0–7.4% |
| Abnormal share | 6.1–7.4% | same (gate unchanged) | same |
| Regime flips / day | 79.2 | **121.2** | 87.5 |
| Mean regime tenure (bars) | 18.4 | **11.9** | 16.5 |
| False contraction (label=contraction \| hidden high-vol) | **0.215** | 0.017 | **0.0002** |
| False expansion (label=expansion \| hidden low-vol) | 0.019 | 0.033 | 0.019 |
| Bars with ≥1 of five strategies eligible | **26.6%** | 69.3% | **89.2%** |

Per-pair baseline contraction: EURUSD 67.9% · GBPUSD 57.3% · USDJPY 71.3% · USDCHF 68.0% · AUDUSD 69.3%.
Alt 2 false-contraction ≤ 0.001 on every pair; Alt 1 ∈ [0.008, 0.036]; baseline ∈ [0.105, 0.284].

## 4. Regime distribution by pair and session (Baseline → Alt 2)

Session buckets are UTC hours. Baseline contraction dominance is uniform across sessions:

| Session | Baseline contraction | Alt 2 contraction |
|---|---|---|
| Asia 00–07 | 69–82% | 1.4–4.2% (off-hours-adjacent up to 10.6%) |
| London 07–13 | 52–64% | 1.1–3.2% |
| Overlap 13–16 | 46–60% | 0.4–3.5% |
| New York 16–21 | 51–73% | 4.8–6.7% |
| Off-hours 21–24 | 62–86% | 8.8–14.8% |

Alt 1 sits between (Asia/Off-hours still 32–52% contraction) because session-modulated σ keeps the
pair's own BB distribution wide enough that the p20 bound still catches quiet Asia bars. Alt 2's
contraction share concentrates in exactly the quiet buckets (off-hours 8.8–14.8%), which is the
direction the hidden states support.

## 5. Classification stability

- Baseline is *stable* (79 flips/day, tenure 18.4 bars) but stable around a wrong answer — it flips
  rarely because it rarely leaves `volatility_contraction` territory for off-hours sessions.
- Alt 1 is the **least** stable (121 flips/day, tenure 11.9 bars, ~30% more flips than Alt 2): rolling
  BB percentiles re-normalise to local volatility, so borderline bars oscillate across the p20/p80
  bounds. Pair-specific adaptation buys fidelity at the cost of regime churn.
- Alt 2 is intermediate (87.5 flips/day, tenure 16.5 bars ≈ baseline), because the ATR path retains its
  slow Wilder smoothing and BB only vetoes contraction.

## 6. False contraction / false expansion analysis

False contraction (labelling contraction during hidden high-volatility) is the failure mode behind the
live abstention lockout:

| Pair | Baseline | Alt 1 | Alt 2 |
|---|---|---|---|
| EURUSD | 0.259 | 0.015 | 0.000 |
| GBPUSD | 0.105 | 0.021 | 0.000 |
| USDJPY | 0.182 | 0.008 | 0.001 |
| USDCHF | 0.284 | 0.029 | 0.000 |
| AUDUSD | 0.246 | 0.012 | 0.000 |

False expansion (labelling expansion during hidden low-volatility) stays low everywhere
(baseline 0.015–0.028, Alt 1 0.026–0.041, Alt 2 0.015–0.028). Alt 1 pays a small false-expansion
premium (its p80 adapts to local calm); Alt 2 does not.

## 7. Strategy eligibility and candidate-generation impact

Eligibility = bar's label ∈ strategy's documented `suitable_regimes`. This is an eligibility proxy,
**not** a signal backtest: no trades, no P&L, no win rates, no strategy thresholds involved.

| Pair | Baseline ≥1 eligible | Alt 1 | Alt 2 |
|---|---|---|---|
| EURUSD | 25.9% | 70.7% | 90.9% |
| GBPUSD | 36.0% | 70.8% | 89.3% |
| USDJPY | 21.4% | 67.9% | 88.7% |
| USDCHF | 25.0% | 68.2% | 88.0% |
| AUDUSD | 24.5% | 68.8% | 89.2% |
| **mean** | **26.6%** | **69.3%** | **89.2%** |

Per-strategy movement is symmetric across the five strategies (all share the contraction exclusion);
momentum/volatility eligibility lands ≈ 38–44% under both alternatives vs ≈ 17–24% at baseline.
Under baseline, the engine is structurally locked out ≈ 73% of bars — this is the live abstention
observed. Under Alt 2, eligibility is restored to the majority of bars **without** any strategy or
validator change. Expected candidate flow cannot be read off eligibility alone: candidates still
require consensus (≥2 agreeing strategies, ratio ≥ 0.6, or a single strong standalone) and validator
gates; **more eligibility ≠ more signals published**, by construction of those gates.

## 8. Look-ahead bias assessment

- Datasets: fixed seeds; no dependence on wall clock or external data; regeneration is bit-identical.
- Estimators: Wilder ATR, rolling BB statistics, trailing ATR average, trailing BB quantiles (1000-bar
  window, min_periods=200) are all strictly trailing/aligned to bar *i*; classification never reads
  bars *j > i*. ADX is the production causal implementation.
- Hidden-state ground truth and session labels are evaluation-only artefacts; they are never fed to
  any classifier. Forward-looking quantities were not used anywhere, including evaluation.
- Walk-forward honesty: all metrics are reported on the second half only. Rolling quantiles adapt
  online and were allowed to warm up on the first half, which is the same regime a live deployment
  would see. No parameter was fitted on the evaluation half (Alt 1/2 hyperparameters p20/p80/p50 are
  literature defaults, screened for sanity, not optimised).
- Repo look-ahead guard (`tests/test_*strategy*causal*`, causal indicator tests) remains green; the
  production module was not touched.

Fixture smoke check (not evidence of calibration): `tests/fixtures/eurusd_m1_sample.csv` (240 bars,
extremely wide-range synthetic-like bars, ATR ≈ 0.0048) → production classifier returns `ranging`
(ADX 13.1), BB width 0.0158 — i.e., the gate does fire selectively when vol is genuinely wide;
confirming the defect is a *quiet-market* asymmetry, not a universally broken gate.

## 9. Limitations of the available historical sample (explicit)

1. Synthetic GARCH-like dynamics understate jumps, news, spread spikes, weekend gaps and real
   cross-pair correlation; regime persistence and fat tails differ from FX reality.
2. Session modulation is a blunt UTC-hour multiplier, not broker-specific session behaviour.
3. USDJPY at 1.1-scale prices ignores its pip scaling; cross-pair comparability is indicative only.
4. BB width gates at `0.02/0.004` in production may have been intended for H1/H4, not M1; the evidence
   here covers M1 only.
5. Hidden-state "false contraction/expansion" metrics assume the Markov ground truth is meaningful;
   on real data, misclassification can only be judged by forward realised volatility, not ground truth.
6. 1000-bar (≈16.7 h) rolling windows mean Alt 1/2 adapt slowly to a genuinely new volatility regime;
   regime-change responsiveness was not separately measured.
7. Eligibility is not signal quality. Nothing here estimates expectancy, win rate, or drawdown;
   those require the audited backtester and live forward records, out of scope by instruction.

## 10. Recommendation

**Do not keep, do not silently change** the baseline — but also do not switch on this evidence alone.

1. **Preferred alternative, if/when approved: Alt 2 (ATR-primary with BB supporting).** Best balance:
   zero false contraction on all five OOS series, false-expansion parity with baseline, baseline-like
   stability (16.5-bar tenure, 87.5 flips/day), eligibility restored to ≈ 89% without touching any
   strategy or validator. It removes the BB-only override that causes the lockout, which is exactly
   the mechanism observed live.
2. **Alt 1 is rejected** for now: pair-specific percentiles add adaptation but cost ~39% more regime
   flips/day (121 vs 79 baseline), the worst tenure (11.9 bars), and a non-trivial false-expansion
   premium. Revisit only if per-pair bounded vol regimes prove genuinely non-stationary intraday.
3. **Approval gates for any production change (not granted):** re-run this harness on real MT5
   historical M1 (via `RecordingDataSource` export), live paper observation on the validation build,
   and explicit user sign-off. Production remains byte-identical until then.
4. If neither alternative is approved: at minimum, **document** the BB gate's M1 behaviour for users
   (why the app may abstain in quiet markets) — already noted in `docs/POST_LIVE_VALIDATION_REPORT.md`.

## 11. What this research did NOT do

- No production classifier, strategy threshold, validator, consensus rule, or gate was modified.
- No signal count was optimised; no backtest P&L was computed; no strategy behaviour was tuned.
- No synthetic data was introduced into the live path; the generator lives in `research/` for research
  reproduction only.
