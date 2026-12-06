"""Live signal feed table."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem

from binary_bot.core.events import SignalPublished
from binary_bot.utils.time_utils import format_local

_COLUMNS = ("Time", "Pair", "Direction", "Entry", "Expiry", "Strategy", "Strength", "Latency")


def _item(text: str, *, align_right: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if align_right:
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


class SignalFeed(QTableWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(0, len(_COLUMNS), parent)
        self.setHorizontalHeaderLabels(_COLUMNS)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.setAlternatingRowColors(True)

    def set_items(self, items: list[SignalPublished]) -> None:
        self.setRowCount(len(items))
        for row, event in enumerate(items):
            self.setItem(row, 0, _item(format_local(event.published_at)))
            self.setItem(row, 1, _item(event.symbol))
            self.setItem(row, 2, _item(event.direction))
            direction = self.item(row, 2)
            if direction is not None:
                color = QColor("#3fb950") if event.direction == "CALL" else QColor("#e5534b")
                direction.setForeground(color)
            self.setItem(
                row,
                3,
                _item(f"{event.entry_price:.5f}" if event.entry_price is not None else "—", align_right=True),
            )
            self.setItem(
                row,
                4,
                _item(
                    format_local(event.expiry_time) if event.expiry_time is not None else "—"
                ),
            )
            strategy = event.triggered_strategy or "—"
            if event.supporting_strategies:
                strategy += f" +{len(event.supporting_strategies)}"
            self.setItem(row, 5, _item(strategy))
            self.setItem(
                row,
                6,
                _item(f"{event.strength:.2f}" if event.strength is not None else "—", align_right=True),
            )
            latency = (
                f"{event.publication_latency_ms:.0f}ms"
                if event.publication_latency_ms is not None
                else "—"
            )
            self.setItem(row, 7, _item(latency, align_right=True))
        self.resizeColumnsToContents()
