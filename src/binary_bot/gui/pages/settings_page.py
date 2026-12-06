"""Settings page.

Edits are written to the user config file. A restart is required for most
values to take effect; the page says so. No unsafe or unsupported setting is
exposed.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from binary_bot.config.defaults import STRATEGY_NAMES
from binary_bot.config.settings import save_settings


class SettingsPage(QWidget):
    def __init__(self, application, store, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self._store = store
        self._build()
        self._load()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        mt5_group = QGroupBox("MetaTrader 5")
        mt5_form = QFormLayout(mt5_group)
        self._terminal_path = QLineEdit()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_terminal)
        path_row = QHBoxLayout()
        path_row.addWidget(self._terminal_path)
        path_row.addWidget(browse)
        mt5_form.addRow("Terminal path", path_row)
        self._auto_start = QCheckBox("Allow auto-start of MT5 when not running")
        mt5_form.addRow(self._auto_start)
        self._offset = QDoubleSpinBox()
        self._offset.setRange(-14.0, 14.0)
        self._offset.setDecimals(1)
        self._offset.setSpecialValueText("auto")
        mt5_form.addRow("Server UTC offset (hours)", self._offset)
        layout.addWidget(mt5_group)

        signal_group = QGroupBox("Signal validation")
        signal_form = QFormLayout(signal_group)
        self._min_strength = QDoubleSpinBox()
        self._min_strength.setRange(0.0, 1.0)
        self._min_strength.setSingleStep(0.05)
        self._min_quality = QDoubleSpinBox()
        self._min_quality.setRange(0.0, 1.0)
        self._min_quality.setSingleStep(0.05)
        self._expiry = QSpinBox()
        self._expiry.setRange(30, 600)
        self._cooldown = QSpinBox()
        self._cooldown.setRange(0, 600)
        signal_form.addRow("Minimum strength", self._min_strength)
        signal_form.addRow("Minimum data quality", self._min_quality)
        signal_form.addRow("Expiry (seconds)", self._expiry)
        signal_form.addRow("Cooldown (seconds)", self._cooldown)
        layout.addWidget(signal_group)

        strategy_group = QGroupBox("Strategies")
        strategy_form = QFormLayout(strategy_group)
        self._strategy_checks: dict[str, QCheckBox] = {}
        for name in STRATEGY_NAMES:
            check = QCheckBox(name)
            self._strategy_checks[name] = check
            strategy_form.addRow(check)
        layout.addWidget(strategy_group)

        logging_group = QGroupBox("Logging and data")
        logging_form = QFormLayout(logging_group)
        self._log_level = QComboBox()
        self._log_level.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])
        self._retention = QSpinBox()
        self._retention.setRange(1, 3650)
        logging_form.addRow("Log level", self._log_level)
        logging_form.addRow("Retention (days)", self._retention)
        layout.addWidget(logging_group)

        controls = QHBoxLayout()
        self._save = QPushButton("Save settings")
        self._save.setObjectName("primary")
        self._save.clicked.connect(self.save)
        self._note = QLabel("Most settings require a restart to take effect.")
        self._note.setObjectName("muted")
        controls.addWidget(self._save)
        controls.addWidget(self._note)
        controls.addStretch(1)
        layout.addLayout(controls)
        layout.addStretch(1)

    def _browse_terminal(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select terminal64.exe", "", "EXE (*.exe)")
        if path:
            self._terminal_path.setText(path)

    def _load(self) -> None:
        settings = self._app.settings
        self._terminal_path.setText(settings.mt5.terminal_path or "")
        self._auto_start.setChecked(settings.mt5.auto_start)
        if settings.mt5.server_utc_offset_hours is not None:
            self._offset.setValue(settings.mt5.server_utc_offset_hours)
        else:
            self._offset.setValue(self._offset.minimum())
        self._min_strength.setValue(settings.signals.min_strength)
        self._min_quality.setValue(settings.signals.min_data_quality)
        self._expiry.setValue(settings.signals.expiry_seconds)
        self._cooldown.setValue(settings.signals.cooldown_seconds)
        for name, check in self._strategy_checks.items():
            check.setChecked(settings.strategies.is_enabled(name))
        self._log_level.setCurrentText(settings.logging.level)
        self._retention.setValue(settings.storage.retain_days)

    def save(self) -> None:
        from binary_bot.config.settings import (
            LoggingSettings,
            MT5Settings,
            SignalSettings,
            StorageSettings,
            StrategySettings,
        )

        current = self._app.settings
        offset_value = self._offset.value()
        new_settings = current.model_copy(
            update={
                "mt5": MT5Settings(
                    terminal_path=self._terminal_path.text() or None,
                    auto_start=self._auto_start.isChecked(),
                    auto_start_approved=current.mt5.auto_start_approved
                    or self._auto_start.isChecked(),
                    connection_timeout=current.mt5.connection_timeout,
                    server_utc_offset_hours=(
                        None if offset_value <= self._offset.minimum() else offset_value
                    ),
                    tick_max_age_seconds=current.mt5.tick_max_age_seconds,
                    candle_max_age_seconds=current.mt5.candle_max_age_seconds,
                    history_lookback_candles=current.mt5.history_lookback_candles,
                    min_history_candles=current.mt5.min_history_candles,
                    reconnect_initial_delay=current.mt5.reconnect_initial_delay,
                    reconnect_max_delay=current.mt5.reconnect_max_delay,
                    reconnect_backoff_factor=current.mt5.reconnect_backoff_factor,
                    reconnect_max_attempts=current.mt5.reconnect_max_attempts,
                    symbol_overrides=current.mt5.symbol_overrides,
                ),
                "signals": SignalSettings(
                    expiry_seconds=self._expiry.value(),
                    min_strength=self._min_strength.value(),
                    min_data_quality=self._min_quality.value(),
                    consensus_min_agreement=current.signals.consensus_min_agreement,
                    consensus_min_weight=current.signals.consensus_min_weight,
                    consensus_min_ratio=current.signals.consensus_min_ratio,
                    conflict_suppress_ratio=current.signals.conflict_suppress_ratio,
                    cooldown_seconds=self._cooldown.value(),
                    max_publication_latency_seconds=current.signals.max_publication_latency_seconds,
                    allow_synthetic_source=current.signals.allow_synthetic_source,
                ),
                "strategies": StrategySettings(
                    enabled={name: check.isChecked() for name, check in self._strategy_checks.items()},
                    params=current.strategies.params,
                ),
                "logging": LoggingSettings(
                    level=self._log_level.currentText(),
                    max_bytes=current.logging.max_bytes,
                    backup_count=current.logging.backup_count,
                    json_file=current.logging.json_file,
                    console=current.logging.console,
                ),
                "storage": StorageSettings(
                    db_path=current.storage.db_path,
                    busy_timeout_ms=current.storage.busy_timeout_ms,
                    retain_days=self._retention.value(),
                    backup_enabled=current.storage.backup_enabled,
                    backup_count=current.storage.backup_count,
                ),
            }
        )
        try:
            path = save_settings(new_settings)
            self._store.alert.emit("ok", f"Settings saved to {path}")
        except Exception as exc:  # noqa: BLE001
            self._store.alert.emit("error", f"Save failed: {exc}")
