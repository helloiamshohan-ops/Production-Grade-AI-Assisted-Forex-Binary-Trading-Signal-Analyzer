"""Strategy monitoring page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from binary_bot.config.defaults import STRATEGY_NAMES


class StrategiesPage(QWidget):
    def __init__(self, application, store, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self._store = store
        self._columns = (
            "Enabled",
            "Strategy",
            "Version",
            "Last direction",
            "Strength",
            "Status",
            "Regime",
            "Sample",
            "Latest reason",
        )
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self._table = QTableWidget(len(STRATEGY_NAMES), len(self._columns), self)
        self._table.setHorizontalHeaderLabels(self._columns)
        header = self._table.horizontalHeader()
        header.setMinimumSectionSize(56)
        for column in range(len(self._columns) - 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(self._columns) - 1, QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table)

    def refresh(self) -> None:
        manager = self._app.manager
        strategies = manager.strategies if manager else {}
        for row, name in enumerate(STRATEGY_NAMES):
            strategy = strategies.get(name)
            snapshot = self._store.snapshot.get("symbols", {})
            # Aggregate the latest evaluation across symbols.
            direction = "—"
            strength = "—"
            status = "—"
            regime = "—"
            sample = "—"
            reason = ""
            for symbol_data in snapshot.values():
                result = (symbol_data.get("strategy_results") or {}).get(name)
                if result:
                    direction = result.get("direction", "—") or "—"
                    value = result.get("strength")
                    strength = f"{value:.2f}" if isinstance(value, (int, float)) else "—"
                    status = "PASS" if result.get("passed") else "abstain"
                    regime = result.get("regime", "—") or "—"
                    sample = str(result.get("sample_size", "—"))
                    reason = result.get("reason") or ""
                    break

            enabled = self._app.settings.strategies.is_enabled(name)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            check.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
            self._table.setItem(row, 0, check)
            self._table.setItem(row, 1, QTableWidgetItem(name))
            self._table.setItem(row, 2, QTableWidgetItem(strategy.version if strategy else "—"))
            self._table.setItem(row, 3, QTableWidgetItem(direction))
            self._table.setItem(row, 4, QTableWidgetItem(strength))
            self._table.setItem(row, 5, QTableWidgetItem(status))
            self._table.setItem(row, 6, QTableWidgetItem(regime))
            self._table.setItem(row, 7, QTableWidgetItem(sample))
            self._table.setItem(row, 8, QTableWidgetItem(reason))
