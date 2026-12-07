"""Time utilities.

Canonical internal time is **UTC** as a timezone-aware ``datetime``. MT5
terminals encode times either as absolute UTC epochs or as the broker server's
wall clock expressed as a Unix-shaped epoch; the connector detects the mode and
normalises everything to UTC (see ``binary_bot.data.mt5_connector``). Windows
local time is used **only for display** and is never stored or compared.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, tzinfo

M1 = timedelta(minutes=1)
M5 = timedelta(minutes=5)
H1 = timedelta(hours=1)
D1 = timedelta(days=1)


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime) -> datetime:
    """Normalise any datetime to UTC.

    Naive datetimes are assumed to already represent UTC (this is deliberate:
    silently attaching local time would corrupt candle alignment).
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_local(dt: datetime, tz: tzinfo | None = None) -> datetime:
    """Convert a UTC datetime to a local timezone for display only.

    ``tz`` is a ``tzinfo`` (e.g. ``zoneinfo.ZoneInfo``); defaults to the
    system local timezone (Windows local time in production).
    """
    return as_utc(dt).astimezone(tz) if tz is not None else as_utc(dt).astimezone()


def format_local(dt: datetime, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    return to_local(dt).strftime(fmt)


def format_utc(dt: datetime, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    return as_utc(dt).strftime(fmt)


def floor_minute(dt: datetime) -> datetime:
    """Truncate to the start of the minute (M1 candle open)."""
    dt = as_utc(dt)
    return dt.replace(second=0, microsecond=0)


def next_minute_boundary(dt: datetime) -> datetime:
    return floor_minute(dt) + M1


def minute_index(dt: datetime) -> int:
    """Number of M1 boundaries since the Unix epoch (stable candle id base)."""
    return int(as_utc(dt).timestamp() // 60)


def candle_id(dt: datetime) -> str:
    """Unique, human-readable candle identifier for an M1 open time."""
    return f"M1-{floor_minute(dt):%Y%m%dT%H%M}Z"


def seconds_until_next_boundary(now: datetime | None = None) -> float:
    now = utc_now() if now is None else as_utc(now)
    return (next_minute_boundary(now) - now).total_seconds()


def is_stale(dt: datetime, max_age: timedelta, *, now: datetime | None = None) -> bool:
    reference = utc_now() if now is None else as_utc(now)
    return (reference - as_utc(dt)) > max_age


def parse_iso8601(text: str) -> datetime:
    """Parse an ISO-8601 timestamp to an aware UTC datetime."""
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return as_utc(dt)
