"""Controlled-beta performance evaluation.

Reads only recorded outcomes from the beta event log. It never invents a number,
never mixes data sources, and never states or implies profitability: it reports
descriptive counts, win rates, confidence intervals and the arithmetic
break-even rate for a stated payout assumption.

Source separation is mandatory. ``build_report`` receives events for exactly one
``source`` (``mt5`` for live data, ``synthetic``/``test`` for fixtures); the
caller is responsible for filtering, and the rendered report states the source
explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from binary_bot.research.performance import statistical_uncertainty
from binary_bot.storage.models import (
    EVENT_REJECTED,
    EVENT_SUPPRESSED,
    PUBLISHED_STATUSES,
    RESOLVED_STATUSES,
    SignalEventRecord,
)
from binary_bot.utils.time_utils import utc_now


@dataclass(frozen=True, slots=True)
class SliceMetrics:
    key: str
    total: int = 0
    resolved: int = 0
    pending: int = 0
    calls: int = 0
    puts: int = 0
    wins: int = 0
    losses: int = 0
    ties: int = 0
    win_rate: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    payout_ratio: float = 0.0
    break_even: float = 0.0
    expected_value: float | None = None

    @property
    def resolved_label(self) -> str:
        return f"{self.resolved}/{self.total}"


@dataclass(frozen=True, slots=True)
class BetaPerformanceReport:
    source: str
    payout_ratio: float
    generated_at: datetime
    candidate_events: int = 0
    rejected: int = 0
    suppressed: int = 0
    overall: SliceMetrics = field(default_factory=lambda: SliceMetrics(key="overall"))
    by_pair: tuple[SliceMetrics, ...] = ()
    by_strategy: tuple[SliceMetrics, ...] = ()
    by_regime: tuple[SliceMetrics, ...] = ()

    @property
    def break_even(self) -> float:
        return break_even_rate(self.payout_ratio)


def break_even_rate(payout_ratio: float) -> float:
    if payout_ratio <= 0:
        raise ValueError("payout_ratio must be positive")
    return 1.0 / (1.0 + payout_ratio)


def _metrics_for(key: str, events: list[SignalEventRecord], payout: float) -> SliceMetrics:
    resolved_events = [e for e in events if e.status in RESOLVED_STATUSES]
    pending = sum(1 for e in events if e.status in PUBLISHED_STATUSES and e.status not in RESOLVED_STATUSES)
    calls = sum(1 for e in resolved_events if e.direction == "CALL")
    puts = sum(1 for e in resolved_events if e.direction == "PUT")
    wins = sum(1 for e in resolved_events if e.outcome == "win")
    losses = sum(1 for e in resolved_events if e.outcome == "loss")
    ties = sum(1 for e in resolved_events if e.outcome == "tie")
    decided = wins + losses
    win_rate = (wins / decided) if decided else None
    ci = statistical_uncertainty(wins, decided) if decided else None
    expected = (win_rate * payout - (1.0 - win_rate)) if win_rate is not None else None
    return SliceMetrics(
        key=key,
        total=len(events),
        resolved=len(resolved_events),
        pending=pending,
        calls=calls,
        puts=puts,
        wins=wins,
        losses=losses,
        ties=ties,
        win_rate=win_rate,
        ci_low=ci["ci_low"] if ci else None,
        ci_high=ci["ci_high"] if ci else None,
        payout_ratio=payout,
        break_even=break_even_rate(payout),
        expected_value=expected,
    )


def _group(
    events: list[SignalEventRecord], attribute: str, *, payout: float
) -> tuple[SliceMetrics, ...]:
    groups: dict[str, list[SignalEventRecord]] = {}
    for event in events:
        key = getattr(event, attribute) or "unknown"
        groups.setdefault(str(key), []).append(event)
    return tuple(
        _metrics_for(key, groups[key], payout=payout) for key in sorted(groups)
    )


def build_report(
    events: list[SignalEventRecord],
    *,
    source: str,
    payout_ratio: float = 0.80,
    generated_at: datetime | None = None,
) -> BetaPerformanceReport:
    """Build a performance report for one data source.

    ``events`` must already be filtered to ``source``; no cross-source pooling is
    performed here by design.
    """
    if payout_ratio <= 0:
        raise ValueError("payout_ratio must be positive")
    published = [e for e in events if e.status in PUBLISHED_STATUSES]
    return BetaPerformanceReport(
        source=source,
        payout_ratio=payout_ratio,
        generated_at=generated_at or utc_now(),
        candidate_events=len(events),
        rejected=sum(1 for e in events if e.status == EVENT_REJECTED),
        suppressed=sum(1 for e in events if e.status == EVENT_SUPPRESSED),
        overall=_metrics_for("overall", published, payout_ratio),
        by_pair=_group(published, "pair", payout=payout_ratio),
        by_strategy=_group(published, "triggered_strategy", payout=payout_ratio),
        by_regime=_group(published, "regime", payout=payout_ratio),
    )


def _fmt(value: float | None, digits: int = 4) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def _metrics_table(rows: list[SliceMetrics]) -> list[str]:
    lines = [
        "| Slice | Signals | Resolved | Pending | CALL | PUT | Wins | Losses | Ties "
        "| Win rate | 95% CI | Break-even | EV/unit |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        ci = (
            f"[{_fmt(row.ci_low)}, {_fmt(row.ci_high)}]"
            if row.ci_low is not None and row.ci_high is not None
            else "n/a"
        )
        lines.append(
            f"| {row.key} | {row.total} | {row.resolved} | {row.pending} "
            f"| {row.calls} | {row.puts} | {row.wins} | {row.losses} | {row.ties} "
            f"| {_fmt(row.win_rate)} | {ci} | {_fmt(row.break_even)} "
            f"| {_fmt(row.expected_value, 4)} |"
        )
    return lines


def render_report(report: BetaPerformanceReport) -> str:
    """Render a Markdown report. Descriptive only — no profitability claim."""
    lines = [
        "# Binary Bot — Controlled Beta Performance Report",
        "",
        f"- **Source:** `{report.source}` "
        f"({'live MetaTrader 5 data' if report.source == 'mt5' else 'development/test fixtures — not real market data'})",
        f"- Generated (UTC): {report.generated_at.isoformat()}",
        f"- Payout assumption: {report.payout_ratio:.2f} "
        f"(break-even win rate {report.break_even:.4f})",
        f"- Candidate events logged: {report.candidate_events} "
        f"(rejected {report.rejected}, suppressed {report.suppressed})",
        "",
        "> All figures are descriptive counts computed from recorded outcomes.",
        "> Ties are void (stake returned) and are excluded from the win-rate",
        "> denominator. This report makes **no profitability claim** and does not",
        "> predict future results.",
        "",
        "## Overall",
        "",
    ]
    lines.extend(_metrics_table([report.overall]))
    for title, rows in (
        ("By pair", report.by_pair),
        ("By strategy", report.by_strategy),
        ("By market regime", report.by_regime),
    ):
        lines.extend(["", f"## {title}", ""])
        lines.extend(_metrics_table(list(rows)) if rows else ["_No data._"])
    lines.extend(
        [
            "",
            "## Reading this report",
            "",
            "- *Win rate* is `wins / (wins + losses)` over resolved signals only.",
            "- *Pending* = published signals not yet resolved (not due, or due with",
            "  no observable settlement tick yet).",
            "- The 95% interval is a Wilson score interval; a wide interval means",
            "  the sample is too small to support any conclusion.",
            "- *EV/unit* is arithmetic only (`win_rate * payout - (1 - win_rate)`)",
            "  and ignores spread, swap, platform differences and stake sizing.",
            "- Compare the win rate with the break-even rate only as a sanity check.",
            "",
        ]
    )
    return "\n".join(lines)
