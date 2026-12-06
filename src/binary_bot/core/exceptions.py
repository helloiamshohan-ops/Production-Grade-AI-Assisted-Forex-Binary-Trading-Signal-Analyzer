"""Exception taxonomy for Binary Bot.

Every raised application error derives from ``BinaryBotError`` so the GUI and
lifecycle layer can distinguish expected domain failures from programming
errors (which should propagate loudly).
"""

from __future__ import annotations


class BinaryBotError(Exception):
    """Base class for all expected application errors."""

    code = "E000"
    retryable = False

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def __str__(self) -> str:
        if self.detail:
            return f"{self.message} ({self.detail})"
        return self.message


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
class ConfigurationError(BinaryBotError):
    code = "E010"


class ValidationError(BinaryBotError):
    code = "E011"


# --------------------------------------------------------------------------- #
# MT5 / market data
# --------------------------------------------------------------------------- #
class MT5Error(BinaryBotError):
    code = "E020"


class MT5NotInstalledError(MT5Error):
    code = "E021"
    retryable = False


class MT5NotRunningError(MT5Error):
    code = "E022"
    retryable = True


class MT5ConnectionError(MT5Error):
    code = "E023"
    retryable = True


class MT5TimeoutError(MT5Error):
    code = "E024"
    retryable = True


class SymbolUnavailableError(MT5Error):
    code = "E025"
    retryable = True


class MarketDataError(BinaryBotError):
    code = "E030"


class DataQualityError(MarketDataError):
    """Data failed validation (NaN, stale, out-of-order, insufficient)."""

    code = "E031"


class InsufficientHistoryError(MarketDataError):
    code = "E032"
    retryable = True


class StaleDataError(MarketDataError):
    code = "E033"
    retryable = True


# --------------------------------------------------------------------------- #
# Candle synchronisation
# --------------------------------------------------------------------------- #
class SynchronisationError(BinaryBotError):
    code = "E040"


class ClockChangedError(SynchronisationError):
    code = "E041"


class CandleAlignmentError(SynchronisationError):
    code = "E042"


# --------------------------------------------------------------------------- #
# Strategies / signals
# --------------------------------------------------------------------------- #
class StrategyError(BinaryBotError):
    code = "E050"


class StrategyNotReadyError(StrategyError):
    code = "E051"
    retryable = True


class SignalError(BinaryBotError):
    code = "E060"


class SignalRejectedError(SignalError):
    code = "E061"


class SignalConflictError(SignalError):
    code = "E062"


class DuplicateSignalError(SignalError):
    code = "E063"


# --------------------------------------------------------------------------- #
# Storage
# --------------------------------------------------------------------------- #
class StorageError(BinaryBotError):
    code = "E070"


class DatabaseError(StorageError):
    code = "E071"


class MigrationError(StorageError):
    code = "E072"


# --------------------------------------------------------------------------- #
# Research
# --------------------------------------------------------------------------- #
class ResearchError(BinaryBotError):
    code = "E080"


class BacktestError(ResearchError):
    code = "E081"


class AcceptanceCriteriaError(ResearchError):
    """A strategy failed its pre-registered acceptance criteria."""

    code = "E082"


# --------------------------------------------------------------------------- #
# GUI
# --------------------------------------------------------------------------- #
class GUIError(BinaryBotError):
    code = "E090"
