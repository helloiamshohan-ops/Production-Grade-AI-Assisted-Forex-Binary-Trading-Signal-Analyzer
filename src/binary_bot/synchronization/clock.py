"""Clock abstractions and system-clock change detection."""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta

from binary_bot.utils.time_utils import utc_now


class Clock(ABC):
    """A monotonic-ish source of UTC time."""

    @abstractmethod
    def now(self) -> datetime:
        """Current time (UTC, timezone-aware)."""

    @property
    @abstractmethod
    def name(self) -> str:
        ...


class SystemClock(Clock):
    name = "system"

    def now(self) -> datetime:
        return utc_now()


class SimulatedClock(Clock):
    """Deterministic clock for tests and replay."""

    name = "simulated"

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 1, 1, tzinfo=__import__("datetime").timezone.utc)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now = self._now + delta

    def set(self, value: datetime) -> None:
        self._now = value


class ClockMonitor:
    """Detects discontinuous changes in the Windows wall clock.

    A jump (NTP sync, manual change, DST) invalidates sleep-based scheduling, so
    the monitor exposes the delta and the scheduler re-anchors.
    """

    def __init__(self, *, tolerance: timedelta = timedelta(seconds=2.0)) -> None:
        self._tolerance = tolerance
        self._last_wall: float | None = None
        self._last_mono: float | None = None
        self._lock = threading.Lock()
        self.last_jump: timedelta | None = None

    def sample(self) -> timedelta | None:
        """Return the detected jump since the previous sample, if any."""
        wall = time.time()
        mono = time.monotonic()
        with self._lock:
            if self._last_wall is None or self._last_mono is None:
                self._last_wall, self._last_mono = wall, mono
                return None
            expected = wall + (mono - self._last_mono)
            delta = timedelta(seconds=wall - expected)
            self._last_wall, self._last_mono = wall, mono
        if abs(delta) > self._tolerance:
            self.last_jump = delta
            return delta
        return None

    def reset(self) -> None:
        with self._lock:
            self._last_wall = None
            self._last_mono = None
            self.last_jump = None
