"""Tests for controlled-beta performance reporting."""

from datetime import UTC, datetime, timedelta

import pytest

from binary_bot.monitoring.performance_report import (
    break_even_rate,
    build_report,
    render_report,
)
from binary_bot.storage.models import (
    EVENT_PUBLISHED,
    EVENT_RESOLVED,
    EVENT_UNRESOLVED,
    SignalEventRecord,
)

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _event(
    *,
    pair="EURUSD",
    strategy="structure",
    regime="trending",
    direction="CALL",
    status=EVENT_RESOLVED,
    outcome="win",
    strength=0.7,
) -> SignalEventRecord:
    return SignalEventRecord(
        id=f"evt-{pair}-{strategy}-{regime}-{direction}-{status}-{outcome}",
        pair=pair,
        candle_id="M1-test",
        boundary=BASE,
        cutoff=BASE - timedelta(minutes=1),
        status=status,
        source="mt5",
        created_at=BASE,
        direction=direction,
        strength=strength,
        confidence=0.7,
        regime=regime,
        data_quality=0.95,
        triggered_strategy=strategy,
        outcome=outcome,
    )


def test_break_even_rate():
    assert break_even_rate(0.80) == pytest.approx(0.5556, abs=1e-4)
    with pytest.raises(ValueError):
        break_even_rate(0.0)


def test_overall_counts_and_win_rate():
    events = [
        _event(direction="CALL", outcome="win"),
        _event(direction="CALL", outcome="loss"),
        _event(direction="PUT", outcome="win"),
        _event(direction="PUT", outcome="tie"),
        _event(status=EVENT_PUBLISHED, outcome=None),  # not due yet
        _event(status=EVENT_UNRESOLVED, outcome=None),  # due, unobservable
    ]
    report = build_report(events, source="mt5", payout_ratio=0.80)
    overall = report.overall
    assert overall.total == 6
    assert overall.resolved == 4
    assert overall.pending == 2
    assert (overall.calls, overall.puts) == (2, 2)
    assert (overall.wins, overall.losses, overall.ties) == (2, 1, 1)
    assert overall.win_rate == pytest.approx(2 / 3)
    assert overall.ci_low is not None and overall.ci_high is not None
    assert overall.break_even == pytest.approx(0.5556, abs=1e-4)


def test_slices_by_pair_strategy_and_regime():
    events = [
        _event(pair="EURUSD", strategy="structure", regime="trending", outcome="win"),
        _event(pair="EURUSD", strategy="momentum", regime="ranging", outcome="loss"),
        _event(pair="GBPUSD", strategy="structure", regime="trending", outcome="win"),
    ]
    report = build_report(events, source="mt5", payout_ratio=0.80)
    assert {row.key for row in report.by_pair} == {"EURUSD", "GBPUSD"}
    assert {row.key for row in report.by_strategy} == {"structure", "momentum"}
    assert {row.key for row in report.by_regime} == {"ranging", "trending"}
    eurusd = next(row for row in report.by_pair if row.key == "EURUSD")
    assert eurusd.total == 2 and eurusd.resolved == 2
    assert eurusd.win_rate == pytest.approx(0.5)


def test_rejection_and_suppression_counts_are_reported():
    events = [
        _event(),
        _event(status="REJECTED", outcome=None),
        _event(status="SUPPRESSED", outcome=None),
        _event(status="CANDIDATE", outcome=None),
    ]
    report = build_report(events, source="mt5", payout_ratio=0.80)
    assert report.candidate_events == 4
    assert report.rejected == 1
    assert report.suppressed == 1
    # Only the published/resolved row counts as a signal.
    assert report.overall.total == 1


def test_sources_are_never_pooled():
    live = [_event(pair="EURUSD")]
    synthetic = [_event(pair="GBPUSD")]
    live_report = build_report(live, source="mt5", payout_ratio=0.80)
    synthetic_report = build_report(synthetic, source="synthetic", payout_ratio=0.80)
    assert live_report.overall.total == 1
    assert synthetic_report.overall.total == 1
    assert {row.key for row in live_report.by_pair} == {"EURUSD"}
    assert {row.key for row in synthetic_report.by_pair} == {"GBPUSD"}


def test_render_states_source_and_no_profitability_claim():
    report = build_report([_event()], source="mt5", payout_ratio=0.80)
    text = render_report(report)
    assert "`mt5`" in text
    assert "live MetaTrader 5 data" in text
    assert "no profitability claim" in text.lower()
    assert "break-even" in text.lower()
    synthetic_text = render_report(
        build_report([_event()], source="synthetic", payout_ratio=0.80)
    )
    assert "not real market data" in synthetic_text


def test_empty_report_renders():
    report = build_report([], source="mt5", payout_ratio=0.80)
    assert report.overall.total == 0
    assert report.overall.win_rate is None
    assert "_No data._" in render_report(report)
