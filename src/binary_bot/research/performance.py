"""Performance metrics computed only from recorded outcomes.

No metric here uses a hardcoded number. Break-even economics are explicit: for
a fixed payout ratio ``p`` (profit per unit staked on a win), the break-even win
rate is ``1 / (1 + p)``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from binary_bot.utils.logging import get_logger

log = get_logger("research.performance", "research")


@dataclass(slots=True)
class TradeOutcome:
    signal_id: str
    symbol: str
    direction: str  # CALL | PUT
    strategy: str
    regime: str
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    outcome: str  # win | loss | tie
    strength: float
    candle_id: str = ""


@dataclass(slots=True)
class PerformanceMetrics:
    scope: str
    pair: str | None = None
    strategy: str | None = None
    total: int = 0
    calls: int = 0
    puts: int = 0
    wins: int = 0
    losses: int = 0
    ties: int = 0
    win_rate: float | None = None
    max_losing_streak: int = 0
    sample_size: int = 0
    payout_ratio: float | None = None
    break_even_win_rate: float | None = None
    expected_value_per_unit: float | None = None
    first_trade: datetime | None = None
    last_trade: datetime | None = None

    @property
    def profitable_after_payout(self) -> bool | None:
        if self.win_rate is None or self.break_even_win_rate is None:
            return None
        return self.win_rate > self.break_even_win_rate


def break_even_win_rate(payout_ratio: float) -> float:
    """Break-even win rate for a fixed-payout binary contract."""
    if payout_ratio <= 0:
        raise ValueError("payout_ratio must be positive")
    return 1.0 / (1.0 + payout_ratio)


def compute_metrics(
    outcomes: Iterable[TradeOutcome],
    *,
    scope: str,
    payout_ratio: float = 0.80,
    pair: str | None = None,
    strategy: str | None = None,
) -> PerformanceMetrics:
    outcomes = list(outcomes)
    metrics = PerformanceMetrics(scope=scope, pair=pair, strategy=strategy)
    if not outcomes:
        return metrics

    metrics.total = len(outcomes)
    metrics.calls = sum(1 for o in outcomes if o.direction == "CALL")
    metrics.puts = sum(1 for o in outcomes if o.direction == "PUT")
    metrics.wins = sum(1 for o in outcomes if o.outcome == "win")
    metrics.losses = sum(1 for o in outcomes if o.outcome == "loss")
    metrics.ties = sum(1 for o in outcomes if o.outcome == "tie")
    resolved = metrics.wins + metrics.losses
    metrics.win_rate = (metrics.wins / resolved) if resolved else None
    metrics.sample_size = resolved
    metrics.payout_ratio = payout_ratio
    metrics.break_even_win_rate = break_even_win_rate(payout_ratio)
    if metrics.win_rate is not None:
        metrics.expected_value_per_unit = (
            metrics.win_rate * payout_ratio - (1.0 - metrics.win_rate)
        )

    streak = 0
    for outcome in outcomes:
        if outcome.outcome == "loss":
            streak += 1
            metrics.max_losing_streak = max(metrics.max_losing_streak, streak)
        elif outcome.outcome == "win":
            streak = 0
    times = [o.entry_time for o in outcomes]
    metrics.first_trade = min(times)
    metrics.last_trade = max(times)
    return metrics


def aggregate_by(outcomes: Iterable[TradeOutcome], key: str) -> dict[str, PerformanceMetrics]:
    outcomes = list(outcomes)
    grouped: dict[str, list[TradeOutcome]] = {}
    for outcome in outcomes:
        if key == "pair":
            grouped.setdefault(outcome.symbol, []).append(outcome)
        elif key == "strategy":
            grouped.setdefault(outcome.strategy, []).append(outcome)
        elif key == "regime":
            grouped.setdefault(outcome.regime, []).append(outcome)
        else:
            raise ValueError(f"unknown grouping key: {key}")
    return {
        name: compute_metrics(group, scope=f"{key}:{name}")
        for name, group in sorted(grouped.items())
    }


def statistical_uncertainty(wins: int, resolved: int) -> dict[str, float] | None:
    """Wilson score interval for the win rate."""
    if resolved <= 0:
        return None
    import math

    p = wins / resolved
    z = 1.959963984540054  # 95%
    denominator = 1 + z * z / resolved
    centre = (p + z * z / (2 * resolved)) / denominator
    margin = z * math.sqrt(p * (1 - p) / resolved + z * z / (4 * resolved * resolved)) / denominator
    return {
        "win_rate": p,
        "ci_low": max(0.0, centre - margin),
        "ci_high": min(1.0, centre + margin),
        "sample_size": float(resolved),
    }
