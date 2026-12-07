"""SQLite database manager.

Uses WAL mode, foreign keys, busy timeout, and short-lived per-operation
connections so the object can be shared across threads safely. Every write is
explicitly transactional; a failed publication is rolled back.
"""

from __future__ import annotations

import shutil
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

from binary_bot.core.exceptions import DatabaseError, MigrationError
from binary_bot.storage.migrations import SCHEMA_VERSION, apply_migrations
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import utc_now

log = get_logger("storage.database", "db")


class Database:
    """Thread-safe SQLite access layer."""

    def __init__(
        self,
        path: Path | str,
        *,
        busy_timeout_ms: int = 5000,
        initialize: bool = True,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.busy_timeout_ms = busy_timeout_ms
        self._lock = threading.RLock()
        self._local = threading.local()
        if initialize:
            self.initialize()

    # -- connection handling ------------------------------------------------ #
    def _new_connection(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(
                self.path,
                timeout=self.busy_timeout_ms / 1000.0,
                check_same_thread=False,
                isolation_level=None,  # autocommit; we manage transactions
            )
        except sqlite3.Error as exc:
            raise DatabaseError(f"Cannot open database at {self.path}", detail=str(exc)) from exc
        try:
            conn.row_factory = sqlite3.Row
            conn.execute(f"PRAGMA busy_timeout = {int(self.busy_timeout_ms)}")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
        except sqlite3.Error as exc:
            with suppress(sqlite3.Error):
                conn.close()
            raise DatabaseError(
                f"Database at {self.path} is not a usable SQLite database",
                detail=str(exc),
            ) from exc
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._new_connection()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Serialized transaction (BEGIN IMMEDIATE) with commit/rollback."""
        with self._lock:
            conn = self._new_connection()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
            except Exception:
                conn.rollback()
                raise
            else:
                conn.commit()
            finally:
                conn.close()

    # -- lifecycle ----------------------------------------------------------- #
    def initialize(self) -> int:
        with self.transaction() as conn:
            try:
                version = apply_migrations(conn, logger=log)
            except Exception as exc:
                raise MigrationError("Failed to apply migrations", detail=str(exc)) from exc
        log.info("Database initialised at %s (schema v%s)", self.path, version)
        return version

    def integrity_check(self) -> bool:
        with self.connection() as conn:
            row = conn.execute("PRAGMA integrity_check").fetchone()
        ok = bool(row and row[0] == "ok")
        if not ok:
            log.error("Database integrity check failed: %s", row[0] if row else "no result")
        return ok

    def schema_version(self) -> int:
        with self.connection() as conn:
            try:
                row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            except sqlite3.Error:
                return 0
        return int(row[0]) if row and row[0] is not None else 0

    def requires_migration(self) -> bool:
        return self.schema_version() < SCHEMA_VERSION

    # -- backup / restore ---------------------------------------------------- #
    def backup(self, destination: Path | str | None = None) -> Path:
        dest = Path(destination) if destination else self.path.parent / f"backup_{utc_now():%Y%m%dT%H%M%SZ}.db"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as source:
            target = sqlite3.connect(dest)
            try:
                with target:
                    source.backup(target)
            finally:
                target.close()
        log.info("Database backed up to %s", dest)
        return dest

    def restore(self, source: Path | str) -> None:
        src = Path(source)
        if not src.exists():
            raise DatabaseError(f"Backup not found: {src}")
        # Validate the backup before replacing the live database.
        probe = sqlite3.connect(src)
        try:
            row = probe.execute("PRAGMA integrity_check").fetchone()
        finally:
            probe.close()
        if not row or row[0] != "ok":
            raise DatabaseError(f"Backup failed integrity check: {src}")
        with self._lock:
            shutil.copy2(src, self.path)
        log.warning("Database restored from %s", src)

    # -- maintenance --------------------------------------------------------- #
    def trim(self, retention_days: int) -> dict[str, int]:
        """Delete rows older than the retention window. Returns deleted counts."""
        cutoff = (utc_now() - __import__("datetime").timedelta(days=retention_days)).isoformat()
        counts: dict[str, int] = {}
        statements = {
            "market_snapshots": "DELETE FROM market_snapshots WHERE captured_at < ?",
            "app_logs": "DELETE FROM app_logs WHERE ts < ?",
            "connection_events": "DELETE FROM connection_events WHERE created_at < ?",
            "signals": "DELETE FROM signals WHERE created_at < ?",
            "strategy_evaluations": (
                "DELETE FROM strategy_evaluations WHERE evaluated_at < ?"
            ),
            "signal_events": "DELETE FROM signal_events WHERE created_at < ?",
            "strategy_evaluation_events": (
                "DELETE FROM strategy_evaluation_events WHERE evaluated_at_utc < ?"
            ),
        }
        with self.transaction() as conn:
            for table, statement in statements.items():
                cursor = conn.execute(statement, (cutoff,))
                counts[table] = cursor.rowcount
        with self.connection() as conn:
            conn.execute("VACUUM")
        log.info("Retention trim complete: %s", counts)
        return counts

    # -- low-level helpers --------------------------------------------------- #
    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self.transaction() as conn:
            cursor = conn.execute(sql, tuple(params))
            return cursor.rowcount

    def executemany(self, sql: str, params: Sequence[Sequence[Any]]) -> int:
        with self.transaction() as conn:
            cursor = conn.executemany(sql, [tuple(p) for p in params])
            return cursor.rowcount

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self.connection() as conn:
            return list(conn.execute(sql, tuple(params)).fetchall())

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def close(self) -> None:
        # Connections are per-operation; nothing persistent to close.
        log.debug("Database handle released")
