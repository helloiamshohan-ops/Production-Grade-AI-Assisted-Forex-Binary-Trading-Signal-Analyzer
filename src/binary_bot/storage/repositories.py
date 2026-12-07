"""Repository layer over SQLite.

All timestamps are persisted as ISO-8601 UTC strings. JSON columns store
structured evidence. Writes that must be atomic (signal + its strategy
evaluations) go through dedicated transactional methods.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from binary_bot.storage.database import Database
from binary_bot.storage.models import (
    ConnectionEventRecord,
    MarketSnapshotRecord,
    PerformanceRecord,
    ResearchExperimentRecord,
    SignalEventRecord,
    SignalOutcomeRecord,
    SignalRecord,
    StrategyEvaluationEventRecord,
    StrategyEvaluationRecord,
)
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc

log = get_logger("storage.repositories", "db")


def _iso(dt: datetime | None) -> str | None:
    return as_utc(dt).isoformat() if dt is not None else None


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _insert_evaluation_row(
    conn: sqlite3.Connection, record: StrategyEvaluationRecord
) -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO strategy_evaluations
        (id, signal_id, pair, strategy, candle_id, evaluated_at, direction,
         strength, confidence, regime, passed, reason, details)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            record.id,
            record.signal_id,
            record.pair,
            record.strategy,
            record.candle_id,
            _iso(record.evaluated_at),
            record.direction,
            record.strength,
            record.confidence,
            record.regime,
            1 if record.passed else 0,
            record.reason,
            _dump(record.details),
        ),
    )


class SignalRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, record: SignalRecord) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO signals
                (id, pair, direction, status, signal_time_utc, candle_time_utc,
                 candle_id, entry_price, entry_time_utc, expiry_time_utc,
                 triggered_strategy, supporting_strategies, regime, data_quality,
                 strength, explanation, publication_latency_ms, validity, source, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    record.id,
                    record.pair,
                    record.direction,
                    record.status,
                    _iso(record.signal_time),
                    _iso(record.candle_time),
                    record.candle_id,
                    record.entry_price,
                    _iso(record.entry_time),
                    _iso(record.expiry_time),
                    record.triggered_strategy,
                    _dump(list(record.supporting_strategies)),
                    record.regime,
                    record.data_quality,
                    record.strength,
                    record.explanation,
                    record.publication_latency_ms,
                    record.validity,
                    record.source,
                    _iso(record.created_at),
                ),
            )

    def insert_with_evaluations(
        self,
        record: SignalRecord,
        evaluations: Sequence[StrategyEvaluationRecord],
    ) -> bool:
        """Atomically persist a signal and its evaluations.

        Returns True if inserted, False if a signal for the same
        ``(pair, candle_id)`` already existed (idempotent duplicate).
        """
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT id FROM signals WHERE pair = ? AND candle_id = ?",
                (record.pair, record.candle_id),
            ).fetchone()
            if existing:
                log.info("Duplicate signal suppressed for %s %s", record.pair, record.candle_id)
                return False
            conn.execute(
                """
                INSERT INTO signals
                (id, pair, direction, status, signal_time_utc, candle_time_utc,
                 candle_id, entry_price, entry_time_utc, expiry_time_utc,
                 triggered_strategy, supporting_strategies, regime, data_quality,
                 strength, explanation, publication_latency_ms, validity, source, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    record.id,
                    record.pair,
                    record.direction,
                    record.status,
                    _iso(record.signal_time),
                    _iso(record.candle_time),
                    record.candle_id,
                    record.entry_price,
                    _iso(record.entry_time),
                    _iso(record.expiry_time),
                    record.triggered_strategy,
                    _dump(list(record.supporting_strategies)),
                    record.regime,
                    record.data_quality,
                    record.strength,
                    record.explanation,
                    record.publication_latency_ms,
                    record.validity,
                    record.source,
                    _iso(record.created_at),
                ),
            )
            for evaluation in evaluations:
                _insert_evaluation_row(conn, evaluation)
            return True

    def get(self, signal_id: str) -> SignalRecord | None:
        row = self._db.query_one("SELECT * FROM signals WHERE id = ?", (signal_id,))
        return self._row_to_signal(row) if row else None

    def list_signals(
        self,
        *,
        pair: str | None = None,
        strategy: str | None = None,
        direction: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        status: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[SignalRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if pair:
            clauses.append("pair = ?")
            params.append(pair)
        if direction:
            clauses.append("direction = ?")
            params.append(direction)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if start:
            clauses.append("signal_time_utc >= ?")
            params.append(_iso(start))
        if end:
            clauses.append("signal_time_utc <= ?")
            params.append(_iso(end))
        if strategy:
            clauses.append("(triggered_strategy = ? OR supporting_strategies LIKE ?)")
            params.extend([strategy, f'%"{strategy}"%'])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([int(limit), int(offset)])
        rows = self._db.query(
            f"SELECT * FROM signals {where} ORDER BY signal_time_utc DESC LIMIT ? OFFSET ?",
            tuple(params),
        )
        return [self._row_to_signal(row) for row in rows]

    def count(self, *, pair: str | None = None, status: str | None = None) -> int:
        clauses: list[str] = []
        params: list[Any] = []
        if pair:
            clauses.append("pair = ?")
            params.append(pair)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        row = self._db.query_one(f"SELECT COUNT(*) AS n FROM signals {where}", tuple(params))
        return int(row["n"]) if row else 0

    def exists_for_candle(self, pair: str, candle_id: str) -> bool:
        row = self._db.query_one(
            "SELECT 1 FROM signals WHERE pair = ? AND candle_id = ?", (pair, candle_id)
        )
        return row is not None

    def list_expired_unresolved(
        self, now: datetime, *, limit: int = 200
    ) -> list[SignalRecord]:
        """Published signals past expiry that still have no recorded outcome."""
        rows = self._db.query(
            """
            SELECT s.* FROM signals s
            LEFT JOIN signal_outcomes o ON o.signal_id = s.id
            WHERE s.expiry_time_utc IS NOT NULL
              AND s.expiry_time_utc <= ?
              AND o.signal_id IS NULL
            ORDER BY s.expiry_time_utc
            LIMIT ?
            """,
            (_iso(now), int(limit)),
        )
        return [self._row_to_signal(row) for row in rows]

    def recent_candle_ids(self, pair: str, limit: int = 100) -> set[str]:
        rows = self._db.query(
            "SELECT DISTINCT candle_id FROM signals WHERE pair = ? ORDER BY candle_id DESC LIMIT ?",
            (pair, int(limit)),
        )
        return {row["candle_id"] for row in rows}

    def export_rows(self, **filters: Any) -> list[dict[str, Any]]:
        records = self.list_signals(limit=100000, **filters)
        return [self._signal_to_dict(record) for record in records]

    @staticmethod
    def _row_to_signal(row: sqlite3.Row) -> SignalRecord:
        supporting = tuple(json.loads(row["supporting_strategies"] or "[]"))
        return SignalRecord(
            id=row["id"],
            pair=row["pair"],
            direction=row["direction"],
            status=row["status"],
            signal_time=datetime.fromisoformat(row["signal_time_utc"]),
            candle_time=datetime.fromisoformat(row["candle_time_utc"]),
            candle_id=row["candle_id"],
            entry_price=row["entry_price"],
            entry_time=(
                datetime.fromisoformat(row["entry_time_utc"]) if row["entry_time_utc"] else None
            ),
            expiry_time=(
                datetime.fromisoformat(row["expiry_time_utc"]) if row["expiry_time_utc"] else None
            ),
            triggered_strategy=row["triggered_strategy"],
            supporting_strategies=supporting,
            regime=row["regime"],
            data_quality=row["data_quality"],
            strength=row["strength"],
            explanation=row["explanation"],
            publication_latency_ms=row["publication_latency_ms"],
            validity=row["validity"],
            source=row["source"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    @staticmethod
    def _signal_to_dict(record: SignalRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "pair": record.pair,
            "direction": record.direction,
            "status": record.status,
            "signal_time_utc": _iso(record.signal_time),
            "candle_time_utc": _iso(record.candle_time),
            "candle_id": record.candle_id,
            "entry_price": record.entry_price,
            "expiry_time_utc": _iso(record.expiry_time),
            "triggered_strategy": record.triggered_strategy,
            "supporting_strategies": list(record.supporting_strategies),
            "regime": record.regime,
            "data_quality": record.data_quality,
            "strength": record.strength,
            "explanation": record.explanation,
            "publication_latency_ms": record.publication_latency_ms,
            "validity": record.validity,
            "source": record.source,
        }


class StrategyEvaluationRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, record: StrategyEvaluationRecord) -> None:
        with self._db.transaction() as conn:
            _insert_evaluation_row(conn, record)

    def insert_many(self, records: Iterable[StrategyEvaluationRecord]) -> None:
        with self._db.transaction() as conn:
            for record in records:
                _insert_evaluation_row(conn, record)

    def list_for_signal(self, signal_id: str) -> list[StrategyEvaluationRecord]:
        rows = self._db.query(
            "SELECT * FROM strategy_evaluations WHERE signal_id = ? ORDER BY strategy",
            (signal_id,),
        )
        return [self._row_to_record(row) for row in rows]

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> StrategyEvaluationRecord:
        return StrategyEvaluationRecord(
            id=row["id"],
            signal_id=row["signal_id"],
            pair=row["pair"],
            strategy=row["strategy"],
            candle_id=row["candle_id"],
            evaluated_at=datetime.fromisoformat(row["evaluated_at"]),
            direction=row["direction"],
            strength=row["strength"],
            confidence=row["confidence"],
            regime=row["regime"],
            passed=bool(row["passed"]),
            reason=row["reason"],
            details=json.loads(row["details"] or "{}"),
        )


class SnapshotRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, record: MarketSnapshotRecord) -> None:
        self._db.execute(
            """
            INSERT INTO market_snapshots
            (pair, candle_id, bid, ask, price, regime, data_quality, captured_at)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            (
                record.pair,
                record.candle_id,
                record.bid,
                record.ask,
                record.price,
                record.regime,
                record.data_quality,
                _iso(record.captured_at),
            ),
        )

    def latest(self, pair: str) -> MarketSnapshotRecord | None:
        row = self._db.query_one(
            "SELECT * FROM market_snapshots WHERE pair = ? ORDER BY captured_at DESC LIMIT 1",
            (pair,),
        )
        if not row:
            return None
        return MarketSnapshotRecord(
            pair=row["pair"],
            candle_id=row["candle_id"],
            captured_at=datetime.fromisoformat(row["captured_at"]),
            bid=row["bid"],
            ask=row["ask"],
            price=row["price"],
            regime=row["regime"],
            data_quality=row["data_quality"],
        )


class PerformanceRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, record: PerformanceRecord) -> None:
        self._db.execute(
            """
            INSERT OR REPLACE INTO performance_results
            (id, scope, pair, strategy, period_start, period_end, total, calls, puts,
             wins, losses, ties, win_rate, max_losing_streak, sample_size, payout_ratio,
             break_even_win_rate, notes, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                record.id,
                record.scope,
                record.pair,
                record.strategy,
                _iso(record.period_start),
                _iso(record.period_end),
                record.total,
                record.calls,
                record.puts,
                record.wins,
                record.losses,
                record.ties,
                record.win_rate,
                record.max_losing_streak,
                record.sample_size,
                record.payout_ratio,
                record.break_even_win_rate,
                record.notes,
                _iso(record.created_at),
            ),
        )

    def list(self, *, scope: str | None = None, limit: int = 100) -> list[PerformanceRecord]:
        clauses = []
        params: list[Any] = []
        if scope:
            clauses.append("scope = ?")
            params.append(scope)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._db.query(
            f"SELECT * FROM performance_results {where} ORDER BY created_at DESC LIMIT ?",
            tuple(params + [int(limit)]),
        )
        return [
            PerformanceRecord(
                id=row["id"],
                scope=row["scope"],
                pair=row["pair"],
                strategy=row["strategy"],
                period_start=(
                    datetime.fromisoformat(row["period_start"]) if row["period_start"] else None
                ),
                period_end=(
                    datetime.fromisoformat(row["period_end"]) if row["period_end"] else None
                ),
                total=row["total"],
                calls=row["calls"],
                puts=row["puts"],
                wins=row["wins"],
                losses=row["losses"],
                ties=row["ties"],
                win_rate=row["win_rate"],
                max_losing_streak=row["max_losing_streak"],
                sample_size=row["sample_size"],
                payout_ratio=row["payout_ratio"],
                break_even_win_rate=row["break_even_win_rate"],
                notes=row["notes"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]


class ConnectionEventRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, record: ConnectionEventRecord) -> None:
        self._db.execute(
            "INSERT INTO connection_events(event, detail, created_at) VALUES (?,?,?)",
            (record.event, record.detail, _iso(record.created_at)),
        )

    def recent(self, limit: int = 200) -> list[ConnectionEventRecord]:
        rows = self._db.query(
            "SELECT * FROM connection_events ORDER BY id DESC LIMIT ?", (int(limit),)
        )
        return [
            ConnectionEventRecord(
                event=row["event"],
                detail=row["detail"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]


class LogRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, ts: datetime, level: str, category: str, logger_name: str, message: str) -> None:
        self._db.execute(
            "INSERT INTO app_logs(ts, level, category, logger, message) VALUES (?,?,?,?,?)",
            (_iso(ts), level, category, logger_name, message[:2000]),
        )


class ResearchRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, record: ResearchExperimentRecord) -> None:
        self._db.execute(
            """
            INSERT OR REPLACE INTO research_experiments
            (id, name, config, dataset_hash, status, started_at, finished_at,
             result_json, created_at)
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                record.id,
                record.name,
                _dump(record.config),
                record.dataset_hash,
                record.status,
                _iso(record.started_at),
                _iso(record.finished_at),
                _dump(record.result),
                _iso(record.created_at),
            ),
        )

    def list(self, limit: int = 50) -> list[ResearchExperimentRecord]:
        rows = self._db.query(
            "SELECT * FROM research_experiments ORDER BY created_at DESC LIMIT ?", (int(limit),)
        )
        return [
            ResearchExperimentRecord(
                id=row["id"],
                name=row["name"],
                created_at=datetime.fromisoformat(row["created_at"]),
                config=json.loads(row["config"] or "{}"),
                dataset_hash=row["dataset_hash"],
                status=row["status"],
                started_at=(
                    datetime.fromisoformat(row["started_at"]) if row["started_at"] else None
                ),
                finished_at=(
                    datetime.fromisoformat(row["finished_at"]) if row["finished_at"] else None
                ),
                result=json.loads(row["result_json"] or "{}"),
            )
            for row in rows
        ]


class SignalOutcomeRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def upsert(self, record: SignalOutcomeRecord) -> None:
        self._db.execute(
            """
            INSERT INTO signal_outcomes
            (id, signal_id, outcome, resolved_at, reference_price, notes)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(signal_id) DO UPDATE SET
                outcome=excluded.outcome,
                resolved_at=excluded.resolved_at,
                reference_price=excluded.reference_price,
                notes=excluded.notes
            """,
            (
                record.id,
                record.signal_id,
                record.outcome,
                _iso(record.resolved_at),
                record.reference_price,
                record.notes,
            ),
        )

    def outcome_for(self, signal_id: str) -> SignalOutcomeRecord | None:
        row = self._db.query_one(
            "SELECT * FROM signal_outcomes WHERE signal_id = ?", (signal_id,)
        )
        if not row:
            return None
        return SignalOutcomeRecord(
            id=row["id"],
            signal_id=row["signal_id"],
            outcome=row["outcome"],
            resolved_at=(
                datetime.fromisoformat(row["resolved_at"]) if row["resolved_at"] else None
            ),
            reference_price=row["reference_price"],
            notes=row["notes"],
        )

    def list_outcomes(self, *, outcome: str | None = None) -> list[SignalOutcomeRecord]:
        if outcome:
            rows = self._db.query(
                "SELECT * FROM signal_outcomes WHERE outcome = ? ORDER BY resolved_at DESC",
                (outcome,),
            )
        else:
            rows = self._db.query("SELECT * FROM signal_outcomes ORDER BY resolved_at DESC")
        return [
            SignalOutcomeRecord(
                id=row["id"],
                signal_id=row["signal_id"],
                outcome=row["outcome"],
                resolved_at=(
                    datetime.fromisoformat(row["resolved_at"]) if row["resolved_at"] else None
                ),
                reference_price=row["reference_price"],
                notes=row["notes"],
            )
            for row in rows
        ]


class SignalEventRepository:
    """Controlled-beta lifecycle log (one row per candidate boundary)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def insert(self, record: SignalEventRecord) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO signal_events
                (id, pair, candle_id, boundary_utc, cutoff_utc, status, source,
                 direction, strength, confidence, regime, data_quality, reason,
                 triggered_strategy, supporting_strategies, publication_latency_ms,
                 signal_id, entry_price, entry_time_utc, expiry_time_utc,
                 exit_price, exit_time_utc, resolved_at_utc, outcome, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    record.id,
                    record.pair,
                    record.candle_id,
                    _iso(record.boundary),
                    _iso(record.cutoff),
                    record.status,
                    record.source,
                    record.direction,
                    record.strength,
                    record.confidence,
                    record.regime,
                    record.data_quality,
                    record.reason,
                    record.triggered_strategy,
                    _dump(list(record.supporting_strategies)),
                    record.publication_latency_ms,
                    record.signal_id,
                    record.entry_price,
                    _iso(record.entry_time),
                    _iso(record.expiry_time),
                    record.exit_price,
                    _iso(record.exit_time),
                    _iso(record.resolved_at),
                    record.outcome,
                    _iso(record.created_at),
                ),
            )

    def update_publication(
        self,
        event_id: str,
        *,
        signal_id: str,
        publication_latency_ms: float,
        entry_price: float,
        entry_time: datetime,
        expiry_time: datetime,
    ) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE signal_events
                SET status = ?, signal_id = ?, publication_latency_ms = ?,
                    entry_price = ?, entry_time_utc = ?, expiry_time_utc = ?
                WHERE id = ?
                """,
                (
                    "PUBLISHED",
                    signal_id,
                    float(publication_latency_ms),
                    float(entry_price),
                    _iso(entry_time),
                    _iso(expiry_time),
                    event_id,
                ),
            )

    def update_rejection(self, event_id: str, *, status: str, reason: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE signal_events SET status = ?, reason = ? WHERE id = ?",
                (status, reason, event_id),
            )

    def update_outcome(
        self,
        signal_id: str,
        *,
        outcome: str,
        exit_price: float,
        exit_time: datetime,
        resolved_at: datetime,
    ) -> bool:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE signal_events
                SET status = ?, outcome = ?, exit_price = ?,
                    exit_time_utc = ?, resolved_at_utc = ?
                WHERE signal_id = ?
                """,
                (
                    "RESOLVED",
                    outcome,
                    float(exit_price),
                    _iso(exit_time),
                    _iso(resolved_at),
                    signal_id,
                ),
            )
            return cursor.rowcount > 0

    def mark_unresolved(self, signal_id: str, *, checked_at: datetime) -> bool:
        """Flag a published signal that is past expiry but unobservable."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE signal_events
                SET status = ?, resolved_at_utc = ?,
                    reason = 'no observable tick at or after expiry yet'
                WHERE signal_id = ? AND status = ?
                """,
                ("UNRESOLVED", _iso(checked_at), signal_id, "PUBLISHED"),
            )
            return cursor.rowcount > 0

    def get(self, event_id: str) -> SignalEventRecord | None:
        row = self._db.query_one("SELECT * FROM signal_events WHERE id = ?", (event_id,))
        return self._row_to_event(row) if row else None

    def list_events(
        self,
        *,
        pair: str | None = None,
        status: str | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 5000,
        offset: int = 0,
    ) -> list[SignalEventRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if pair:
            clauses.append("pair = ?")
            params.append(pair)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if source:
            clauses.append("source = ?")
            params.append(source)
        if start:
            clauses.append("boundary_utc >= ?")
            params.append(_iso(start))
        if end:
            clauses.append("boundary_utc <= ?")
            params.append(_iso(end))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([int(limit), int(offset)])
        rows = self._db.query(
            f"SELECT * FROM signal_events {where} ORDER BY boundary_utc DESC LIMIT ? OFFSET ?",
            tuple(params),
        )
        return [self._row_to_event(row) for row in rows]

    def count_by_status(self, *, source: str | None = None) -> dict[str, int]:
        clauses: list[str] = []
        params: list[Any] = []
        if source:
            clauses.append("source = ?")
            params.append(source)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._db.query(
            f"SELECT status, COUNT(*) AS n FROM signal_events {where} GROUP BY status",
            tuple(params),
        )
        return {row["status"]: int(row["n"]) for row in rows}

    def distinct_sources(self) -> list[str]:
        rows = self._db.query(
            "SELECT DISTINCT source FROM signal_events ORDER BY source"
        )
        return [row["source"] for row in rows]

    def export_rows(
        self,
        *,
        pair: str | None = None,
        status: str | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100000,
    ) -> list[dict[str, Any]]:
        """Return beta events as flat dictionaries for CSV/JSON export."""
        return [self._event_to_dict(event) for event in self.list_events(
            pair=pair,
            status=status,
            source=source,
            start=start,
            end=end,
            limit=limit,
        )]

    @staticmethod
    def _event_to_dict(event: SignalEventRecord) -> dict[str, Any]:
        return {
            "id": event.id,
            "pair": event.pair,
            "candle_id": event.candle_id,
            "boundary_utc": _iso(event.boundary),
            "cutoff_utc": _iso(event.cutoff),
            "status": event.status,
            "source": event.source,
            "created_at": _iso(event.created_at),
            "direction": event.direction,
            "strength": event.strength,
            "confidence": event.confidence,
            "regime": event.regime,
            "data_quality": event.data_quality,
            "reason": event.reason,
            "triggered_strategy": event.triggered_strategy,
            "supporting_strategies": list(event.supporting_strategies),
            "publication_latency_ms": event.publication_latency_ms,
            "signal_id": event.signal_id,
            "entry_price": event.entry_price,
            "entry_time_utc": _iso(event.entry_time),
            "expiry_time_utc": _iso(event.expiry_time),
            "exit_price": event.exit_price,
            "exit_time_utc": _iso(event.exit_time),
            "resolved_at_utc": _iso(event.resolved_at),
            "outcome": event.outcome,
        }

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> SignalEventRecord:
        return SignalEventRecord(
            id=row["id"],
            pair=row["pair"],
            candle_id=row["candle_id"],
            boundary=datetime.fromisoformat(row["boundary_utc"]),
            cutoff=datetime.fromisoformat(row["cutoff_utc"]),
            status=row["status"],
            source=row["source"],
            created_at=datetime.fromisoformat(row["created_at"]),
            direction=row["direction"],
            strength=row["strength"],
            confidence=row["confidence"],
            regime=row["regime"],
            data_quality=row["data_quality"],
            reason=row["reason"],
            triggered_strategy=row["triggered_strategy"],
            supporting_strategies=tuple(json.loads(row["supporting_strategies"] or "[]")),
            publication_latency_ms=row["publication_latency_ms"],
            signal_id=row["signal_id"],
            entry_price=row["entry_price"],
            entry_time=(
                datetime.fromisoformat(row["entry_time_utc"])
                if row["entry_time_utc"]
                else None
            ),
            expiry_time=(
                datetime.fromisoformat(row["expiry_time_utc"])
                if row["expiry_time_utc"]
                else None
            ),
            exit_price=row["exit_price"],
            exit_time=(
                datetime.fromisoformat(row["exit_time_utc"]) if row["exit_time_utc"] else None
            ),
            resolved_at=(
                datetime.fromisoformat(row["resolved_at_utc"])
                if row["resolved_at_utc"]
                else None
            ),
            outcome=row["outcome"],
        )


class StrategyEvaluationEventRepository:
    """Per-boundary strategy evaluations for the controlled-beta log."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def insert_many(self, records: Iterable[StrategyEvaluationEventRecord]) -> None:
        with self._db.transaction() as conn:
            for record in records:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO strategy_evaluation_events
                    (id, event_id, pair, candle_id, strategy, evaluated_at_utc,
                     direction, strength, confidence, regime, sample_size,
                     passed, reason, details)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        record.id,
                        record.event_id,
                        record.pair,
                        record.candle_id,
                        record.strategy,
                        _iso(record.evaluated_at),
                        record.direction,
                        record.strength,
                        record.confidence,
                        record.regime,
                        int(record.sample_size),
                        1 if record.passed else 0,
                        record.reason,
                        _dump(record.details),
                    ),
                )

    def list_for_event(self, event_id: str) -> list[StrategyEvaluationEventRecord]:
        rows = self._db.query(
            "SELECT * FROM strategy_evaluation_events WHERE event_id = ? ORDER BY strategy",
            (event_id,),
        )
        return [self._row_to_record(row) for row in rows]

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> StrategyEvaluationEventRecord:
        return StrategyEvaluationEventRecord(
            id=row["id"],
            event_id=row["event_id"],
            pair=row["pair"],
            candle_id=row["candle_id"],
            strategy=row["strategy"],
            evaluated_at=datetime.fromisoformat(row["evaluated_at_utc"]),
            direction=row["direction"],
            strength=row["strength"],
            confidence=row["confidence"],
            regime=row["regime"],
            sample_size=int(row["sample_size"]),
            passed=bool(row["passed"]),
            reason=row["reason"],
            details=json.loads(row["details"] or "{}"),
        )


class RepositorySet:
    """Convenience container wiring all repositories to one database."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.signals = SignalRepository(db)
        self.evaluations = StrategyEvaluationRepository(db)
        self.events = SignalEventRepository(db)
        self.evaluation_events = StrategyEvaluationEventRepository(db)
        self.snapshots = SnapshotRepository(db)
        self.performance = PerformanceRepository(db)
        self.connection_events = ConnectionEventRepository(db)
        self.logs = LogRepository(db)
        self.research = ResearchRepository(db)
        self.outcomes = SignalOutcomeRepository(db)
