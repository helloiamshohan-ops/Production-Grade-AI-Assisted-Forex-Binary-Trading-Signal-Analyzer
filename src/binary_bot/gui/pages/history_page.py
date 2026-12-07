"""Signal history page with search, filter, sort and CSV export."""

from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from binary_bot.utils.time_utils import format_local


class HistoryPage(QWidget):
    def __init__(self, application, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self._columns = (
            "Signal time",
            "Pair",
            "Direction",
            "Candle",
            "Entry",
            "Expiry",
            "Triggered",
            "Supporting",
            "Strength",
            "Latency",
            "Validity",
            "Explanation",
        )
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        controls = QHBoxLayout()
        self._pair = QComboBox()
        self._pair.addItem("All pairs")
        self._direction = QComboBox()
        self._direction.addItems(["All", "CALL", "PUT"])
        self._strategy = QComboBox()
        self._strategy.addItems(
            ["All strategies", "structure", "momentum", "volatility", "liquidity", "statistical"]
        )
        self._from = QDateTimeEdit()
        self._from.setCalendarPopup(True)
        self._from.setDateTime(
            QDateTime.fromString(
                datetime.now().replace(hour=0, minute=0, second=0).isoformat(), Qt.DateFormat.ISODate
            )
        )
        self._to = QDateTimeEdit()
        self._to.setCalendarPopup(True)
        self._to.setDateTime(QDateTime.fromString(datetime.now().isoformat(), Qt.DateFormat.ISODate))
        self._refresh = QPushButton("Refresh")
        self._refresh.clicked.connect(self.load)
        self._export = QPushButton("Export CSV")
        self._export.clicked.connect(self.export_csv)
        for widget in (
            self._pair,
            self._direction,
            self._strategy,
            self._from,
            self._to,
            self._refresh,
            self._export,
        ):
            controls.addWidget(widget)
        controls.addStretch(1)
        layout.addLayout(controls)

        self._table = QTableWidget(0, len(self._columns), self)
        self._table.setHorizontalHeaderLabels(self._columns)
        header = self._table.horizontalHeader()
        header.setMinimumSectionSize(64)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column in range(1, len(self._columns) - 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(self._columns) - 1, QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table)

    def populate_pairs(self, symbols: list[str]) -> None:
        current = self._pair.currentText()
        self._pair.clear()
        self._pair.addItem("All pairs")
        self._pair.addItems(symbols)
        index = self._pair.findText(current)
        self._pair.setCurrentIndex(index if index >= 0 else 0)

    def load(self) -> None:
        repos = self._app.repositories
        if repos is None:
            return
        pair = None if self._pair.currentIndex() == 0 else self._pair.currentText()
        direction = None if self._direction.currentIndex() == 0 else self._direction.currentText()
        strategy = (
            None if self._strategy.currentIndex() == 0 else self._strategy.currentText()
        )
        # The widgets show local wall-clock time; storage compares UTC instants.
        # Convert before querying so the filter is correct on any UTC offset.
        start = self._from.dateTime().toUTC().toPython()
        end = self._to.dateTime().toUTC().toPython()
        try:
            records = repos.signals.list_signals(
                pair=pair,
                direction=direction,
                strategy=strategy,
                start=start,
                end=end,
                limit=5000,
            )
        except Exception as exc:  # noqa: BLE001
            records = []
            self._table.setRowCount(0)
            self._table.setRowCount(1)
            self._table.setItem(0, 0, QTableWidgetItem(f"query failed: {exc}"))
            return

        self._table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = [
                format_local(record.signal_time),
                record.pair,
                record.direction,
                record.candle_id,
                f"{record.entry_price:.5f}" if record.entry_price is not None else "—",
                format_local(record.expiry_time) if record.expiry_time else "—",
                record.triggered_strategy or "—",
                ", ".join(record.supporting_strategies),
                f"{record.strength:.2f}" if record.strength is not None else "—",
                f"{record.publication_latency_ms:.0f}ms"
                if record.publication_latency_ms is not None
                else "—",
                record.validity,
                record.explanation or "",
            ]
            for column, value in enumerate(values):
                self._table.setItem(row, column, QTableWidgetItem(str(value)))

    def export_csv(self) -> None:
        repos = self._app.repositories
        if repos is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export signals", "signals.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            rows = repos.signals.export_rows(limit=50000)
        except TypeError:
            rows = repos.signals.export_rows()
        if not rows:
            return
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    def sort_by(self, column: int) -> None:
        self._table.sortItems(column, Qt.SortOrder.DescendingOrder)
