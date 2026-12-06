"""Walk-forward and rolling-window validation.

Prevents overlapping train/test leakage by construction: windows are
sequential and non-overlapping, and the out-of-sample segment always follows
its training segment.
"""

from __future__ import annotations

from dataclasses import dataclass

from binary_bot.data.types import Candle
from binary_bot.research.backtester import Backtester
from binary_bot.research.performance import PerformanceMetrics, compute_metrics
from binary_bot.utils.logging import get_logger

log = get_logger("research.walk_forward", "research")


@dataclass(slots=True)
class Window:
    index: int
    train_start: int
    train_end: int
    test_start: int
    test_end: int

    @property
    def train_size(self) -> int:
        return self.train_end - self.train_start

    @property
    def test_size(self) -> int:
        return self.test_end - self.test_start


@dataclass(slots=True)
class WalkForwardResult:
    symbol: str
    windows: list[Window]
    train_metrics: list[PerformanceMetrics]
    test_metrics: list[PerformanceMetrics]
    test_outcomes: list[list] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.test_outcomes is None:
            self.test_outcomes = []

    def aggregate_test(self, *, payout_ratio: float = 0.8) -> PerformanceMetrics:
        pooled_outcomes = [outcome for group in self.test_outcomes for outcome in group]
        return compute_metrics(
            pooled_outcomes,
            scope=f"walk_forward:{self.symbol}",
            payout_ratio=payout_ratio,
        )


def generate_windows(
    total: int,
    *,
    train_size: int,
    test_size: int,
    step: int | None = None,
) -> list[Window]:
    if train_size <= 0 or test_size <= 0:
        raise ValueError("train_size and test_size must be positive")
    step = step or test_size
    windows: list[Window] = []
    index = 0
    start = 0
    while start + train_size + test_size <= total:
        windows.append(
            Window(
                index=index,
                train_start=start,
                train_end=start + train_size,
                test_start=start + train_size,
                test_end=start + train_size + test_size,
            )
        )
        index += 1
        start += step
    return windows


class WalkForwardAnalyzer:
    def __init__(self, backtester: Backtester) -> None:
        self._backtester = backtester

    def run(
        self,
        symbol: str,
        candles: list[Candle],
        *,
        train_size: int = 2000,
        test_size: int = 800,
        step: int | None = None,
        payout_ratio: float = 0.8,
    ) -> WalkForwardResult:
        windows = generate_windows(
            len(candles), train_size=train_size, test_size=test_size, step=step
        )
        train_metrics: list[PerformanceMetrics] = []
        test_metrics: list[PerformanceMetrics] = []
        test_outcome_groups: list[list] = []
        for window in windows:
            train = candles[window.train_start : window.train_end]
            test = candles[window.test_start : window.test_end]
            # Include a warm-up tail so indicators have history at test start.
            warm = candles[max(0, window.test_start - 500) : window.test_start]
            train_result = self._backtester.run_symbol(
                symbol, train, payout_ratio=payout_ratio
            )
            test_result = self._backtester.run_symbol(
                symbol, warm + test, payout_ratio=payout_ratio
            )
            # Only count outcomes whose entry falls inside the test segment.
            test_start_time = candles[window.test_start].time
            test_end_time = candles[window.test_end - 1].time
            test_outcomes = [
                outcome
                for outcome in test_result.outcomes
                if test_start_time <= outcome.entry_time <= test_end_time
            ]
            train_metrics.append(
                train_result.metrics or compute_metrics([], scope=f"wf-train:{symbol}")
            )
            test_metrics.append(compute_metrics(test_outcomes, scope=f"wf:{symbol}"))
            test_outcome_groups.append(list(test_outcomes))
            log.info(
                "Walk-forward window %d: train %d signals, test %d signals",
                window.index,
                train_result.metrics.total if train_result.metrics else 0,
                len(test_outcomes),
            )
        return WalkForwardResult(
            symbol=symbol,
            windows=windows,
            train_metrics=train_metrics,
            test_metrics=test_metrics,
            test_outcomes=test_outcome_groups,
        )
