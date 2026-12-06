"""Small status badge widget."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

_STATUS_COLORS = {
    "ok": ("#1b3a28", "#3fb950"),
    "warning": ("#3a2f12", "#d29922"),
    "error": ("#3a1d1d", "#e5534b"),
    "neutral": ("#21262d", "#8b98a9"),
    "call": ("#1b3a28", "#3fb950"),
    "put": ("#3a1d1d", "#e5534b"),
}


class StatusBadge(QLabel):
    def __init__(self, text: str = "", status: str = "neutral", parent=None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setObjectName("badge")
        self.set_status(text, status)

    def set_status(self, text: str, status: str) -> None:
        self.setText(text)
        background, foreground = _STATUS_COLORS.get(status, _STATUS_COLORS["neutral"])
        self.setStyleSheet(
            f"background-color: {background}; color: {foreground}; "
            "border-radius: 4px; padding: 2px 8px; font-weight: 600;"
        )
