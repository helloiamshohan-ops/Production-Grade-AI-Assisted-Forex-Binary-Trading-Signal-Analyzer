"""Global signal validation gates.

A candidate must pass **all** gates. Every failure produces a reason that is
logged and shown in the diagnostics panel - a missing signal always has a
reason.
"""

from __future__ import annotations

from binary_bot.config.defaults import MIN_HISTORY_CANDLES
from binary_bot.data.types import Direction
from binary_bot.signals.models import SignalCandidate, ValidationDecision


class SignalValidator:
    def __init__(self, settings) -> None:
        self._settings = settings

    def validate(self, candidate: SignalCandidate | None, *, regime: str) -> ValidationDecision:
        if candidate is None:
            return ValidationDecision(False, ["no candidate prepared"])

        reasons: list[str] = []
        signals = self._settings.signals

        if candidate.direction is Direction.NEUTRAL:
            reasons.append("no directional consensus")

        if candidate.data_quality < signals.min_data_quality:
            reasons.append(
                f"data quality {candidate.data_quality:.2f} < {signals.min_data_quality:.2f}"
            )

        if candidate.strength < signals.min_strength:
            reasons.append(
                f"strength {candidate.strength:.2f} < {signals.min_strength:.2f}"
            )

        if regime in {"abnormal", "unsuitable"}:
            reasons.append(f"regime {regime} unsuitable for directional signals")

        sample_sizes = [r.sample_size for r in candidate.results if r.is_candidate]
        if not sample_sizes:
            reasons.append("no strategy with a usable sample")
        elif min(sample_sizes) < MIN_HISTORY_CANDLES:
            reasons.append(
                f"smallest strategy sample {min(sample_sizes)} < {MIN_HISTORY_CANDLES}"
            )

        agreeing = len(candidate.supporting_strategies) + 1
        single_strong = (
            agreeing == 1
            and candidate.strength >= signals.single_strategy_min_strength
            and candidate.confidence >= signals.single_strategy_min_confidence
        )
        if agreeing < signals.consensus_min_agreement and not single_strong:
            reasons.append(
                f"only {agreeing} agreeing strategy(ies) and the candidate is not "
                f"strong enough to stand alone "
                f"(strength {candidate.strength:.2f}, confidence {candidate.confidence:.2f})"
            )

        if reasons:
            return ValidationDecision(False, reasons, candidate.strength)
        return ValidationDecision(True, [], candidate.strength)
