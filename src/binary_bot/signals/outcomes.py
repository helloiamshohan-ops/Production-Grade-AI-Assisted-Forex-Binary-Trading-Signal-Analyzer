"""Live outcome resolution.

Publishes a signal is not the end of its life. This module settles each
published signal at its expiry using the **first observable tick at or after
the expiry timestamp** and records the result in ``signal_outcomes``. It reads
prices only - it never places, modifies, or closes anything.

A signal stays unresolved while no qualifying tick has been observed yet; the
resolver retries on its next pass rather than guessing. This keeps the
performance page honest: it can only ever show outcomes that were actually
observed.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import SignalResolved
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import Direction
from binary_bot.research.expiry import evaluate_tick_expiry
from binary_bot.storage.models import SignalOutcomeRecord
from binary_bot.storage.repositories import RepositorySet
from binary_bot.utils.helpers import new_id
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, utc_now

log = get_logger("signals.outcomes", "signal")


class OutcomeResolver(threading.Thread):
    """Settles expired signals from observed ticks."""

    def __init__(
        self,
        repositories: RepositorySet,
        event_bus: EventBus,
        context_provider: Callable[[str], SymbolContext | None],
        *,
        poll_interval: float = 5.0,
        batch_size: int = 200,
    ) -> None:
        super().__init__(name="outcome-resolver", daemon=True)
        self._repos = repositories
        self._bus = event_bus
        self._contexts = context_provider
        self._poll_interval = poll_interval
        self._batch_size = batch_size
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        log.info("Outcome resolver started")
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception:  # noqa: BLE001 - resolver must never die silently
                log.exception("Outcome resolution pass failed")
            self._stop_event.wait(self._poll_interval)
        log.info("Outcome resolver stopped")

    def run_once(self, *, now: datetime | None = None) -> int:
        """Resolve every due signal possible right now. Returns the count."""
        reference = utc_now() if now is None else as_utc(now)
        pending = self._repos.signals.list_expired_unresolved(reference, limit=self._batch_size)
        resolved = 0
        for signal in pending:
            if signal.entry_price is None or signal.expiry_time is None:
                continue
            context = self._contexts(signal.pair)
            if context is None:
                continue
            with context._lock:
                ticks = list(context.ticks)
            evaluation = evaluate_tick_expiry(
                direction=Direction(signal.direction),
                entry_time=signal.entry_time or signal.signal_time,
                entry_price=signal.entry_price,
                expiry_time=signal.expiry_time,
                ticks=ticks,
                now=reference,
            )
            if evaluation is None:
                # No qualifying tick observed yet - retry on a later pass and
                # flag the beta event as unresolved (never guess an outcome).
                self._mark_unresolved(signal.id, reference)
                continue
            self._repos.outcomes.upsert(
                SignalOutcomeRecord(
                    id=new_id("out-"),
                    signal_id=signal.id,
                    outcome=evaluation.outcome,
                    resolved_at=reference,
                    reference_price=evaluation.exit_price,
                    notes=(
                        f"mode={evaluation.mode}; "
                        f"exit_time={(evaluation.exit_time or reference).isoformat()}"
                    ),
                )
            )
            self._record_outcome(signal.id, evaluation, reference)
            self._bus.publish(
                SignalResolved(
                    signal_id=signal.id,
                    symbol=signal.pair,
                    direction=signal.direction,
                    outcome=evaluation.outcome,
                    entry_price=evaluation.entry_price,
                    exit_price=evaluation.exit_price,
                    resolved_at=reference,
                    mode=evaluation.mode,
                )
            )
            resolved += 1
            log.info(
                "RESOLVED %s %s %s -> %s (exit %.5f)",
                signal.id,
                signal.pair,
                signal.direction,
                evaluation.outcome,
                evaluation.exit_price,
            )
        return resolved

    # -- beta event log helpers (best-effort) -------------------------------- #
    def _record_outcome(self, signal_id: str, evaluation, reference: datetime) -> None:
        try:
            self._repos.events.update_outcome(
                signal_id,
                outcome=evaluation.outcome,
                exit_price=evaluation.exit_price,
                exit_time=evaluation.exit_time or reference,
                resolved_at=reference,
            )
        except Exception:  # noqa: BLE001 - logging must never break resolution
            log.exception("Beta outcome update failed for %s", signal_id)

    def _mark_unresolved(self, signal_id: str, reference: datetime) -> None:
        try:
            self._repos.events.mark_unresolved(signal_id, checked_at=reference)
        except Exception:  # noqa: BLE001
            log.exception("Beta unresolved update failed for %s", signal_id)
