"""About dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout

from binary_bot import __app_name__, __version__


class AboutDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("About Binary Bot")
        layout = QVBoxLayout(self)
        title = QLabel(f"<h2>{__app_name__} {__version__}</h2>")
        title.setTextFormat(Qt.TextFormat.RichText)
        body = QLabel(
            "AI-assisted Forex binary options signal analyzer.\n\n"
            "Signal-only software. It never places trades or controls your broker "
            "account. Signals are research output, not financial advice, and past "
            "performance does not guarantee future results."
        )
        body.setWordWrap(True)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        layout.addWidget(title)
        layout.addWidget(body)
        layout.addWidget(close)
