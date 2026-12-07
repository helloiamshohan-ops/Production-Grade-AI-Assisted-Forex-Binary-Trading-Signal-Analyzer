"""Observer interface for market-feed events.

The candle scheduler implements this to trigger pre-calculation. Keeping it an
interface (rather than importing the scheduler) preserves the data → sync
dependency direction.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from binary_bot.data.types import Candle, Tick


class FeedObserver(ABC):
    @abstractmethod
    def on_tick(self, symbol: str, tick: Tick) -> None:
        """Called on the reader thread after a tick is accepted."""

    def on_candle_completed(self, symbol: str, candle: Candle) -> None:
        """Optional hook for completed candles.

        The default is an explicit no-op so observers implement only the
        hooks they need.
        """
        return None
