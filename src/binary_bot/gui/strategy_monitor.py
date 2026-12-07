"""Pure data preparation for the per-symbol strategy monitor.

Kept independent of Qt so row selection and aggregation can be unit-tested
without a desktop display server.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class StrategyMonitorRow:
    symbol: str
    strategy: str
    enabled: bool
    version: str
    direction: str
    strength: str
    status: str
    regime: str
    sample: str
    reason: str


def build_strategy_monitor_rows(
    symbols: Mapping[str, Mapping[str, Any]],
    *,
    strategy_names: Sequence[str],
    strategy_versions: Mapping[str, str],
    enabled: Mapping[str, bool],
) -> tuple[StrategyMonitorRow, ...]:
    """Return one row per (symbol, strategy), never an arbitrary pair aggregate.

    A pair with no strategy evaluation remains visible as PENDING and carries
    its own missing-data reason. Results from another pair are never used as a
    fallback, since that would misattribute evidence and abstention reasons.
    """
    rows: list[StrategyMonitorRow] = []
    for symbol in sorted(symbols):
        symbol_data = symbols[symbol]
        results = symbol_data.get("strategy_results") or {}
        candle_count = symbol_data.get("candle_count", 0)
        missing_reason = (
            str(symbol_data.get("missing_reason") or "").strip()
            or "No strategy evaluation recorded for this pair"
        )

        for name in strategy_names:
            result = results.get(name) or {}
            has_result = bool(result)
            passed = bool(result.get("passed")) if has_result else False
            value = result.get("strength") if has_result else None
            strength = f"{value:.2f}" if isinstance(value, (int, float)) else "—"
            sample_value = result.get("sample_size", candle_count) if has_result else candle_count

            rows.append(
                StrategyMonitorRow(
                    symbol=symbol,
                    strategy=name,
                    enabled=bool(enabled.get(name, True)),
                    version=str(strategy_versions.get(name, "—")),
                    direction=str(result.get("direction") or "—") if has_result else "—",
                    strength=strength,
                    status=("PASS" if passed else "ABSTAIN") if has_result else "PENDING",
                    regime=str(result.get("regime") or symbol_data.get("regime") or "—"),
                    sample=str(sample_value),
                    reason=(
                        str(result.get("reason") or "No reason supplied by strategy")
                        if has_result
                        else missing_reason
                    ),
                )
            )
    return tuple(rows)
