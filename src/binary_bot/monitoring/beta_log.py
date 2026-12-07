"""Controlled-beta signal lifecycle logging.

One :class:`SignalEventRecord` is written for every eligible directional
candidate, then updated in place as it moves through validation, publication,
expiry and outcome resolution. Every strategy evaluation for that boundary is
stored alongside it.

Two properties matter for the beta programme:

* **Nothing is lost.** A candidate that is rejected is still recorded, with the
  rejection reason.
* **Sources are never pooled.** Each row carries ``source`` (``mt5`` vs
  ``synthetic``/``test``) so a performance report can — and must — separate live
  market data from development fixtures.

Logging is best-effort: a persistence failure is logged and swallowed so it can
never block or break signal publication.
"""

from __future__ import annotations

from datetime import datetime

from binary_bot.signals.models import SignalCandidate
from binary_bot.storage.models import (
    EVENT_CANDIDATE,
    EVENT_REJECTED,
    EVENT_SUPPRESSED,
    SignalEventRecord,
    StrategyEvaluationEventRecord,
)
from binary_bot.storage.repositories import RepositorySet
from binary_bot.strategies.base import StrategyResult
from binary_bot.utils.helpers import new_id
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, candle_id, utc_now

log = get_logger("monitoring.beta_log", "signal")


class BetaSignalLogger:
    """Writes and updates controlled-beta signal events."""

    def __init__(self, repositories: RepositorySet, *, source: str) -> None:
        self._repos = repositories
        self._source = source

    @property
    def source(self) -> str:
        return self._source

    def record_candidate(
        self,
        *,
        pair: str,
        boundary: datetime,
        cutoff: datetime,
        candidate: SignalCandidate,
        results: list[StrategyResult],
        regime: str,
        data_quality: float,
    ) -> str | None:
        """Persist a candidate and all of its strategy evaluations."""
        boundary = as_utc(boundary)
        cid = candle_id(boundary)
        event_id = new_id("evt-")
        record = SignalEventRecord(
            id=event_id,
            pair=pair,
            candle_id=cid,
            boundary=boundary,
            cutoff=as_utc(cutoff),
            status=EVENT_CANDIDATE,
            source=self._source,
            created_at=utc_now(),
            direction=candidate.direction.value,
            strength=candidate.strength,
            confidence=candidate.confidence,
            regime=regime,
            data_quality=float(data_quality),
            triggered_strategy=candidate.triggered_strategy,
            supporting_strategies=tuple(candidate.supporting_strategies),
        )
        evaluations = [
            StrategyEvaluationEventRecord(
                id=new_id("sev-"),
                event_id=event_id,
                pair=pair,
                candle_id=cid,
                strategy=result.strategy,
                evaluated_at=as_utc(result.evaluated_at or cutoff),
                direction=result.direction.value,
                strength=result.strength,
                confidence=result.confidence,
                regime=result.regime,
                sample_size=int(result.sample_size),
                passed=result.passed,
                reason=result.reason,
                details=dict(result.evidence),
            )
            for result in results
        ]
        try:
            self._repos.events.insert(record)
            self._repos.evaluation_events.insert_many(evaluations)
        except Exception:  # noqa: BLE001 - logging must never break the signal path
            log.exception("Beta event logging failed for %s %s", pair, cid)
            return None
        return event_id

    def record_publication(
        self,
        *,
        event_id: str,
        signal_id: str,
        publication_latency_ms: float,
        entry_price: float,
        entry_time: datetime,
        expiry_time: datetime,
    ) -> None:
        try:
            self._repos.events.update_publication(
                event_id,
                signal_id=signal_id,
                publication_latency_ms=publication_latency_ms,
                entry_price=entry_price,
                entry_time=entry_time,
                expiry_time=expiry_time,
            )
        except Exception:  # noqa: BLE001
            log.exception("Beta publication update failed for %s", event_id)

    def record_rejection(self, *, event_id: str, status: str, reason: str) -> None:
        try:
            self._repos.events.update_rejection(event_id, status=status, reason=reason)
        except Exception:  # noqa: BLE001
            log.exception("Beta rejection update failed for %s", event_id)

    def record_outcome(
        self,
        *,
        signal_id: str,
        outcome: str,
        exit_price: float,
        exit_time: datetime,
        resolved_at: datetime,
    ) -> None:
        try:
            self._repos.events.update_outcome(
                signal_id,
                outcome=outcome,
                exit_price=exit_price,
                exit_time=exit_time,
                resolved_at=resolved_at,
            )
        except Exception:  # noqa: BLE001
            log.exception("Beta outcome update failed for %s", signal_id)

    def mark_unresolved(self, *, signal_id: str, checked_at: datetime) -> None:
        try:
            self._repos.events.mark_unresolved(signal_id, checked_at=checked_at)
        except Exception:  # noqa: BLE001
            log.exception("Beta unresolved update failed for %s", signal_id)


__all__ = [
    "BetaSignalLogger",
    "EVENT_CANDIDATE",
    "EVENT_REJECTED",
    "EVENT_SUPPRESSED",
]
