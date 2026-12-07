from pathlib import Path

import pytest

from binary_bot.config.settings import AppSettings, load_settings, save_settings
from binary_bot.config.validation import validate_settings
from binary_bot.core.exceptions import ConfigurationError


def test_defaults_load():
    settings = load_settings(Path("/nonexistent/config.toml"))
    assert settings.symbols == ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD")
    assert settings.data_source.source == "mt5"
    assert settings.signals.expiry_seconds == 60


def test_symbols_are_uppercased_and_unique():
    settings = AppSettings(symbols=("eurusd",))
    assert settings.symbols == ("EURUSD",)
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AppSettings(symbols=("EURUSD", "EURUSD"))


def test_synthetic_requires_opt_in():
    settings = AppSettings()
    data_source = settings.data_source.model_copy(update={"source": "synthetic"})
    candidate = settings.model_copy(update={"data_source": data_source})
    with pytest.raises(ConfigurationError):
        validate_settings(candidate)


def test_synthetic_allowed_with_flag():
    settings = AppSettings()
    data_source = settings.data_source.model_copy(update={"source": "synthetic"})
    signals = settings.signals.model_copy(update={"allow_synthetic_source": True})
    candidate = settings.model_copy(
        update={"data_source": data_source, "signals": signals}
    )
    assert validate_settings(candidate) == []


def test_reconnect_validation():
    settings = AppSettings()
    mt5 = settings.mt5.model_copy(update={"reconnect_initial_delay": 100.0})
    with pytest.raises(ConfigurationError):
        validate_settings(settings.model_copy(update={"mt5": mt5}))


def test_save_and_load_roundtrip(tmp_path: Path):
    settings = AppSettings(symbols=("EURUSD",))
    path = tmp_path / "config.toml"
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded.symbols == ("EURUSD",)
