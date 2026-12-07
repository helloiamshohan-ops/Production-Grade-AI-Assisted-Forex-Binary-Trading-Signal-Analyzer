"""GUI tests. Skipped when Qt cannot be imported (e.g. headless Linux sandbox)."""

from __future__ import annotations

import pytest

try:
    from PySide6 import QtWidgets  # noqa: F401
except Exception:  # noqa: BLE001 - libGL/system Qt dependencies may be absent
    pytest.skip("PySide6/Qt is not importable in this environment", allow_module_level=True)


@pytest.mark.gui
def test_theme_file_exists():
    from pathlib import Path

    import binary_bot

    theme = Path(binary_bot.__file__).parent / "gui" / "theme" / "dark.qss"
    assert theme.exists()


@pytest.mark.gui
def test_gui_modules_import():
    from binary_bot.gui import dashboard, state  # noqa: F401
    from binary_bot.gui.components import pair_card, signal_feed, status_badge  # noqa: F401
    from binary_bot.gui.pages import (  # noqa: F401
        history_page,
        mt5_page,
        performance_page,
        settings_page,
        strategies_page,
    )


@pytest.mark.gui
def test_pair_card_constructs():
    from PySide6.QtWidgets import QApplication

    from binary_bot.gui.components.pair_card import PairCard

    app = QApplication.instance() or QApplication([])
    assert app is not None
    card = PairCard("EURUSD")
    card.update_from_snapshot(
        {
            "price": 1.1,
            "direction": "CALL",
            "regime": "trending",
            "quality": None,
            "strategy_results": {},
        }
    )
    assert card.symbol == "EURUSD"
