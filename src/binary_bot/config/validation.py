"""Cross-field configuration validation beyond pydantic's structural checks."""

from __future__ import annotations

from binary_bot.config.settings import AppSettings
from binary_bot.core.exceptions import ConfigurationError


def validate_settings(settings: AppSettings) -> list[str]:
    """Return a list of warnings. Raise ConfigurationError on fatal problems."""
    warnings: list[str] = []

    mt5 = settings.mt5
    if mt5.reconnect_max_delay < mt5.reconnect_initial_delay:
        raise ConfigurationError(
            "mt5.reconnect_max_delay must be >= mt5.reconnect_initial_delay"
        )
    if mt5.tick_max_age_seconds > 60:
        warnings.append("mt5.tick_max_age_seconds is very large; stale data may be accepted")
    if mt5.min_history_candles < 20:
        raise ConfigurationError("mt5.min_history_candles must be >= 20")

    signals = settings.signals
    if signals.consensus_min_ratio <= 0.5 and signals.consensus_min_agreement > 1:
        warnings.append(
            "consensus_min_ratio <= 0.5 allows a tie to authorise a signal; "
            "this is intentionally conservative-suppressed by conflict resolution"
        )
    if signals.expiry_seconds < 30:
        raise ConfigurationError("signals.expiry_seconds must be >= 30")

    if settings.is_synthetic and not signals.allow_synthetic_source:
        raise ConfigurationError(
            "data_source.source='synthetic' requires signals.allow_synthetic_source=true "
            "(development/testing only)"
        )
    if not signals.allow_synthetic_source and settings.is_synthetic:
        raise ConfigurationError("synthetic source is not permitted")

    return warnings
