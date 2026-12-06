"""Historical backtester.

Reproduces the live decision logic point-in-time:

* For each M1 candle ``i`` (the candidate entry candle), the signal is generated
  from **completed** candles before ``i`` only.
* Entry price = the open of candle ``i`` (the first observable price of the
  entry minute).
* Expiry evaluation = the close of candle ``i`` (one minute later).
* Outcome: CALL wins if close > open; PUT wins if close < open; tie otherwise.

No future candle is ever read. Entry and exit are separated explicitly so the
two can never be confused.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from binary_bot.data.types import Candle, Direction
from binary_bot.indicators.volatility import regime_from_candles
from binary_bot.research.performance import PerformanceMetrics, TradeOutcome, compute_metrics
from binary_bot.signals.generator import SignalGenerator
from binary_bot.signals.validator import SignalValidator
from binary_bot.strategies.base import StrategyContext
from binary_bot.strategies.strategy_manager import StrategyManager
from binary_bot.utils.helpers import new_id
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import candle_id

log = get_logger("research.backtester", "research")


@dataclass
class BacktestResult:
    symbol: str
    outcomes: list[TradeOutcome] = field(default_factory=list)
    suppressed: int = 0
    evaluated_candles: int = 0
    metrics: PerformanceMetrics | None = None

    def summary(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "evaluated_candles": self.evaluated_candles,
            "signals": len(self.outcomes),
            "suppressed": self.suppressed,
            "win_rate": self.metrics.win_rate if self.metrics else None,
            "sample_size": self.metrics.sample_size if self.metrics else 0,
        }


class Backtester:
    def __init__(
        self,
        settings,
        strategy_manager: StrategyManager,
        generator: SignalGenerator | None = None,
        validator: SignalValidator | None = None,
        *,
        max_history: int = 500,
    ) -> None:
        self._settings = settings
        self._manager = strategy_manager
        self._generator = generator or SignalGenerator(settings)
        self._validator = validator or SignalValidator(settings)
        self._max_history = max_history

    def run_symbol(
        self,
        symbol: str,
        candles: list[Candle],
        *,
        payout_ratio: float = 0.80,
        progress: bool = False,
    ) -> BacktestResult:
        result = BacktestResult(symbol=symbol)
        if len(candles) < 90:
            log.warning("Backtest skipped for %s: %d candles", symbol, len(candles))
            return result

        # Determine the first entry index with enough history.
        start = 60
        for index in range(start, len(candles)):
            entry_candle = candles[index]
            history = candles[max(0, index - self._max_history) : index]
            if len(history) < 60:
                continue
            result.evaluated_candles += 1

            cutoff = entry_candle.time - timedelta(minutes=1)
            try:
                regime = regime_from_candles(history[-300:])
            except Exception:  # noqa: BLE001
                regime = None
            context = StrategyContext(
                symbol=symbol,
                candles=history,
                ticks=[],
                cutoff=cutoff,
                regime=regime.regime if regime else "unknown",
            )
            try:
                strategy_results = self._manager.evaluate(context)
            except Exception:  # noqa: BLE001
                log.exception("Backtest evaluation failed at %s", entry_candle.time)
                result.suppressed += 1
                continue

            quality = 0.95 if len(history) >= self._settings.mt5.min_history_candles else 0.7
            candidate = self._generator.generate(
                symbol,
                strategy_results,
                regime=context.regime,
                data_quality=quality,
                prepared_at=cutoff,
                cutoff=cutoff,
            )
            if candidate is None:
                result.suppressed += 1
                continue
            decision = self._validator.validate(candidate, regime=context.regime)
            if not decision.passed:
                result.suppressed += 1
                continue

            outcome = self._classify(candidate.direction, entry_candle)
            result.outcomes.append(
                TradeOutcome(
                    signal_id=new_id("bt-"),
                    symbol=symbol,
                    direction=candidate.direction.value,
                    strategy=candidate.triggered_strategy,
                    regime=context.regime,
                    entry_time=entry_candle.time,
                    exit_time=entry_candle.time + timedelta(minutes=1),
                    entry_price=entry_candle.open,
                    exit_price=entry_candle.close,
                    outcome=outcome,
                    strength=candidate.strength,
                    candle_id=candle_id(entry_candle.time),
                )
            )
            if progress and result.evaluated_candles % 1000 == 0:
                log.info("Backtest %s: %d candles evaluated", symbol, result.evaluated_candles)

        result.metrics = compute_metrics(
            result.outcomes, scope=f"backtest:{symbol}", pair=symbol, payout_ratio=payout_ratio
        )
        log.info(
            "Backtest %s complete: %d signals, %d suppressed, win rate %s",
            symbol,
            len(result.outcomes),
            result.suppressed,
            result.metrics.win_rate,
        )
        return result

    @staticmethod
    def _classify(direction: Direction, entry_candle: Candle) -> str:
        if entry_candle.close > entry_candle.open:
            return "win" if direction is Direction.CALL else "loss"
        if entry_candle.close < entry_candle.open:
            return "win" if direction is Direction.PUT else "loss"
        return "tie"
