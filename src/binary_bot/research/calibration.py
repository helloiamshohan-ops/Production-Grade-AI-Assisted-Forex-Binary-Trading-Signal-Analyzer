"""Calibration analysis.

A research strength score is **not** a probability. This module measures how
well the score bins align with empirical win rates. Only a well-calibrated score
may be presented as a probability, and only out-of-sample.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from binary_bot.research.performance import TradeOutcome


@dataclass(slots=True)
class CalibrationBin:
    lower: float
    upper: float
    count: int
    mean_score: float
    empirical_win_rate: float | None
    gap: float | None


@dataclass(slots=True)
class CalibrationReport:
    bins: list[CalibrationBin]
    brier_score: float | None
    expected_calibration_error: float | None
    sample_size: int
    usable_as_probability: bool
    reason: str


def calibration_report(
    outcomes: Iterable[TradeOutcome],
    *,
    bins: int = 5,
    min_samples_per_bin: int = 20,
) -> CalibrationReport:
    outcomes = [o for o in outcomes if o.outcome in {"win", "loss"}]
    if not outcomes:
        return CalibrationReport([], None, None, 0, False, "no resolved outcomes")

    # Score bins over [0, 1].
    edges = [i / bins for i in range(bins + 1)]
    report_bins: list[CalibrationBin] = []
    for index in range(bins):
        lower, upper = edges[index], edges[index + 1]
        if index == bins - 1:
            selected = [o for o in outcomes if lower <= o.strength <= upper]
        else:
            selected = [o for o in outcomes if lower <= o.strength < upper]
        if not selected:
            report_bins.append(CalibrationBin(lower, upper, 0, 0.0, None, None))
            continue
        wins = sum(1 for o in selected if o.outcome == "win")
        empirical = wins / len(selected)
        mean_score = sum(o.strength for o in selected) / len(selected)
        report_bins.append(
            CalibrationBin(
                lower,
                upper,
                len(selected),
                mean_score,
                empirical,
                empirical - mean_score,
            )
        )

    usable_bins = [b for b in report_bins if b.count >= min_samples_per_bin and b.gap is not None]
    if usable_bins:
        ece = (
            sum(abs(b.gap) * b.count for b in usable_bins if b.gap is not None)
            / sum(b.count for b in usable_bins)
        )
        brier = sum((b.mean_score - (b.empirical_win_rate or 0.0)) ** 2 for b in usable_bins) / len(
            usable_bins
        )
    else:
        ece = None
        brier = None

    usable = bool(usable_bins) and ece is not None and ece <= 0.10
    reason = (
        "calibrated out-of-sample"
        if usable
        else (
            "insufficient samples per bin"
            if not usable_bins
            else f"expected calibration error {ece:.3f} > 0.10"
        )
    )
    return CalibrationReport(
        bins=report_bins,
        brier_score=brier,
        expected_calibration_error=ece,
        sample_size=len(outcomes),
        usable_as_probability=usable,
        reason=reason,
    )
