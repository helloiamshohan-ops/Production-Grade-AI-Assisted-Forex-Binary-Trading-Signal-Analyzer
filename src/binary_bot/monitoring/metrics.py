"""In-process metrics registry (counters, gauges, timers)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import asdict, dataclass


@dataclass(slots=True)
class TimerStats:
    count: int
    mean_ms: float
    max_ms: float


class MetricsRegistry:
    def __init__(self) -> None:
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, float] = {}
        self._timers: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def incr(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] += amount

    def gauge(self, name: str, value: float) -> None:
        with self._lock:
            self._gauges[name] = float(value)

    def timer(self, name: str, elapsed_ms: float, *, window: int = 200) -> None:
        with self._lock:
            bucket = self._timers.setdefault(name, deque(maxlen=window))
            bucket.append(float(elapsed_ms))

    def timeit(self, name: str):
        """Context manager measuring wall time."""
        import contextlib

        @contextlib.contextmanager
        def _timer():
            start = time.perf_counter()
            try:
                yield
            finally:
                self.timer(name, (time.perf_counter() - start) * 1000.0)

        return _timer()

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            timers: dict[str, TimerStats] = {}
            for name, samples in self._timers.items():
                if samples:
                    timers[name] = TimerStats(
                        count=len(samples),
                        mean_ms=sum(samples) / len(samples),
                        max_ms=max(samples),
                    )
            return {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "timers": {name: asdict(stats) for name, stats in timers.items()},
            }
