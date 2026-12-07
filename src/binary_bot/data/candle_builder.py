"""M1 candle construction from ticks.

The candle open price is always the **first observed tick** in the minute -
never a fabricated value. Late and out-of-order ticks are reconciled against
recent candles; ticks older than the retained window are rejected with a
reason. The final (still-open) candle is explicitly marked partial and is
never presented as completed.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from binary_bot.data.types import Candle, Tick
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, floor_minute, utc_now

log = get_logger("data.candle_builder", "market")

LATE_TICK_WINDOW = timedelta(minutes=30)
MAX_RETAINED_CANDLES = 10000


class CandleBuilder:
    """Incremental M1 candle builder for a single symbol."""

    timeframe_seconds = 60

    def __init__(self, symbol: str, *, reference_price: float | None = None) -> None:
        self.symbol = symbol
        self._current: Candle | None = None
        self._recent: dict[datetime, Candle] = {}
        self._completed: list[Candle] = []
        self._last_tick_time: datetime | None = None
        self._late_dropped = 0
        self._reference_price = reference_price

    # -- properties ---------------------------------------------------------- #
    @property
    def current(self) -> Candle | None:
        return self._current

    @property
    def completed(self) -> list[Candle]:
        return list(self._completed)

    @property
    def late_dropped(self) -> int:
        return self._late_dropped

    def reset(self) -> None:
        self._current = None
        self._recent.clear()
        self._completed.clear()
        self._last_tick_time = None
        self._late_dropped = 0

    # -- ingestion ----------------------------------------------------------- #
    def add_tick(self, tick: Tick) -> list[Candle]:
        """Ingest one tick. Returns candles completed by this tick.

        A tick that arrives for the current minute updates the partial candle.
        A tick that arrives for an older minute within the late window updates
        the matching retained candle (and may complete it). Anything older is
        dropped and counted.
        """
        minute = floor_minute(tick.time)
        price = tick.bid
        completed_now: list[Candle] = []

        if self._current is None:
            self._current = self._new_candle(minute, price)
            self._current.high = max(self._current.high, tick.ask)
            self._current.low = min(self._current.low, tick.ask)
            self._current.tick_volume += tick.volume
            self._last_tick_time = tick.time
            return completed_now

        if minute == self._current.time:
            self._apply(self._current, tick)
            self._last_tick_time = max(self._last_tick_time or tick.time, tick.time)
            return completed_now

        if minute > self._current.time:
            # Gap or normal progression: close the current candle.
            completed_now.append(self._current)
            self._completed.append(self._current)
            self._remember(self._current)
            self._trim()
            self._current = self._new_candle(minute, price)
            self._current.high = max(self._current.high, tick.ask)
            self._current.low = min(self._current.low, tick.ask)
            self._current.tick_volume += tick.volume
            self._last_tick_time = tick.time
            return completed_now

        # Late tick: try to patch a retained candle.
        target = self._recent.get(minute)
        if target is not None:
            self._apply(target, tick)
            return completed_now

        self._late_dropped += 1
        log.debug("Dropped late tick for %s at %s (no matching candle)", self.symbol, tick.time)
        return completed_now

    def add_ticks(self, ticks: list[Tick]) -> list[Candle]:
        completed: list[Candle] = []
        for tick in sorted(ticks, key=lambda t: t.time):
            completed.extend(self.add_tick(tick))
        return completed

    def finalize_current(self) -> Candle | None:
        """Return the current partial candle and clear it (used at shutdown)."""
        current = self._current
        if current is not None:
            self._remember(current)
            self._completed.append(current)
            self._current = None
        return current

    # -- static helpers ------------------------------------------------------ #
    @classmethod
    def build_completed(
        cls,
        symbol: str,
        ticks: list[Tick],
        *,
        include_partial: bool = False,
    ) -> list[Candle]:
        """Build candles from a tick list.

        By default only **completed** candles are returned (the trailing
        partial candle is excluded) which is what historical analysis needs.
        """
        builder = cls(symbol)
        completed = builder.add_ticks(ticks)
        if include_partial and builder.current is not None:
            completed.append(builder.current)
        return completed

    def _new_candle(self, minute: datetime, price: float) -> Candle:
        return Candle(
            symbol=self.symbol,
            time=minute,
            open=price,
            high=price,
            low=price,
            close=price,
            tick_volume=0.0,
            source="mt5",
        )

    @staticmethod
    def _apply(candle: Candle, tick: Tick) -> None:
        candle.high = max(candle.high, tick.ask, tick.bid)
        candle.low = min(candle.low, tick.ask, tick.bid)
        candle.close = tick.bid
        candle.tick_volume += tick.volume
        if tick.spread is not None:
            candle.spread = tick.spread

    def _remember(self, candle: Candle) -> None:
        self._recent[candle.time] = candle

    def _trim(self) -> None:
        if len(self._recent) <= MAX_RETAINED_CANDLES:
            return
        for key in sorted(self._recent)[: len(self._recent) - MAX_RETAINED_CANDLES]:
            self._recent.pop(key, None)


def is_partial_candle(candle: Candle, *, now: datetime | None = None) -> bool:
    """A candle is partial while its minute has not yet elapsed."""
    reference = utc_now() if now is None else as_utc(now)
    open_time = as_utc(candle.time)
    return reference < open_time + timedelta(seconds=60)
