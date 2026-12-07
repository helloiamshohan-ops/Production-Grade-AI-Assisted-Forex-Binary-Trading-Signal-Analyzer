"""Five-pair monitoring card."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

from binary_bot.gui.components.status_badge import StatusBadge
from binary_bot.utils.time_utils import format_local


class PairCard(QFrame):
    def __init__(self, symbol: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.symbol = symbol
        self._build()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        header = QHBoxLayout()
        self._name = QLabel(self.symbol)
        self._name.setObjectName("pairName")
        self._direction = StatusBadge("NEUTRAL", "neutral")
        header.addWidget(self._name)
        header.addStretch(1)
        header.addWidget(self._direction)
        outer.addLayout(header)

        self._price = QLabel("—")
        self._price.setObjectName("price")
        outer.addWidget(self._price)

        grid = QGridLayout()
        grid.setSpacing(4)
        self._regime = self._add_row(grid, 0, "Regime")
        self._candle = self._add_row(grid, 1, "Candle")
        self._strategies = self._add_row(grid, 2, "Strategies")
        self._quality = self._add_row(grid, 3, "Data quality")
        outer.addLayout(grid)

        self._signal = QLabel("No signal yet")
        self._signal.setObjectName("muted")
        self._signal.setWordWrap(True)
        outer.addWidget(self._signal)

        self._health = StatusBadge("waiting", "neutral")
        outer.addWidget(self._health, alignment=Qt.AlignmentFlag.AlignLeft)

    def _add_row(self, grid: QGridLayout, row: int, label: str) -> QLabel:
        caption = QLabel(label)
        caption.setObjectName("muted")
        value = QLabel("—")
        grid.addWidget(caption, row, 0)
        grid.addWidget(value, row, 1)
        return value

    def update_from_snapshot(self, data: dict) -> None:
        price = data.get("price")
        self._price.setText(f"{price:.5f}" if isinstance(price, (int, float)) else "—")

        direction = data.get("direction", "NEUTRAL")
        status = "call" if direction == "CALL" else "put" if direction == "PUT" else "neutral"
        self._direction.set_status(direction, status)

        self._regime.setText(str(data.get("regime", "unknown")))
        candle_time = data.get("current_candle_time")
        self._candle.setText(
            format_local(candle_time) if isinstance(candle_time, datetime) else "—"
        )

        results = data.get("strategy_results", {}) or {}
        if results:
            active = sum(1 for item in results.values() if item.get("passed"))
            self._strategies.setText(f"{active}/{len(results)} active")
        else:
            self._strategies.setText("no evaluation yet")

        quality = data.get("quality")
        if quality is not None:
            score = getattr(quality, "score", 0.0)
            stale = getattr(quality, "stale", False)
            self._quality.setText(f"{score:.0%}{' (stale)' if stale else ''}")
        else:
            self._quality.setText("—")

        last_signal = data.get("last_signal_candle_id")
        self._signal.setText(f"Last signal: {last_signal}" if last_signal else "No signal yet")

        reason = data.get("missing_reason")
        ready = bool(data.get("ready"))
        if reason:
            self._health.set_status(reason[:40], "error")
        elif ready:
            self._health.set_status("healthy", "ok")
        else:
            self._health.set_status("no data", "warning")
