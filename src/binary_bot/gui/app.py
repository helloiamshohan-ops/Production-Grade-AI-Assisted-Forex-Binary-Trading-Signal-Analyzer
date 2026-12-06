"""GUI application shell."""

from __future__ import annotations

import sys

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStatusBar

from binary_bot import __app_name__, __version__
from binary_bot.core.application import Application
from binary_bot.gui.dashboard import Dashboard
from binary_bot.gui.dialogs.about_dialog import AboutDialog
from binary_bot.gui.state import GuiStore
from binary_bot.utils.logging import get_logger

log = get_logger("gui.app", "gui")


class MainWindow(QMainWindow):
    def __init__(self, application: Application, store: GuiStore) -> None:
        super().__init__()
        self._app = application
        self._store = store
        self.setWindowTitle(f"{__app_name__} {__version__}")
        self.setMinimumSize(1280, 800)
        self.resize(1600, 900)

        self._dashboard = Dashboard(application, store, self)
        self.setCentralWidget(self._dashboard)

        self._build_menu()
        self.setStatusBar(QStatusBar(self))
        self.statusBar().showMessage("Ready")
        store.alert.connect(self._on_alert)

    def _build_menu(self) -> None:
        menu = self.menuBar()
        file_menu = menu.addMenu("&File")
        exit_action = QAction("E&xit", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        tools_menu = menu.addMenu("&Tools")
        diagnostics_action = QAction("Export diagnostics…", self)
        diagnostics_action.triggered.connect(self._export_diagnostics)
        backup_action = QAction("Backup database", self)
        backup_action.triggered.connect(self._backup_database)
        tools_menu.addAction(diagnostics_action)
        tools_menu.addAction(backup_action)

        help_menu = menu.addMenu("&Help")
        about_action = QAction("&About", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _on_alert(self, level: str, message: str) -> None:
        if level == "error":
            self.statusBar().showMessage(f"Error: {message}", 8000)
        elif level == "signal":
            self.statusBar().showMessage(f"Signal: {message}", 5000)

    def _export_diagnostics(self) -> None:
        try:
            path = self._app.export_diagnostics()
            QMessageBox.information(self, "Diagnostics", f"Exported to:\n{path}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Diagnostics", f"Export failed:\n{exc}")

    def _backup_database(self) -> None:
        try:
            path = self._app.backup_database()
            QMessageBox.information(self, "Backup", f"Database backed up to:\n{path}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Backup", f"Backup failed:\n{exc}")

    def _show_about(self) -> None:
        AboutDialog(self).exec()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._app.settings.gui.confirm_on_exit:
            answer = QMessageBox.question(
                self,
                "Exit",
                "Stop monitoring and exit Binary Bot?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._app.stop()
        self._store.shutdown()
        log.info("GUI closed")
        event.accept()


class GuiApplication:
    def __init__(self, settings, *, headless: bool = False) -> None:
        self.settings = settings
        self.application = Application(settings, headless=headless)
        instance = QApplication.instance()
        self.qapp = instance if isinstance(instance, QApplication) else QApplication(sys.argv)
        self.qapp.setApplicationName(__app_name__)
        self.qapp.setApplicationVersion(__version__)
        self._apply_theme()
        self.store = GuiStore(self.application, interval_ms=settings.gui.update_interval_ms)
        self.window = MainWindow(self.application, self.store)

    def _apply_theme(self) -> None:
        from pathlib import Path

        import binary_bot

        theme_path = Path(binary_bot.__file__).parent / "gui" / "theme" / "dark.qss"
        if theme_path.exists():
            self.qapp.setStyleSheet(theme_path.read_text(encoding="utf-8"))

    def run(self) -> int:
        connection = self.application.start()
        self.window.show()
        if not connection.is_live_data and not self.settings.is_synthetic:
            QMessageBox.warning(
                self.window,
                "MT5 connection",
                f"Market data is not available ({connection.status.value}).\n"
                "Binary Bot will not generate signals until the connection is restored.",
            )
        return self.qapp.exec()


def run_gui(settings) -> int:
    app = GuiApplication(settings)
    try:
        return app.run()
    except KeyboardInterrupt:
        app.application.stop()
        return 0
