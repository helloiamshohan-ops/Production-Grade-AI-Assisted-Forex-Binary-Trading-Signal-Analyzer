"""Per-pair strategy monitoring page.

Each table row represents exactly one (symbol, strategy) evaluation. Results
from different pairs are never collapsed into an arbitrary first match.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from binary_bot.config.defaults import STRATEGY_NAMES
from binary_bot.gui.strategy_monitor import build_strategy_monitor_rows


class StrategiesPage(QWidget):
    def __init__(self, application, store, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self._store = store
        self._row_details: list[tuple[str, str, str, str]] = []
        self._columns = (
            "Pair",
            "Enabled",
            "Strategy",
            "Version",
            "Direction",
            "Strength",
            "Status",
            "Regime",
            "Sample",
            "Reason details",
        )
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self._table = QTableWidget(0, len(self._columns), self)
        self._table.setHorizontalHeaderLabels(self._columns)
        header = self._table.horizontalHeader()
        header.setMinimumSectionSize(56)
        for column in range(len(self._columns) - 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(self._columns) - 1, QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setAlternatingRowColors(True)

        self._details = QLabel("Select a pair/strategy row to inspect its complete evaluation reason.")
        self._details.setWordWrap(True)
        self._details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._details.setObjectName("muted")
        self._details.setMinimumHeight(52)

        layout.addWidget(self._table)
        layout.addWidget(self._details)
        self._table.itemSelectionChanged.connect(self._show_selected_reason)

    def refresh(self) -> None:
        manager = self._app.manager
        strategies = manager.strategies if manager else {}
        symbol_snapshot = self._store.snapshot.get("symbols", {}) or {}
        enabled = {
            name: bool(self._app.settings.strategies.is_enabled(name))
            for name in STRATEGY_NAMES
        }
        rows = build_strategy_monitor_rows(
            symbol_snapshot,
            strategy_names=STRATEGY_NAMES,
            strategy_versions={
                name: strategy.version
                for name, strategy in strategies.items()
            },
            enabled=enabled,
        )

        self._table.setRowCount(len(rows))
        self._row_details = []
        for row_index, row in enumerate(rows):
            values = (
                row.symbol,
                "Yes" if row.enabled else "No",
                row.strategy,
                row.version,
                row.direction,
                row.strength,
                row.status,
                row.regime,
                row.sample,
                "Select row for full reason",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 9:
                    item.setToolTip(row.reason)
                self._table.setItem(row_index, column, item)
            self._row_details.append((row.symbol, row.strategy, row.status, row.reason))

        if self._table.currentRow() >= 0:
            self._show_selected_reason()
        else:
            self._details.setText(
                f"{len(rows)} pair/strategy rows. Select a row to inspect its complete reason."
            )

    def _show_selected_reason(self) -> None:
        row = self._table.currentRow()
        if row < 0 or row >= len(self._row_details):
            self._details.setText("Select a pair/strategy row to inspect its complete reason.")
            return
        symbol, strategy, status, reason = self._row_details[row]
        self._details.setText(
            f"{symbol} · {strategy} · {status}: "
            f"{reason or 'No evaluation reason recorded.'}"
        )
