"""Human-readable research reports (Markdown)."""

from __future__ import annotations

from collections.abc import Iterable

from binary_bot.research.calibration import CalibrationReport
from binary_bot.research.performance import (
    PerformanceMetrics,
    statistical_uncertainty,
)
from binary_bot.research.walk_forward import WalkForwardResult


def format_metrics(metrics: PerformanceMetrics) -> str:
    lines = [
        f"**{metrics.scope}**",
        f"- Signals: {metrics.total} (CALL {metrics.calls} / PUT {metrics.puts})",
        f"- Resolved: {metrics.sample_size} (win {metrics.wins} / loss {metrics.losses} / tie {metrics.ties})",
        f"- Win rate: {metrics.win_rate:.4f}" if metrics.win_rate is not None else "- Win rate: n/a",
    ]
    if metrics.break_even_win_rate is not None:
        lines.append(f"- Break-even win rate (payout {metrics.payout_ratio:.2f}): {metrics.break_even_win_rate:.4f}")
    if metrics.expected_value_per_unit is not None:
        lines.append(f"- Expected value per unit: {metrics.expected_value_per_unit:+.4f}")
    lines.append(f"- Max losing streak: {metrics.max_losing_streak}")
    return "\n".join(lines)


def render_backtest_report(
    results: Iterable,
    *,
    payout_ratio: float = 0.80,
    title: str = "Binary Bot - Backtest Report",
) -> str:
    results = list(results)
    lines = [f"# {title}", "", f"Payout assumption: {payout_ratio:.2f} (break-even win rate {1/(1+payout_ratio):.4f})", ""]
    lines.append("> All figures are computed from recorded outcomes. No synthetic or hardcoded statistics.")
    lines.append("")
    for result in results:
        lines.append(f"## {result.symbol}")
        lines.append("")
        lines.append(f"- Candles evaluated: {result.evaluated_candles}")
        lines.append(f"- Signals generated: {len(result.outcomes)}")
        lines.append(f"- Suppressed: {result.suppressed}")
        if result.metrics:
            lines.append(format_metrics(result.metrics))
            uncertainty = statistical_uncertainty(result.metrics.wins, result.metrics.sample_size)
            if uncertainty:
                lines.append(
                    f"- 95% Wilson CI: [{uncertainty['ci_low']:.4f}, {uncertainty['ci_high']:.4f}]"
                )
        lines.append("")
    return "\n".join(lines)


def render_walk_forward_report(result: WalkForwardResult) -> str:
    lines = [
        f"# Walk-Forward Validation - {result.symbol}",
        "",
        f"Windows: {len(result.windows)}",
        "",
        "| Window | Train signals | Test signals | Test win rate |",
        "| --- | --- | --- | --- |",
    ]
    for window, train, test in zip(
        result.windows, result.train_metrics, result.test_metrics, strict=False
    ):
        win_rate = f"{test.win_rate:.4f}" if test.win_rate is not None else "n/a"
        lines.append(f"| {window.index} | {train.total} | {test.total} | {win_rate} |")
    pooled = result.aggregate_test()
    lines.extend(["", "## Pooled out-of-sample", "", format_metrics(pooled)])
    return "\n".join(lines)


def render_calibration_report(report: CalibrationReport) -> str:
    lines = [
        "# Calibration Report",
        "",
        f"- Sample size: {report.sample_size}",
        f"- Brier score: {report.brier_score:.4f}" if report.brier_score is not None else "- Brier score: n/a",
        f"- Expected calibration error: {report.expected_calibration_error:.4f}"
        if report.expected_calibration_error is not None
        else "- Expected calibration error: n/a",
        f"- Usable as probability: {'YES' if report.usable_as_probability else 'NO'} ({report.reason})",
        "",
        "| Score bin | Count | Mean score | Empirical win rate | Gap |",
        "| --- | --- | --- | --- | --- |",
    ]
    for bin_row in report.bins:
        empirical = f"{bin_row.empirical_win_rate:.4f}" if bin_row.empirical_win_rate is not None else "n/a"
        gap = f"{bin_row.gap:+.4f}" if bin_row.gap is not None else "n/a"
        lines.append(
            f"| {bin_row.lower:.2f}-{bin_row.upper:.2f} | {bin_row.count} | "
            f"{bin_row.mean_score:.4f} | {empirical} | {gap} |"
        )
    lines.extend(
        [
            "",
            "> Until this report is generated from **out-of-sample** outcomes and passes, "
            "the strength score is a research score, not a probability.",
        ]
    )
    return "\n".join(lines)
