"""Error dialog."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


class ErrorDialog(QDialog):
    def __init__(self, message: str, *, detail: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Binary Bot - error")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(message))
        if detail:
            detail_label = QLabel(detail)
            detail_label.setWordWrap(True)
            layout.addWidget(detail_label)
        button = QPushButton("OK")
        button.clicked.connect(self.accept)
        layout.addWidget(button)
