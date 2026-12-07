"""Latency measurement for signal preparation and publication."""

from __future__ import annotations

import statistics
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta

from binary_bot.utils.logging import get_logger

log = get_logger("synchronization.latency_monitor", "sync")


@dataclass(slots=True)
class LatencySample:
    symbol: str
    boundary: datetime
    prepared_at: datetime
    published_at: datetime
    observed_candle_time: datetime
    price_observed_at: datetime | None
    expected_boundary: datetime

    @property
    def publication_latency(self) -> timedelta:
        return self.published_at - self.expected_boundary

    @property
    def preparation_latency(self) -> timedelta:
        return self.prepared_at - (
            self.expected_boundary - timedelta(seconds=1)
        )


class LatencyMonitor:
    """Rolling latency statistics per symbol."""

    def __init__(self, *, window: int = 200) -> None:
        self._samples: dict[str, deque[LatencySample]] = {}
        self._window = window
        self._lock = threading.Lock()

    def record(self, sample: LatencySample) -> None:
        with self._lock:
            bucket = self._samples.setdefault(sample.symbol, deque(maxlen=self._window))
            bucket.append(sample)

    def stats(self, symbol: str | None = None) -> dict[str, float]:
        with self._lock:
            samples = (
                [s for bucket in self._samples.values() for s in bucket]
                if symbol is None
                else list(self._samples.get(symbol, ()))
            )
        if not samples:
            return {
                "count": 0,
                "p50_ms": 0.0,
                "p95_ms": 0.0,
                "max_ms": 0.0,
                "mean_ms": 0.0,
            }
        latencies = [max(0.0, s.publication_latency.total_seconds() * 1000.0) for s in samples]
        ordered = sorted(latencies)
        p95_index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
        return {
            "count": len(ordered),
            "p50_ms": statistics.median(ordered),
            "p95_ms": ordered[p95_index],
            "max_ms": max(ordered),
            "mean_ms": statistics.fmean(ordered),
        }

    def recent(self, symbol: str, limit: int = 20) -> list[LatencySample]:
        with self._lock:
            return list(self._samples.get(symbol, ()))[-limit:]

    def reset(self) -> None:
        with self._lock:
            self._samples.clear()
