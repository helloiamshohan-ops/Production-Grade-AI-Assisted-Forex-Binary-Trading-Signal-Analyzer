"""Unit tests for per-symbol strategy monitor row preparation."""

from __future__ import annotations

from binary_bot.gui.strategy_monitor import build_strategy_monitor_rows


def test_monitor_creates_one_row_per_symbol_and_strategy() -> None:
    symbols = {
        "EURUSD": {
            "candle_count": 241,
            "regime": "volatility_contraction",
            "strategy_results": {
                "structure": {
                    "direction": "NEUTRAL",
                    "strength": 0.0,
                    "passed": False,
                    "reason": "regime contraction unsuitable for structure",
                    "regime": "volatility_contraction",
                    "sample_size": 241,
                }
            },
        },
        "GBPUSD": {
            "candle_count": 150,
            "regime": "trending",
            "strategy_results": {
                "structure": {
                    "direction": "CALL",
                    "strength": 0.72,
                    "passed": True,
                    "reason": "bullish BOS confirmed",
                    "regime": "trending",
                    "sample_size": 150,
                }
            },
        },
    }

    rows = build_strategy_monitor_rows(
        symbols,
        strategy_names=("structure", "momentum"),
        strategy_versions={"structure": "1.0", "momentum": "1.0"},
        enabled={"structure": True, "momentum": True},
    )

    assert len(rows) == 4
    by_key = {(row.symbol, row.strategy): row for row in rows}

    eurusd_structure = by_key[("EURUSD", "structure")]
    assert eurusd_structure.status == "ABSTAIN"
    assert eurusd_structure.reason == "regime contraction unsuitable for structure"

    gbpusd_structure = by_key[("GBPUSD", "structure")]
    assert gbpusd_structure.status == "PASS"
    assert gbpusd_structure.direction == "CALL"
    assert gbpusd_structure.strength == "0.72"
    assert gbpusd_structure.reason == "bullish BOS confirmed"

    # Missing evaluations remain visibly pending; they must not inherit
    # another symbol's direction, sample size or rejection reason.
    eurusd_momentum = by_key[("EURUSD", "momentum")]
    assert eurusd_momentum.status == "PENDING"
    assert eurusd_momentum.direction == "—"
    assert eurusd_momentum.sample == "241"
    assert "No strategy evaluation" in eurusd_momentum.reason


def test_monitor_uses_symbol_specific_missing_reason_and_enabled_state() -> None:
    rows = build_strategy_monitor_rows(
        {
            "USDJPY": {
                "candle_count": 12,
                "missing_reason": "insufficient candles: 12/30",
                "regime": "unknown",
                "strategy_results": {},
            }
        },
        strategy_names=("statistical",),
        strategy_versions={"statistical": "1.0"},
        enabled={"statistical": False},
    )

    assert len(rows) == 1
    row = rows[0]
    assert row.enabled is False
    assert row.status == "PENDING"
    assert row.sample == "12"
    assert row.reason == "insufficient candles: 12/30"


def test_monitor_does_not_mark_neutral_pass_as_candidate() -> None:
    rows = build_strategy_monitor_rows(
        {
            "AUDUSD": {
                "candle_count": 241,
                "regime": "ranging",
                "strategy_results": {
                    "liquidity": {
                        "direction": "NEUTRAL",
                        "strength": 0.0,
                        "passed": False,
                        "reason": "no active rejection at support",
                        "regime": "ranging",
                        "sample_size": 241,
                    }
                },
            }
        },
        strategy_names=("liquidity",),
        strategy_versions={"liquidity": "1.0"},
        enabled={"liquidity": True},
    )

    assert rows[0].status == "ABSTAIN"
    assert rows[0].direction == "NEUTRAL"
