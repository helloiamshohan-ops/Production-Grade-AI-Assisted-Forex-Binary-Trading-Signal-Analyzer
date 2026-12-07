"""Historical backtester.

Reproduces the live decision logic point-in-time:

* For each M1 candle ``i`` (the candidate entry candle), the signal is generated
  from **completed** candles available when the live engine makes the decision**.
  The live engine decides *before* the boundary (default lead 3s), so the candle
  that closes exactly at the boundary is normally still forming and is excluded
  by default (``include_pre_boundary_candle=False``).
* Entry price = the open of candle ``i`` (the first observable price of the
  entry minute), or the first tick at/after the entry minute when ticks are
  supplied.
* Expiry evaluation follows :mod:`binary_bot.research.expiry`: the first
  observable price at or after ``entry_time + expiry_seconds``. With ticks that
  is the first qualifying tick; with OHLC only it is the open of the following
  candle (``next_open``). The legacy ``same_close`` rule is available for
  reproducing older reports only.
* Outcome: CALL wins if exit > entry; PUT wins if exit < entry; tie otherwise.

No future candle is ever read. Entry and exit are separated explicitly so the
two can never be confused.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import timedelta

from binary_bot.config.defaults import CANDLE_MAX_AGE, MIN_HISTORY_CANDLES, TICK_MAX_AGE
from binary_bot.data.data_validator import assess_quality, validate_tick
from binary_bot.data.types import Candle, Direction, Tick
from binary_bot.indicators.volatility import regime_from_candles
from binary_bot.research.expiry import (
    NEXT_OPEN_MODE,
    SAME_CLOSE_MODE,
    ExpiryEvaluation,
    evaluate_ohlc_expiry,
    evaluate_tick_expiry,
    first_tick_at_or_after,
)
from binary_bot.research.performance import PerformanceMetrics, TradeOutcome, compute_metrics
from binary_bot.signals.generator import SignalGenerator
from binary_bot.signals.validator import SignalValidator
from binary_bot.strategies.base import StrategyContext
from binary_bot.strategies.strategy_manager import StrategyManager
from binary_bot.utils.helpers import new_id
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, candle_id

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
        ticks: list[Tick] | None = None,
        exit_price_mode: str = NEXT_OPEN_MODE,
        include_pre_boundary_candle: bool = False,
        expiry_seconds: float = 60.0,
    ) -> BacktestResult:
        """Backtest one symbol.

        ``ticks`` enables tick-based expiry settlement and cutoff-visible
        spread/data-quality checks using only ticks for this symbol. Without
        ticks, the OHLC settlement approximation and a candle-count quality
        proxy are used; that mode is not an exact live-feed parity test.
        ``include_pre_boundary_candle`` controls whether the candle that closes
        exactly at the entry boundary is part of the decision history; the live
        engine normally cannot see it, so the default is ``False``.
        """
        result = BacktestResult(symbol=symbol)
        # One sorted, point-in-time tick index serves both live-equivalent
        # spread gating and strategy context. Future ticks must never enter an
        # evaluation merely because the full settlement series was supplied.
        symbol_ticks = [tick for tick in (ticks or []) if tick.symbol == symbol]
        tick_history = sorted(symbol_ticks, key=lambda tick: as_utc(tick.time))
        tick_times = [as_utc(tick.time) for tick in tick_history]
        if exit_price_mode not in {NEXT_OPEN_MODE, SAME_CLOSE_MODE}:
            raise ValueError(f"unknown exit price mode: {exit_price_mode}")
        if len(candles) < 90:
            log.warning("Backtest skipped for %s: %d candles", symbol, len(candles))
            return result

        # Determine the first entry index with enough history.
        start = 60
        for index in range(start, len(candles)):
            entry_candle = candles[index]
            history_end = index if include_pre_boundary_candle else index - 1
            history = candles[max(0, index - self._max_history) : max(0, history_end)]
            if len(history) < 60:
                continue
            result.evaluated_candles += 1

            cutoff = entry_candle.time - timedelta(minutes=1)
            tick_end = bisect_right(tick_times, cutoff)
            visible_ticks = [
                tick
                for tick in tick_history[max(0, tick_end - 2000) : tick_end]
                if validate_tick(tick, now=cutoff).valid
            ]
            spread = visible_ticks[-1].spread if visible_ticks else None
            try:
                regime = regime_from_candles(history[-300:], spread=spread)
            except Exception:  # noqa: BLE001
                regime = None

            # With a tick history, reproduce the live quality calculation at
            # this historical cutoff. OHLC-only runs retain an explicitly
            # approximate candle-count proxy because no tick freshness/spread
            # evidence exists in that mode.
            quality = None
            if visible_ticks:
                quality = assess_quality(
                    symbol=symbol,
                    ticks=visible_ticks,
                    candles=history[-MIN_HISTORY_CANDLES * 2 :],
                    min_candles=MIN_HISTORY_CANDLES,
                    tick_max_age=TICK_MAX_AGE,
                    candle_max_age=CANDLE_MAX_AGE,
                    now=cutoff,
                )
                quality_score = quality.score
            else:
                quality_score = (
                    0.95 if len(history) >= self._settings.mt5.min_history_candles else 0.7
                )

            context = StrategyContext(
                symbol=symbol,
                candles=history,
                ticks=visible_ticks,
                cutoff=cutoff,
                regime=regime.regime if regime else "unknown",
                data_quality=quality,
            )
            try:
                strategy_results = self._manager.evaluate(context)
            except Exception:  # noqa: BLE001
                log.exception("Backtest evaluation failed at %s", entry_candle.time)
                result.suppressed += 1
                continue

            candidate = self._generator.generate(
                symbol,
                strategy_results,
                regime=context.regime,
                data_quality=quality_score,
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

            evaluation = self._evaluate_expiry(
                candidate.direction,
                entry_candle,
                candles[index + 1] if index + 1 < len(candles) else None,
                tick_history,
                exit_price_mode,
                expiry_seconds,
            )
            if evaluation is None:
                # No observable settlement price yet (e.g. trailing candle):
                # suppress rather than guess.
                result.suppressed += 1
                continue

            result.outcomes.append(
                TradeOutcome(
                    signal_id=new_id("bt-"),
                    symbol=symbol,
                    direction=candidate.direction.value,
                    strategy=candidate.triggered_strategy,
                    regime=context.regime,
                    entry_time=evaluation.entry_time,
                    exit_time=evaluation.exit_time or evaluation.expiry_time,
                    entry_price=evaluation.entry_price,
                    exit_price=evaluation.exit_price,
                    outcome=evaluation.outcome,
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

    def _evaluate_expiry(
        self,
        direction: Direction,
        entry_candle: Candle,
        next_candle: Candle | None,
        ticks: list[Tick] | None,
        exit_price_mode: str,
        expiry_seconds: float,
    ) -> ExpiryEvaluation | None:
        if ticks:
            entry_tick = first_tick_at_or_after(list(ticks), entry_candle.time)
            # The candle open *is* the first tick of the minute, so it is a
            # valid fallback when the tick series does not cover the entry.
            entry_price = float(entry_tick.bid) if entry_tick is not None else float(entry_candle.open)
            return evaluate_tick_expiry(
                direction=direction,
                entry_time=entry_candle.time,
                entry_price=entry_price,
                expiry_time=entry_candle.time + timedelta(seconds=expiry_seconds),
                ticks=list(ticks),
            )
        return evaluate_ohlc_expiry(
            direction=direction,
            entry_candle=entry_candle,
            next_candle=next_candle,
            expiry_seconds=expiry_seconds,
            mode=exit_price_mode,
        )

    @staticmethod
    def _classify(direction: Direction, entry_candle: Candle) -> str:
        if entry_candle.close > entry_candle.open:
            return "win" if direction is Direction.CALL else "loss"
        if entry_candle.close < entry_candle.open:
            return "win" if direction is Direction.PUT else "loss"
        return "tie"
