"""Versioned SQLite schema migrations.

Migrations are plain SQL applied in order and recorded in ``schema_version``.
Each migration is idempotent from the perspective of the runner (the runner
only applies migrations with a higher version than the stored maximum).
"""

from __future__ import annotations

from dataclasses import dataclass

from binary_bot.utils.time_utils import utc_now

SCHEMA_VERSION = 2


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_schema",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS symbols (
                canonical TEXT PRIMARY KEY,
                broker_symbol TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS signals (
                id TEXT PRIMARY KEY,
                pair TEXT NOT NULL,
                direction TEXT NOT NULL,
                status TEXT NOT NULL,
                signal_time_utc TEXT NOT NULL,
                candle_time_utc TEXT NOT NULL,
                candle_id TEXT NOT NULL,
                entry_price REAL,
                entry_time_utc TEXT,
                expiry_time_utc TEXT,
                triggered_strategy TEXT,
                supporting_strategies TEXT,
                regime TEXT,
                data_quality REAL,
                strength REAL,
                explanation TEXT,
                publication_latency_ms REAL,
                validity TEXT,
                source TEXT NOT NULL DEFAULT 'mt5',
                created_at TEXT NOT NULL,
                UNIQUE(pair, candle_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS strategy_evaluations (
                id TEXT PRIMARY KEY,
                signal_id TEXT,
                pair TEXT NOT NULL,
                strategy TEXT NOT NULL,
                candle_id TEXT NOT NULL,
                evaluated_at TEXT NOT NULL,
                direction TEXT,
                strength REAL,
                confidence REAL,
                regime TEXT,
                passed INTEGER NOT NULL DEFAULT 0,
                reason TEXT,
                details TEXT,
                FOREIGN KEY (signal_id) REFERENCES signals(id) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS market_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pair TEXT NOT NULL,
                candle_id TEXT NOT NULL,
                bid REAL,
                ask REAL,
                price REAL,
                regime TEXT,
                data_quality REAL,
                captured_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS performance_results (
                id TEXT PRIMARY KEY,
                scope TEXT NOT NULL,
                pair TEXT,
                strategy TEXT,
                period_start TEXT,
                period_end TEXT,
                total INTEGER NOT NULL DEFAULT 0,
                calls INTEGER NOT NULL DEFAULT 0,
                puts INTEGER NOT NULL DEFAULT 0,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                ties INTEGER NOT NULL DEFAULT 0,
                win_rate REAL,
                max_losing_streak INTEGER NOT NULL DEFAULT 0,
                sample_size INTEGER NOT NULL DEFAULT 0,
                payout_ratio REAL,
                break_even_win_rate REAL,
                notes TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS connection_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event TEXT NOT NULL,
                detail TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                level TEXT NOT NULL,
                category TEXT,
                logger TEXT,
                message TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS research_experiments (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                config TEXT,
                dataset_hash TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                started_at TEXT,
                finished_at TEXT,
                result_json TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS signal_outcomes (
                id TEXT PRIMARY KEY,
                signal_id TEXT NOT NULL UNIQUE,
                outcome TEXT NOT NULL,
                resolved_at TEXT,
                reference_price REAL,
                notes TEXT,
                FOREIGN KEY (signal_id) REFERENCES signals(id) ON DELETE CASCADE
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_signals_pair_time ON signals(pair, signal_time_utc)",
            "CREATE INDEX IF NOT EXISTS idx_signals_candle ON signals(candle_id)",
            "CREATE INDEX IF NOT EXISTS idx_eval_signal ON strategy_evaluations(signal_id)",
            "CREATE INDEX IF NOT EXISTS idx_eval_pair ON strategy_evaluations(pair, evaluated_at)",
            "CREATE INDEX IF NOT EXISTS idx_snapshots_pair ON market_snapshots(pair, captured_at)",
            "CREATE INDEX IF NOT EXISTS idx_perf_scope ON performance_results(scope, pair, strategy)",
            "CREATE INDEX IF NOT EXISTS idx_conn_time ON connection_events(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_logs_ts ON app_logs(ts)",
            "CREATE INDEX IF NOT EXISTS idx_research_status ON research_experiments(status)",
        ),
    ),
    Migration(
        version=2,
        name="beta_signal_event_log",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS signal_events (
                id TEXT PRIMARY KEY,
                pair TEXT NOT NULL,
                candle_id TEXT NOT NULL,
                boundary_utc TEXT NOT NULL,
                cutoff_utc TEXT NOT NULL,
                status TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'mt5',
                direction TEXT,
                strength REAL,
                confidence REAL,
                regime TEXT,
                data_quality REAL,
                reason TEXT,
                triggered_strategy TEXT,
                supporting_strategies TEXT,
                publication_latency_ms REAL,
                signal_id TEXT,
                entry_price REAL,
                entry_time_utc TEXT,
                expiry_time_utc TEXT,
                exit_price REAL,
                exit_time_utc TEXT,
                resolved_at_utc TEXT,
                outcome TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS strategy_evaluation_events (
                id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL,
                pair TEXT NOT NULL,
                candle_id TEXT NOT NULL,
                strategy TEXT NOT NULL,
                evaluated_at_utc TEXT NOT NULL,
                direction TEXT,
                strength REAL,
                confidence REAL,
                regime TEXT,
                sample_size INTEGER NOT NULL DEFAULT 0,
                passed INTEGER NOT NULL DEFAULT 0,
                reason TEXT,
                details TEXT
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_events_pair ON signal_events(pair, boundary_utc)",
            "CREATE INDEX IF NOT EXISTS idx_events_status ON signal_events(status)",
            "CREATE INDEX IF NOT EXISTS idx_events_source ON signal_events(source)",
            "CREATE INDEX IF NOT EXISTS idx_events_signal ON signal_events(signal_id)",
            "CREATE INDEX IF NOT EXISTS idx_strat_ev_event ON strategy_evaluation_events(event_id)",
            "CREATE INDEX IF NOT EXISTS idx_strat_ev_pair ON strategy_evaluation_events(pair, candle_id)",
        ),
    ),
)


def apply_migrations(conn, *, logger=None) -> int:
    """Apply all pending migrations. Returns the resulting schema version."""
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'"
    ).fetchone()
    if table_exists:
        cursor = conn.execute("SELECT MAX(version) FROM schema_version")
        row = cursor.fetchone()
        current = int(row[0]) if row and row[0] is not None else 0
    else:
        current = 0

    applied = current
    for migration in MIGRATIONS:
        if migration.version <= current:
            continue
        for statement in migration.statements:
            conn.execute(statement)
        conn.execute(
            "INSERT INTO schema_version(version, name, applied_at) VALUES (?, ?, ?)",
            (migration.version, migration.name, utc_now().isoformat()),
        )
        applied = migration.version
        if logger:
            logger.info("Applied migration %s (%s)", migration.version, migration.name)
    conn.commit()
    return applied
