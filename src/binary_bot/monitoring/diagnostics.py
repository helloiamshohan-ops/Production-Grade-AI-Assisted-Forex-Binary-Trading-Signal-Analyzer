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


def _recent_connections(repositories: object) -> list[dict[str, object]]:
    """Flatten recent connection events; empty if the repository is absent."""
    getter = getattr(repositories, "connection_events", None)
    if getter is None or not hasattr(getter, "recent"):
        return []
    rows: list[dict[str, object]] = []
    for record in getter.recent(limit=200):  # type: ignore[attr-defined]
        rows.append(
            {
                "event": record.event,
                "created_at": record.created_at.isoformat(),
                "detail": record.detail,
            }
        )
    return rows


def _beta_events_by_source(repositories: object) -> dict[str, object]:
    """Return recent beta events grouped by source — never pooled."""
    events = getattr(repositories, "events", None)
    if events is None or not hasattr(events, "export_rows"):
        return {"sources": [], "events_by_source": {}}
    sources = list(events.distinct_sources())  # type: ignore[attr-defined]
    grouped: dict[str, object] = {}
    for source in sources:
        grouped[source] = events.export_rows(source=source, limit=5000)  # type: ignore[attr-defined]
    return {"sources": sources, "events_by_source": grouped}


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

    def export(
        self,
        destination: Path | None = None,
        *,
        repositories: object | None = None,
        beta_rows: bool = True,
    ) -> Path:
        """Write a diagnostic bundle (JSON).

        Includes the in-memory suppression/diagnostic entries plus, when
        ``repositories`` is supplied, the recent connection events and the
        controlled-beta event log. The beta rows are always included **per
        source** and never pooled into a single combined statistic; the payload
        records each source separately.
        """
        path = destination or (get_diagnostics_dir() / f"diagnostics_{utc_now():%Y%m%dT%H%M%SZ}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            entries = list(self._entries)
        payload: dict[str, object] = {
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
        if repositories is not None:
            payload["connection_events"] = _recent_connections(repositories)
            if beta_rows:
                payload["beta_events_by_source"] = _beta_events_by_source(repositories)
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        log.info("Diagnostics exported to %s", path)
        return path

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
