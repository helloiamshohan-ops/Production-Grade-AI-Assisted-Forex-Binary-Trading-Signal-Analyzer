"""Diagnostics: why something did not happen, and exportable reports."""

from __future__ import annotations

import json
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from binary_bot.utils.logging import get_logger
from binary_bot.utils.paths import get_diagnostics_dir
from binary_bot.utils.time_utils import utc_now

log = get_logger("monitoring.diagnostics", "app")


@dataclass(slots=True)
class DiagnosticEntry:
    category: str
    message: str
    created_at: datetime
    context: dict[str, object] = field(default_factory=dict)


class DiagnosticsCollector:
    """Collects suppression reasons and component diagnostics for the GUI."""

    def __init__(self, *, max_entries: int = 2000) -> None:
        self._entries: deque[DiagnosticEntry] = deque(maxlen=max_entries)
        self._lock = threading.Lock()

    def record(
        self,
        category: str,
        message: str,
        *,
        context: dict[str, object] | None = None,
    ) -> None:
        entry = DiagnosticEntry(category, message, utc_now(), dict(context or {}))
        with self._lock:
            self._entries.append(entry)
        log.debug("[%s] %s", category, message)

    def suppression(self, symbol: str, candle_id: str, reason: str) -> None:
        self.record(
            "signal_suppressed",
            f"{symbol} {candle_id}: {reason}",
            context={"symbol": symbol, "candle_id": candle_id, "reason": reason},
        )

    def recent(self, *, category: str | None = None, limit: int = 200) -> list[DiagnosticEntry]:
        with self._lock:
            entries = list(self._entries)
        if category:
            entries = [e for e in entries if e.category == category]
        return entries[-limit:]

    def export(self, destination: Path | None = None) -> Path:
        path = destination or (get_diagnostics_dir() / f"diagnostics_{utc_now():%Y%m%dT%H%M%SZ}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            entries = list(self._entries)
        payload = {
            "generated_at": utc_now().isoformat(),
            "entries": [
                {
                    "category": e.category,
                    "message": e.message,
                    "created_at": e.created_at.isoformat(),
                    "context": e.context,
                }
                for e in entries
            ],
        }
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        log.info("Diagnostics exported to %s", path)
        return path

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
