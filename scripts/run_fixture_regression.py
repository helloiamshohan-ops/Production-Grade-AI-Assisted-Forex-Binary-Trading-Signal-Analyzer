"""Deterministic research regression.

Runs the backtester on the built-in synthetic generator twice with the same
seed and asserts identical results. This catches accidental non-determinism in
indicator or strategy code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from binary_bot.config.settings import AppSettings
from binary_bot.core.event_bus import EventBus
from binary_bot.data.synthetic_feed import SyntheticDataSource
from binary_bot.research.backtester import Backtester
from binary_bot.strategies.strategy_manager import StrategyManager


def _run_once(seed: int) -> dict:
    settings = AppSettings()
    source = SyntheticDataSource(("EURUSD",), seed=seed)
    candles = source.get_candles("EURUSD", 1, 400)
    manager = StrategyManager(settings, EventBus())
    result = Backtester(settings, manager).run_symbol("EURUSD", candles)
    return {
        "signals": len(result.outcomes),
        "suppressed": result.suppressed,
        "evaluated": result.evaluated_candles,
        "outcomes": [
            {
                "direction": o.direction,
                "outcome": o.outcome,
                "strength": round(o.strength, 6),
                "strategy": o.strategy,
            }
            for o in result.outcomes
        ],
    }


def main() -> int:
    first = _run_once(123)
    second = _run_once(123)
    if first != second:
        print("FAIL: synthetic backtest is not deterministic", file=sys.stderr)
        print(json.dumps({"first": first, "second": second}, indent=2), file=sys.stderr)
        return 1
    print("OK: deterministic research regression")
    print(json.dumps(first, indent=2))
    out = Path("logs")
    out.mkdir(exist_ok=True)
    (out / "fixture_regression.json").write_text(json.dumps(first, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
