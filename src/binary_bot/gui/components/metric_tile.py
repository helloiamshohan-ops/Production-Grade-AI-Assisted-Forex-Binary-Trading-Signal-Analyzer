"""Metric tile for dashboards."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout


class MetricTile(QFrame):
    def __init__(self, title: str, value: str = "-", subtitle: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        self._title = QLabel(title, self)
        self._title.setObjectName("muted")
        self._value = QLabel(value, self)
        self._value.setObjectName("price")
        self._subtitle = QLabel(subtitle, self)
        self._subtitle.setObjectName("subtitle")
        layout.addWidget(self._title)
        layout.addWidget(self._value)
        layout.addWidget(self._subtitle)

    def set_value(self, value: str, subtitle: str = "") -> None:
        self._value.setText(value)
        if subtitle:
            self._subtitle.setText(subtitle)
