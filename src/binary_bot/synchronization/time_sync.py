"""Broker server time vs UTC reconciliation.

MT5 reports server time. Candle truth is derived from it. This module tracks
the offset between the broker server clock and UTC so candle boundaries can be
computed consistently and a drifting/incorrect server clock is surfaced.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, utc_now

log = get_logger("synchronization.time_sync", "sync")


@dataclass(slots=True)
class TimeSyncStatus:
    server_offset_hours: float | None
    measured_drift_seconds: float | None
    last_server_time: datetime | None
    last_checked: datetime | None
    healthy: bool
    reason: str | None = None


class TimeSynchronizer:
    """Compares an externally supplied server time with the local UTC clock."""

    def __init__(self, *, max_drift: timedelta = timedelta(seconds=30)) -> None:
        self._max_drift = max_drift
        self._offset_hours: float | None = None
        self._drift: float | None = None
        self._last_server: datetime | None = None
        self._last_checked: datetime | None = None
        self._healthy = False
        self._reason: str | None = "not measured"
        self._lock = threading.Lock()

    def update(self, server_time: datetime, *, claimed_offset_hours: float | None = None) -> TimeSyncStatus:
        """Feed an observed server time.

        If ``claimed_offset_hours`` is provided (from terminal info), it is
        trusted as the configured offset; the measured drift is still recorded
        for monitoring.
        """
        server_utc = as_utc(server_time)
        local = utc_now()
        measured_offset_hours = (server_utc - local).total_seconds() / 3600.0
        drift = (local - server_utc).total_seconds()
        with self._lock:
            self._offset_hours = (
                float(claimed_offset_hours)
                if claimed_offset_hours is not None
                else measured_offset_hours
            )
            self._drift = drift
            self._last_server = server_utc
            self._last_checked = local
            if abs(drift) > self._max_drift.total_seconds():
                self._healthy = False
                self._reason = f"server clock drift {drift:.1f}s exceeds {self._max_drift.total_seconds():.0f}s"
                log.warning(self._reason)
            else:
                self._healthy = True
                self._reason = None
        return self.status

    @property
    def offset_hours(self) -> float | None:
        with self._lock:
            return self._offset_hours

    @property
    def status(self) -> TimeSyncStatus:
        with self._lock:
            return TimeSyncStatus(
                server_offset_hours=self._offset_hours,
                measured_drift_seconds=self._drift,
                last_server_time=self._last_server,
                last_checked=self._last_checked,
                healthy=self._healthy,
                reason=self._reason,
            )

    def server_to_utc(self, server_time: datetime) -> datetime:
        offset = self.offset_hours
        if offset is None:
            return as_utc(server_time)
        return as_utc(server_time - timedelta(hours=offset))
