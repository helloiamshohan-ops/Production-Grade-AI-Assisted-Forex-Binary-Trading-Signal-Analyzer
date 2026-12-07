"""GUI regression tests for pair-specific strategy monitoring."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

try:
    from PySide6.QtWidgets import QApplication
except Exception as exc:  # noqa: BLE001 - Qt may be unavailable in headless CI
    pytest.skip(f"PySide6/Qt is not importable: {exc}", allow_module_level=True)

from binary_bot.config.defaults import STRATEGY_NAMES
from binary_bot.gui.pages.strategies_page import StrategiesPage


class _Strategy:
    version = "1.0"


def test_strategy_page_shows_each_symbol_strategy_pair_independently(settings) -> None:
    app_qt = QApplication.instance() or QApplication([])
    assert app_qt is not None

    strategies = {name: _Strategy() for name in STRATEGY_NAMES}
    application = SimpleNamespace(
        manager=SimpleNamespace(strategies=strategies),
        settings=settings,
    )
    snapshot = {
        "symbols": {
            "EURUSD": {
                "candle_count": 241,
                "regime": "volatility_contraction",
                "strategy_results": {
                    "structure": {
                        "direction": "NEUTRAL",
                        "strength": 0.0,
                        "passed": False,
                        "reason": "EURUSD structure blocked by contraction",
                        "regime": "volatility_contraction",
                        "sample_size": 241,
                    }
                },
            },
            "GBPUSD": {
                "candle_count": 241,
                "regime": "trending",
                "strategy_results": {
                    "structure": {
                        "direction": "CALL",
                        "strength": 0.74,
                        "passed": True,
                        "reason": "GBPUSD bullish structure confirmed",
                        "regime": "trending",
                        "sample_size": 241,
                    }
                },
            },
        }
    }
    store = SimpleNamespace(snapshot=snapshot)
    page = StrategiesPage(application, store)
    page.refresh()

    assert page._table.rowCount() == 2 * len(STRATEGY_NAMES)
    assert page._table.item(0, 0).text() == "EURUSD"
    assert page._table.item(0, 2).text() == "structure"
    assert page._table.item(0, 6).text() == "ABSTAIN"
    assert page._table.item(5, 0).text() == "GBPUSD"
    assert page._table.item(5, 6).text() == "PASS"
    assert page._table.item(5, 4).text() == "CALL"

    page._table.setCurrentCell(5, 0)
    app_qt.processEvents()
    assert "GBPUSD" in page._details.text()
    assert "GBPUSD bullish structure confirmed" in page._details.text()
    page.close()
