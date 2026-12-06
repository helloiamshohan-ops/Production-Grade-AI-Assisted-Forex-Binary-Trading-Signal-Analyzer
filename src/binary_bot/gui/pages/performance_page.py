"""Performance dashboard: real calculated statistics only.

Numbers come from the database (signals and any recorded outcomes). If no
outcomes have been recorded, the page says so explicitly rather than showing a
placeholder win rate.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from binary_bot.gui.components.metric_tile import MetricTile


class PerformancePage(QWidget):
    def __init__(self, application, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        tiles = QHBoxLayout()
        self._total = MetricTile("Signals", "0")
        self._calls = MetricTile("CALL", "0")
        self._puts = MetricTile("PUT", "0")
        self._valid = MetricTile("Valid", "0")
        self._late = MetricTile("Late", "0")
        self._avg_latency = MetricTile("Avg latency", "—")
        self._win_rate = MetricTile("Resolved win rate", "no outcomes")
        for tile in (
            self._total,
            self._calls,
            self._puts,
            self._valid,
            self._late,
            self._avg_latency,
            self._win_rate,
        ):
            tiles.addWidget(tile)
        layout.addLayout(tiles)

        controls = QHBoxLayout()
        self._refresh = QPushButton("Refresh")
        self._refresh.clicked.connect(self.refresh)
        controls.addWidget(self._refresh)
        controls.addStretch(1)
        layout.addLayout(controls)

        self._table = QTableWidget(0, 6, self)
        self._table.setHorizontalHeaderLabels(
            ("Pair", "Signals", "CALL", "PUT", "Avg strength", "Avg latency")
        )
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table)

    def refresh(self) -> None:
        repos = self._app.repositories
        if repos is None:
            return
        try:
            records = repos.signals.list_signals(limit=20000)
        except Exception:  # noqa: BLE001
            records = []

        total = len(records)
        calls = sum(1 for r in records if r.direction == "CALL")
        puts = sum(1 for r in records if r.direction == "PUT")
        valid = sum(1 for r in records if r.validity == "valid")
        late = sum(1 for r in records if r.validity == "late")
        latencies = [
            r.publication_latency_ms for r in records if r.publication_latency_ms is not None
        ]
        self._total.set_value(str(total))
        self._calls.set_value(str(calls))
        self._puts.set_value(str(puts))
        self._valid.set_value(str(valid))
        self._late.set_value(str(late))
        self._avg_latency.set_value(
            f"{sum(latencies)/len(latencies):.0f}ms" if latencies else "—"
        )

        outcomes = repos.outcomes.list_outcomes()
        resolved = [o for o in outcomes if o.outcome in {"win", "loss"}]
        if resolved:
            wins = sum(1 for o in resolved if o.outcome == "win")
            self._win_rate.set_value(
                f"{wins/len(resolved):.2%}", f"{len(resolved)} resolved outcomes"
            )
        else:
            self._win_rate.set_value(
                "no outcomes",
                "Run a backtest or record outcomes to populate",
            )

        by_pair: dict[str, list] = {}
        for record in records:
            by_pair.setdefault(record.pair, []).append(record)
        self._table.setRowCount(len(by_pair))
        for row, (pair, items) in enumerate(sorted(by_pair.items())):
            pair_latencies = [
                i.publication_latency_ms for i in items if i.publication_latency_ms is not None
            ]
            pair_strengths = [i.strength for i in items if i.strength is not None]
            values = [
                pair,
                str(len(items)),
                str(sum(1 for i in items if i.direction == "CALL")),
                str(sum(1 for i in items if i.direction == "PUT")),
                f"{sum(pair_strengths)/len(pair_strengths):.2f}" if pair_strengths else "—",
                f"{sum(pair_latencies)/len(pair_latencies):.0f}ms" if pair_latencies else "—",
            ]
            for column, value in enumerate(values):
                self._table.setItem(row, column, QTableWidgetItem(value))
