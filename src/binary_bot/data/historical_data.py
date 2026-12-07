"""Historical M1 data loading and alignment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from binary_bot.core.exceptions import InsufficientHistoryError, MT5Error
from binary_bot.data.candle_builder import CandleBuilder
from binary_bot.data.data_validator import clean_candles
from binary_bot.data.mt5_connector import MarketDataSource
from binary_bot.data.types import Candle
from binary_bot.utils.logging import get_logger

log = get_logger("data.historical_data", "market")


@dataclass(slots=True)
class HistoryLoadResult:
    candles: list[Candle]
    requested: int
    returned: int
    trimmed_invalid: int
    duplicates: int

    @property
    def sufficient(self) -> bool:
        return self.returned > 0


class HistoricalDataLoader:
    """Loads and aligns historical M1 candles for warm-up."""

    def __init__(self, source: MarketDataSource) -> None:
        self._source = source

    def load(
        self,
        symbol: str,
        *,
        count: int,
        before: datetime | None = None,
    ) -> HistoryLoadResult:
        """Load up to ``count`` completed M1 candles ending at ``before``."""
        try:
            raw = self._source.get_candles(symbol, 1, int(count) + 2)
        except MT5Error:
            raise
        except Exception as exc:  # noqa: BLE001
            raise MT5Error(f"history load failed for {symbol}", detail=str(exc)) from exc

        if before is not None:
            raw = [c for c in raw if c.time < before]
        cleaned = clean_candles(raw, symbol=symbol)
        candles = cleaned.candles[-int(count):]
        return HistoryLoadResult(
            candles=candles,
            requested=int(count),
            returned=len(candles),
            trimmed_invalid=cleaned.invalid,
            duplicates=cleaned.duplicates,
        )

    def require(
        self,
        symbol: str,
        *,
        count: int,
        before: datetime | None = None,
    ) -> list[Candle]:
        result = self.load(symbol, count=count, before=before)
        if result.returned < count:
            raise InsufficientHistoryError(
                f"{symbol}: loaded {result.returned} of {count} required M1 candles",
                detail="; ".join([]) or "history too short",
            )
        return result.candles

    @staticmethod
    def align_to_minute(candles: list[Candle]) -> list[Candle]:
        """Guarantee strictly increasing, unique M1 open times."""
        return clean_candles(list(candles)).candles

    @staticmethod
    def rebuild_from_ticks(symbol: str, ticks: list) -> list[Candle]:
        return CandleBuilder.build_completed(symbol, list(ticks))
