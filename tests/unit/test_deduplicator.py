from datetime import UTC, datetime, timedelta

from binary_bot.signals.deduplicator import Deduplicator


def test_first_publication_allowed(repos):
    dedup = Deduplicator(repos.signals)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert dedup.check("EURUSD", "M1-1", now) is None


def test_duplicate_candle_blocked(repos):
    dedup = Deduplicator(repos.signals)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    dedup.record("EURUSD", "M1-1", now)
    assert dedup.check("EURUSD", "M1-1", now) is not None


def test_cooldown_does_not_span_candles(repos):
    dedup = Deduplicator(repos.signals, cooldown=timedelta(seconds=60))
    first = datetime(2026, 1, 1, tzinfo=UTC)
    dedup.record("EURUSD", "M1-1", first)
    later = first + timedelta(minutes=2)
    assert dedup.check("EURUSD", "M1-3", later) is None


def test_different_symbols_independent(repos):
    dedup = Deduplicator(repos.signals)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    dedup.record("EURUSD", "M1-1", now)
    assert dedup.check("GBPUSD", "M1-1", now) is None


def test_persisted_duplicate_blocked_after_restart(repos):
    from binary_bot.storage.models import SignalRecord
    from binary_bot.utils.time_utils import utc_now

    now = utc_now()
    repos.signals.insert(
        SignalRecord(
            id="s1",
            pair="EURUSD",
            direction="CALL",
            status="PUBLISHED",
            signal_time=now,
            candle_time=now,
            candle_id="M1-1",
        )
    )
    dedup = Deduplicator(repos.signals)
    assert dedup.check("EURUSD", "M1-1", now) is not None
