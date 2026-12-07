from datetime import timedelta

from binary_bot.storage.models import (
    ConnectionEventRecord,
    MarketSnapshotRecord,
    PerformanceRecord,
    SignalOutcomeRecord,
    SignalRecord,
    StrategyEvaluationRecord,
)
from binary_bot.utils.time_utils import utc_now


def _signal(signal_id="s1", candle="M1-1"):
    now = utc_now()
    return SignalRecord(
        id=signal_id,
        pair="EURUSD",
        direction="CALL",
        status="PUBLISHED",
        signal_time=now,
        candle_time=now,
        candle_id=candle,
        entry_price=1.1,
        strength=0.7,
        supporting_strategies=("structure", "momentum"),
    )


def test_insert_and_query(repos):
    repos.signals.insert(_signal())
    assert repos.signals.count() == 1
    records = repos.signals.list_signals(pair="EURUSD")
    assert records[0].direction == "CALL"
    assert records[0].supporting_strategies == ("structure", "momentum")


def test_duplicate_candle_rejected(repos):
    signal = _signal()
    assert repos.signals.insert_with_evaluations(signal, []) is True
    assert repos.signals.insert_with_evaluations(signal, []) is False


def test_evaluations_persisted(repos):
    signal = _signal()
    evaluation = StrategyEvaluationRecord(
        id="e1",
        signal_id=signal.id,
        pair="EURUSD",
        strategy="structure",
        candle_id=signal.candle_id,
        evaluated_at=utc_now(),
        direction="CALL",
        passed=True,
    )
    repos.signals.insert_with_evaluations(signal, [evaluation])
    assert len(repos.evaluations.list_for_signal(signal.id)) == 1


def test_filters(repos):
    now = utc_now()
    repos.signals.insert(_signal("s1", "M1-1"))
    repos.signals.insert(_signal("s2", "M1-2"))
    assert repos.signals.count(pair="EURUSD") == 2
    assert repos.signals.count(pair="GBPUSD") == 0
    assert repos.signals.list_signals(start=now + timedelta(seconds=1)) == []


def test_snapshots_and_performance(repos):
    now = utc_now()
    repos.snapshots.insert(
        MarketSnapshotRecord("EURUSD", "M1-1", now, bid=1.1, ask=1.1001, price=1.1)
    )
    latest = repos.snapshots.latest("EURUSD")
    assert latest is not None and latest.bid == 1.1
    repos.performance.insert(
        PerformanceRecord(id="p1", scope="backtest", created_at=now, total=10, wins=6)
    )
    assert repos.performance.list()[0].total == 10


def test_connection_events(repos):
    repos.connection_events.insert(ConnectionEventRecord("connected", utc_now()))
    assert len(repos.connection_events.recent()) == 1


def test_outcomes_upsert(repos):
    repos.signals.insert(_signal())
    outcome = SignalOutcomeRecord(id="o1", signal_id="s1", outcome="win")
    repos.outcomes.upsert(outcome)
    assert repos.outcomes.outcome_for("s1").outcome == "win"
    repos.outcomes.upsert(SignalOutcomeRecord(id="o1", signal_id="s1", outcome="loss"))
    assert repos.outcomes.outcome_for("s1").outcome == "loss"


def test_backup_and_restore(db, tmp_path):
    db.execute("INSERT INTO app_config(key, value, updated_at) VALUES ('k','v','now')")
    backup = db.backup(tmp_path / "backup.db")
    assert backup.exists()
    db.restore(backup)
    assert db.query_one("SELECT value FROM app_config WHERE key='k'")["value"] == "v"


def test_database_integrity(db):
    assert db.integrity_check()
