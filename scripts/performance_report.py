"""Print a controlled-beta performance report from the beta event log.

Usage:
    python scripts/performance_report.py --source mt5
    python scripts/performance_report.py --source synthetic --json
    python scripts/performance_report.py --source mt5 --payout 0.75 --output report.md

The report is always restricted to exactly one ``--source``. Live MT5 results
(``mt5``) and development fixtures (``synthetic``/``test``) are never combined.
No profitability claim is made.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from binary_bot.config.settings import load_settings
from binary_bot.monitoring.performance_report import build_report, render_report
from binary_bot.storage.database import Database
from binary_bot.storage.repositories import RepositorySet


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Controlled-beta performance report")
    parser.add_argument(
        "--source",
        default="mt5",
        help="Data source to report on: mt5 (live) or synthetic/test (fixtures).",
    )
    parser.add_argument("--payout", type=float, default=0.80, help="Assumed payout ratio.")
    parser.add_argument("--db", default=None, help="Database path (defaults to configured path).")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown.")
    parser.add_argument("--output", default=None, help="Write the report to this file.")
    parser.add_argument("--limit", type=int, default=100000, help="Maximum events to read.")
    args = parser.parse_args(argv)

    if args.payout <= 0:
        print("payout must be positive", file=sys.stderr)
        return 2

    settings = load_settings()
    db_path = Path(args.db) if args.db else settings.storage.db_path
    database = Database(db_path)
    try:
        repos = RepositorySet(database)
        sources = repos.events.distinct_sources()
        if not sources:
            print(f"No beta signal events found in {db_path}.", file=sys.stderr)
            return 1
        if args.source not in sources:
            print(
                f"Source '{args.source}' has no events. Available sources: "
                f"{', '.join(sources)}",
                file=sys.stderr,
            )
            return 1
        events = repos.events.list_events(source=args.source, limit=args.limit)
        report = build_report(events, source=args.source, payout_ratio=args.payout)
    finally:
        database.close()

    if args.json:
        payload = {
            "source": report.source,
            "payout_ratio": report.payout_ratio,
            "break_even_win_rate": report.break_even,
            "generated_at": report.generated_at.isoformat(),
            "candidate_events": report.candidate_events,
            "rejected": report.rejected,
            "suppressed": report.suppressed,
            "overall": _overall_payload(report),
            "by_pair": [_slice_payload(row) for row in report.by_pair],
            "by_strategy": [_slice_payload(row) for row in report.by_strategy],
            "by_regime": [_slice_payload(row) for row in report.by_regime],
        }
        text = json.dumps(payload, indent=2)
    else:
        text = render_report(report)
        if sources != [args.source]:
            text += (
                "\n> Other data sources present in this database (not included "
                f"above): {', '.join(s for s in sources if s != args.source)}.\n"
            )

    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(text)
    return 0


def _slice_payload(row):
    return {
        "slice": row.key,
        "total": row.total,
        "resolved": row.resolved,
        "pending": row.pending,
        "calls": row.calls,
        "puts": row.puts,
        "wins": row.wins,
        "losses": row.losses,
        "ties": row.ties,
        "win_rate": row.win_rate,
        "ci_low": row.ci_low,
        "ci_high": row.ci_high,
        "break_even": row.break_even,
        "expected_value_per_unit": row.expected_value,
    }


def _overall_payload(report):
    return _slice_payload(report.overall)


if __name__ == "__main__":
    raise SystemExit(main())
