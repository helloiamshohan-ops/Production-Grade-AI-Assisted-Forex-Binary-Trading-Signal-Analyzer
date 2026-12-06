"""Run a backtest from a CSV of M1 candles.

CSV columns (header required): time,open,high,low,close[,tick_volume]
`time` may be ISO-8601 or ``YYYY.MM.DD HH:MM``. The file is treated as broker
server time unless it carries an explicit timezone offset.
"""

from __future__ import annotations

import csv
import sys
from datetime import UTC, datetime
from pathlib import Path

from binary_bot.core.event_bus import EventBus
from binary_bot.data.types import Candle
from binary_bot.research.backtester import Backtester
from binary_bot.research.reporting import render_backtest_report
from binary_bot.strategies.strategy_manager import StrategyManager


def _parse_time(text: str) -> datetime:
    text = text.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y.%m.%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y.%m.%d %H:%M:%S"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            raise ValueError(f"unrecognised timestamp: {text}")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def load_candles(path: Path, symbol: str) -> list[Candle]:
    candles: list[Candle] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            candles.append(
                Candle(
                    symbol=symbol,
                    time=_parse_time(row["time"]),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    tick_volume=float(row.get("tick_volume") or 0.0),
                    source="csv",
                )
            )
    candles.sort(key=lambda candle: candle.time)
    return candles


def run_backtest_file(path: str, settings) -> int:
    source_path = Path(path)
    if not source_path.exists():
        print(f"File not found: {source_path}", file=sys.stderr)
        return 2
    symbol = source_path.stem.upper()
    try:
        candles = load_candles(source_path, symbol)
    except Exception as exc:  # noqa: BLE001
        print(f"Failed to parse CSV: {exc}", file=sys.stderr)
        return 2
    print(f"Loaded {len(candles)} M1 candles for {symbol}")
    manager = StrategyManager(settings, EventBus())
    backtester = Backtester(settings, manager)
    result = backtester.run_symbol(symbol, candles, payout_ratio=0.80, progress=True)
    print(render_backtest_report([result], payout_ratio=0.80))
    return 0


if __name__ == "__main__":
    from binary_bot.config.settings import load_settings

    raise SystemExit(run_backtest_file(sys.argv[1], load_settings()))
