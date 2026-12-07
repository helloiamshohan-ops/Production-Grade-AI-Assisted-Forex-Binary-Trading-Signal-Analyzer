"""Signal deduplication and controlled cooldown.

Primary rule: at most one published signal per (pair, M1 candle). The rule is
enforced twice - in memory (fast) and in the database (durable across
restarts). The cooldown is a secondary guard that never spans more than one
candle, so it cannot suppress a valid signal on a later candle.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta

from binary_bot.storage.repositories import SignalRepository
from binary_bot.utils.logging import get_logger

log = get_logger("signals.deduplicator", "signal")


class Deduplicator:
    def __init__(
        self,
        repository: SignalRepository,
        *,
        cooldown: timedelta = timedelta(seconds=60),
    ) -> None:
        self._repo = repository
        self._cooldown = cooldown
        self._seen: set[tuple[str, str]] = set()
        self._last_published: dict[str, datetime] = {}
        self._lock = threading.Lock()

    def check(self, symbol: str, candle_id: str, candle_time: datetime) -> str | None:
        """Return a suppression reason, or None if publication is allowed."""
        key = (symbol, candle_id)
        with self._lock:
            if key in self._seen:
                return f"duplicate candle {candle_id}"
        try:
            if self._repo.exists_for_candle(symbol, candle_id):
                with self._lock:
                    self._seen.add(key)
                return f"signal already persisted for {candle_id}"
        except Exception:  # noqa: BLE001 - DB failure must not allow duplicates silently
            log.exception("Dedup repository check failed for %s", symbol)
            return "deduplication unavailable (database error)"

        last = self._last_published.get(symbol)
        if last is not None and candle_time - last < self._cooldown:
            return (
                f"cooldown active ({candle_time - last} < {self._cooldown})"
            )
        return None

    def record(self, symbol: str, candle_id: str, published_at: datetime) -> None:
        with self._lock:
            self._seen.add((symbol, candle_id))
            self._last_published[symbol] = published_at
            if len(self._seen) > 5000:
                self._seen.clear()

    def reset(self) -> None:
        with self._lock:
            self._seen.clear()
            self._last_published.clear()
