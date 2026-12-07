"""Strategy monitoring page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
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
        self._details = QLabel("Select a strategy row to inspect the full abstention reason.")
        self._details.setWordWrap(True)
        self._details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._details.setObjectName("muted")
        self._details.setMinimumHeight(48)
        layout.addWidget(self._table)
        layout.addWidget(self._details)
        self._reasons: dict[int, str] = {}
        self._table.itemSelectionChanged.connect(self._show_selected_reason)

    def refresh(self) -> None:
        manager = self._app.manager
        strategies = manager.strategies if manager else {}
        self._reasons.clear()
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
            reason_item = QTableWidgetItem(reason)
            reason_item.setToolTip(reason)
            self._table.setItem(row, 8, reason_item)
            self._reasons[row] = reason
        if self._table.currentRow() >= 0:
            self._show_selected_reason()

    def _show_selected_reason(self) -> None:
        row = self._table.currentRow()
        reason = self._reasons.get(row, "")
        if not reason:
            self._details.setText("No abstention reason recorded for the selected strategy.")
            return
        self._details.setText(f"Full reason: {reason}")
