"""MT5 connection diagnostics page."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from binary_bot.data.types import DataSourceStatus
from binary_bot.gui.components.status_badge import StatusBadge


class MT5Page(QWidget):
    def __init__(self, application, store, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self._store = store
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        status_row = QHBoxLayout()
        self._badge = StatusBadge("unknown", "neutral")
        status_row.addWidget(self._badge)
        status_row.addStretch(1)
        layout.addLayout(status_row)

        group = QGroupBox("Connection")
        form = QFormLayout(group)
        self._terminal = QLineEdit()
        self._terminal.setReadOnly(True)
        self._broker = QLineEdit()
        self._broker.setReadOnly(True)
        self._server = QLineEdit()
        self._server.setReadOnly(True)
        self._last_tick = QLineEdit()
        self._last_tick.setReadOnly(True)
        self._offset = QLineEdit()
        self._offset.setReadOnly(True)
        self._offset_mode = QLineEdit()
        self._offset_mode.setReadOnly(True)
        form.addRow("Terminal", self._terminal)
        form.addRow("Broker", self._broker)
        form.addRow("Server", self._server)
        form.addRow("Last tick (UTC)", self._last_tick)
        form.addRow("Server UTC offset", self._offset)
        form.addRow("Offset mode / source", self._offset_mode)
        layout.addWidget(group)

        mapping_group = QGroupBox("Symbol mapping")
        mapping_layout = QVBoxLayout(mapping_group)
        self._mapping = QTableWidget(0, 3, self)
        self._mapping.setHorizontalHeaderLabels(("Canonical", "Broker symbol", "Status"))
        self._mapping.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        mapping_layout.addWidget(self._mapping)
        layout.addWidget(mapping_group)

        diagnostics_group = QGroupBox("Recent diagnostics (suppression reasons)")
        diagnostics_layout = QVBoxLayout(diagnostics_group)
        self._diagnostics = QTextEdit()
        self._diagnostics.setReadOnly(True)
        diagnostics_layout.addWidget(self._diagnostics)
        controls = QHBoxLayout()
        self._export = QPushButton("Export diagnostics")
        self._export.clicked.connect(self.export_diagnostics)
        self._backup = QPushButton("Backup database")
        self._backup.clicked.connect(self.backup_database)
        controls.addWidget(self._export)
        controls.addWidget(self._backup)
        controls.addStretch(1)
        diagnostics_layout.addLayout(controls)
        layout.addWidget(diagnostics_group)

    def refresh(self) -> None:
        connection = self._store.connection()
        if connection is None:
            self._badge.set_status("no connection", "error")
            return
        status = connection.status
        healthy = status in {
            DataSourceStatus.READY,
            DataSourceStatus.CONNECTED,
            DataSourceStatus.MARKET_CLOSED,
        }
        self._badge.set_status(status.value, "ok" if healthy else "error")
        self._terminal.setText(connection.terminal_path or "—")
        self._broker.setText(connection.broker or "—")
        self._server.setText(connection.server or "—")
        self._last_tick.setText(
            connection.last_tick_time.isoformat() if connection.last_tick_time else "—"
        )
        self._offset.setText(
            f"{connection.server_timezone_offset_hours:+.1f}h"
            if connection.server_timezone_offset_hours is not None
            else "—"
        )
        mode = connection.time_mode or "—"
        source = connection.offset_source or "—"
        self._offset_mode.setText(f"{mode} ({source})")

        snapshot = self._store.snapshot
        broker_symbols = snapshot.get("broker_symbols", {}) or {}
        self._mapping.setRowCount(len(broker_symbols))
        for row, (canonical, broker) in enumerate(sorted(broker_symbols.items())):
            self._mapping.setItem(row, 0, QTableWidgetItem(canonical))
            self._mapping.setItem(row, 1, QTableWidgetItem(str(broker)))
            self._mapping.setItem(row, 2, QTableWidgetItem("mapped"))

        entries = self._app.diagnostics.recent(limit=200)
        text = "\n".join(
            f"{entry.created_at:%Y-%m-%d %H:%M:%S} [{entry.category}] {entry.message}"
            for entry in entries
        )
        self._diagnostics.setPlainText(text or "No diagnostics recorded.")

    def export_diagnostics(self) -> None:
        try:
            path = self._app.export_diagnostics()
            self._store.alert.emit("ok", f"Diagnostics exported: {path}")
        except Exception as exc:  # noqa: BLE001
            self._store.alert.emit("error", f"Export failed: {exc}")

    def backup_database(self) -> None:
        try:
            path = self._app.backup_database()
            self._store.alert.emit("ok", f"Database backed up: {path}")
        except Exception as exc:  # noqa: BLE001
            self._store.alert.emit("error", f"Backup failed: {exc}")
