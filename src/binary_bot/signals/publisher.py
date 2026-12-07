"""Signal publication.

Publication is the only place a signal becomes durable. It is atomic: the
signal row and its strategy evaluations commit together, or not at all. The
publisher never backdates a signal - latency is always the true observed
publication delay.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import SignalPublished, SignalSuppressed
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.signals.deduplicator import Deduplicator
from binary_bot.signals.models import PublishedSignal, SignalCandidate
from binary_bot.signals.validator import SignalValidator
from binary_bot.storage.models import SignalRecord, StrategyEvaluationRecord
from binary_bot.storage.repositories import RepositorySet
from binary_bot.utils.helpers import new_id
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, candle_id

log = get_logger("signals.publisher", "signal")


class SignalPublisher:
    def __init__(
        self,
        settings,
        repositories: RepositorySet,
        event_bus: EventBus,
        validator: SignalValidator | None = None,
        deduplicator: Deduplicator | None = None,
    ) -> None:
        self._settings = settings
        self._repos = repositories
        self._bus = event_bus
        self._validator = validator or SignalValidator(settings)
        self._dedup = deduplicator or Deduplicator(
            repositories.signals, cooldown=timedelta(seconds=settings.signals.cooldown_seconds)
        )

    @property
    def deduplicator(self) -> Deduplicator:
        return self._dedup

    def publish(
        self,
        symbol: str,
        boundary: datetime,
        candidate: SignalCandidate | None,
        observed: datetime,
        context: SymbolContext,
        *,
        regime: str,
    ) -> PublishedSignal | None:
        boundary = as_utc(boundary)
        observed = as_utc(observed)
        cid = candle_id(boundary)

        if candidate is None:
            self._suppress(symbol, cid, boundary, "no candidate prepared")
            return None

        decision = self._validator.validate(candidate, regime=regime)
        if not decision.passed:
            self._suppress(symbol, cid, boundary, decision.summary, kind="rejected")
            return None

        reason = self._dedup.check(symbol, cid, boundary)
        if reason is not None:
            self._suppress(symbol, cid, boundary, reason)
            return None

        entry_price = context.last_price
        if entry_price is None:
            self._suppress(symbol, cid, boundary, "no entry price observed")
            return None

        latency_ms = max(0.0, (observed - boundary).total_seconds() * 1000.0)
        max_latency_ms = self._settings.signals.max_publication_latency_seconds * 1000.0
        validity = "valid" if latency_ms <= max_latency_ms else "late"

        signal_id = new_id("sig-")
        signal_time = observed
        expiry = boundary + timedelta(seconds=self._settings.signals.expiry_seconds)
        record = SignalRecord(
            id=signal_id,
            pair=symbol,
            direction=candidate.direction.value,
            status="PUBLISHED",
            signal_time=signal_time,
            candle_time=boundary,
            candle_id=cid,
            entry_price=entry_price,
            entry_time=observed,
            expiry_time=expiry,
            triggered_strategy=candidate.triggered_strategy,
            supporting_strategies=tuple(candidate.supporting_strategies),
            regime=regime,
            data_quality=candidate.data_quality,
            strength=candidate.strength,
            explanation=candidate.explanation,
            publication_latency_ms=latency_ms,
            validity=validity,
            source="synthetic" if self._settings.is_synthetic else "mt5",
            created_at=signal_time,
        )
        evaluations = [
            StrategyEvaluationRecord(
                id=new_id("ev-"),
                signal_id=signal_id,
                pair=symbol,
                strategy=result.strategy,
                candle_id=cid,
                evaluated_at=as_utc(result.evaluated_at or boundary),
                direction=result.direction.value,
                strength=result.strength,
                confidence=result.confidence,
                regime=result.regime,
                passed=result.passed,
                reason=result.reason,
                details=result.evidence,
            )
            for result in candidate.results
        ]

        inserted = self._repos.signals.insert_with_evaluations(record, evaluations)
        if not inserted:
            self._suppress(symbol, cid, boundary, "duplicate (race)")
            return None

        self._dedup.record(symbol, cid, signal_time)
        with context._lock:
            context.last_signal_candle_id = cid
        published = PublishedSignal(
            id=signal_id,
            symbol=symbol,
            direction=candidate.direction,
            signal_time=signal_time,
            candle_time=boundary,
            candle_id=cid,
            entry_price=entry_price,
            entry_time=observed,
            expiry_time=expiry,
            triggered_strategy=candidate.triggered_strategy,
            supporting_strategies=tuple(candidate.supporting_strategies),
            regime=regime,
            data_quality=candidate.data_quality,
            strength=candidate.strength,
            explanation=candidate.explanation,
            publication_latency_ms=latency_ms,
            validity=validity,
            source=record.source,
            strategy_results=list(candidate.results),
        )
        self._bus.publish(
            SignalPublished(
                signal_id=signal_id,
                symbol=symbol,
                direction=candidate.direction.value,
                candle_id=cid,
                entry_price=entry_price,
                strength=candidate.strength,
                published_at=signal_time,
                triggered_strategy=candidate.triggered_strategy,
                supporting_strategies=tuple(candidate.supporting_strategies),
                publication_latency_ms=latency_ms,
                expiry_time=expiry,
                regime=regime,
                explanation=candidate.explanation,
            )
        )
        log.info(
            "PUBLISHED %s %s %s strength=%.2f latency=%.0fms",
            signal_id,
            symbol,
            candidate.direction.value,
            candidate.strength,
            latency_ms,
        )
        return published

    def _suppress(
        self,
        symbol: str,
        candle_id_value: str,
        boundary: datetime,
        reason: str,
        *,
        kind: str = "suppressed",
    ) -> None:
        log.info("SUPPRESSED %s @ %s: %s", symbol, candle_id_value, reason)
        self._bus.publish(
            SignalSuppressed(
                symbol=symbol,
                candle_id=candle_id_value,
                reason=reason,
                kind=kind,
            )
        )
