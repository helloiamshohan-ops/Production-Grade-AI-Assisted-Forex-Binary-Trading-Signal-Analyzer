import time

import pytest

from binary_bot.core.application import Application


@pytest.mark.integration
def test_application_synthetic_lifecycle(synthetic_settings, tmp_path):
    synthetic_settings = synthetic_settings.model_copy(
        update={
            "storage": synthetic_settings.storage.model_copy(
                update={"db_path": tmp_path / "app.db"}
            )
        }
    )
    app = Application(synthetic_settings)
    connection = app.start()
    assert connection.status.value == "ready"
    try:
        time.sleep(2.0)
        snapshot = app.snapshot()
        assert "EURUSD" in snapshot["symbols"]
        assert app.repositories is not None
        assert app.feed is not None
        assert app.scheduler is not None
    finally:
        app.stop()
    assert not app.running


@pytest.mark.integration
def test_application_reports_missing_mt5(settings, tmp_path):
    if settings.is_synthetic:
        pytest.skip("synthetic source always connects")
    from binary_bot.data.mt5_discovery import discover_terminal
    from binary_bot.utils.helpers import is_windows

    if not is_windows():
        pytest.skip("MT5 connector requires Windows")
    if discover_terminal(None) is None:
        pytest.skip("MetaTrader 5 terminal is not installed on this machine")
    app = Application(settings)
    connection = app.start()
    assert connection.status.value in {"not_installed", "not_running", "disconnected"}
    app.stop()


@pytest.mark.integration
def test_application_diagnostics_export(synthetic_settings, tmp_path):
    app = Application(synthetic_settings)
    app.start()
    try:
        app.diagnostics.record("test", "hello")
        path = app.export_diagnostics(tmp_path / "diag.json")
        assert path.exists()
    finally:
        app.stop()
