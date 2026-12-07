"""Typed application settings loaded from TOML.

The model is the single source of truth for runtime configuration. It is
immutable after load (``frozen=True``) so workers cannot silently diverge.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from binary_bot import __version__
from binary_bot.config import defaults
from binary_bot.utils.paths import get_config_dir, get_db_path


class MT5Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    terminal_path: str | None = Field(
        default=None,
        description="Explicit path to terminal64.exe; None enables auto-discovery.",
    )
    auto_start: bool = Field(
        default=False,
        description="Allow the app to launch MT5 when not running (user-approved).",
    )
    auto_start_approved: bool = Field(
        default=False,
        description="Persisted user approval for auto-start.",
    )
    connection_timeout: float = Field(default=defaults.MT5_CONNECTION_TIMEOUT, gt=0)
    server_utc_offset_hours: float | None = Field(
        default=None,
        description="Override the broker server's UTC offset (hours) if auto-detection is wrong.",
    )
    broker_dst_rule: str = Field(
        default="",
        description="Broker DST rule for exact historical (multi-season) timestamp "
        "conversion: 'eu' (last Sun Mar → last Sun Oct), 'us' (U.S. Eastern: "
        "2nd Sun Mar → 1st Sun Nov; UTC−5/UTC−4), or '' (disabled). "
        "Live ticks are unaffected.",
    )
    tick_diagnostics: bool = Field(
        default=True,
        description="Log a per-tick diagnostic line (raw epoch, interpreted UTC, age, "
        "validation result). Disable to reduce log volume.",
    )
    tick_max_age_seconds: float = Field(default=defaults.TICK_MAX_AGE.total_seconds(), gt=0)
    candle_max_age_seconds: float = Field(default=defaults.CANDLE_MAX_AGE.total_seconds(), gt=0)
    history_lookback_candles: int = Field(default=defaults.MIN_HISTORY_CANDLES, ge=20)
    min_history_candles: int = Field(default=defaults.MIN_HISTORY_CANDLES, ge=20)
    reconnect_initial_delay: float = Field(default=defaults.RECONNECT_INITIAL_DELAY, gt=0)
    reconnect_max_delay: float = Field(default=defaults.RECONNECT_MAX_DELAY, gt=0)
    reconnect_backoff_factor: float = Field(default=defaults.RECONNECT_BACKOFF_FACTOR, gt=1)
    reconnect_max_attempts: int = Field(default=defaults.RECONNECT_MAX_ATTEMPTS, ge=1)
    symbol_overrides: dict[str, str] = Field(default_factory=dict)

    @field_validator("symbol_overrides")
    @classmethod
    def _upper_keys(cls, value: dict[str, str]) -> dict[str, str]:
        return {str(k).upper(): str(v) for k, v in value.items()}


class StrategySettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: dict[str, bool] = Field(
        default_factory=lambda: {name: True for name in defaults.STRATEGY_NAMES}
    )
    params: dict[str, dict[str, Any]] = Field(default_factory=dict)

    def is_enabled(self, name: str) -> bool:
        return bool(self.enabled.get(name, False))

    def params_for(self, name: str) -> dict[str, Any]:
        return dict(self.params.get(name, {}))


class SignalSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    expiry_seconds: int = Field(default=defaults.EXPIRY_SECONDS, ge=30)
    min_strength: float = Field(default=defaults.MIN_STRENGTH, ge=0.0, le=1.0)
    min_data_quality: float = Field(default=0.80, ge=0.0, le=1.0)
    consensus_min_agreement: int = Field(default=defaults.CONSENSUS_MIN_AGREEMENT, ge=1)
    consensus_min_weight: float = Field(default=defaults.CONSENSUS_MIN_WEIGHT, ge=0.0, le=1.0)
    consensus_min_ratio: float = Field(default=defaults.CONSENSUS_MIN_RATIO, ge=0.0, le=1.0)
    single_strategy_min_strength: float = Field(
        default=defaults.SINGLE_STRATEGY_MIN_STRENGTH, ge=0.0, le=1.0
    )
    single_strategy_min_confidence: float = Field(
        default=defaults.SINGLE_STRATEGY_MIN_CONFIDENCE, ge=0.0, le=1.0
    )
    conflict_suppress_ratio: float = Field(default=defaults.CONFLICT_SUPPRESS_RATIO, ge=0.0, le=1.0)
    cooldown_seconds: int = Field(default=defaults.SIGNAL_COOLDOWN_SECONDS, ge=0)
    max_publication_latency_seconds: float = Field(default=defaults.MAX_PUBLICATION_LATENCY, gt=0)
    allow_synthetic_source: bool = Field(
        default=False,
        description="Only for explicit development/testing runs. Never enable in production.",
    )


class StorageSettings(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    db_path: Path = Field(default_factory=get_db_path)
    busy_timeout_ms: int = Field(default=defaults.DB_BUSY_TIMEOUT_MS, gt=0)
    retain_days: int = Field(default=defaults.DB_RETAIN_DAYS, ge=1)
    backup_enabled: bool = True
    backup_count: int = Field(default=defaults.DB_BACKUP_COUNT, ge=1)


class GUISettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    theme: str = "dark"
    update_interval_ms: int = Field(default=defaults.GUI_UPDATE_INTERVAL_MS, gt=0)
    max_feed_items: int = Field(default=defaults.GUI_MAX_FEED_ITEMS, ge=10)
    chart_candles: int = Field(default=defaults.GUI_CHART_CANDLES, ge=20)
    charts_enabled: bool = True
    confirm_on_exit: bool = True


class LoggingSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    level: str = "INFO"
    max_bytes: int = Field(default=5 * 1024 * 1024, gt=0)
    backup_count: int = Field(default=5, ge=0)
    json_file: bool = True
    console: bool = True


class DataSourceSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: str = Field(default="mt5", description="mt5 or synthetic (dev only)")
    synthetic_start_price: float = 1.1000
    synthetic_volatility: float = 0.0006
    synthetic_seed: int = 42

    @field_validator("source")
    @classmethod
    def _valid_source(cls, value: str) -> str:
        if value not in {"mt5", "synthetic"}:
            raise ValueError("source must be 'mt5' or 'synthetic'")
        return value


class AppSettings(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    app_name: str = defaults.APP_NAME
    version: str = __version__
    symbols: tuple[str, ...] = Field(default=defaults.DEFAULT_SYMBOLS)
    mt5: MT5Settings = Field(default_factory=MT5Settings)
    strategies: StrategySettings = Field(default_factory=StrategySettings)
    signals: SignalSettings = Field(default_factory=SignalSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    gui: GUISettings = Field(default_factory=GUISettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    data_source: DataSourceSettings = Field(default_factory=DataSourceSettings)

    @field_validator("symbols")
    @classmethod
    def _upper_symbols(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        cleaned = tuple(str(s).upper() for s in value)
        if not cleaned:
            raise ValueError("at least one symbol is required")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("symbols must be unique")
        return cleaned

    @property
    def is_synthetic(self) -> bool:
        return self.data_source.source == "synthetic"

    def to_toml_dict(self) -> dict[str, Any]:
        from pydantic import TypeAdapter

        adapter = TypeAdapter(type(self))
        data = adapter.dump_python(self, mode="json", exclude_defaults=False)
        return data  # type: ignore[return-value]


def get_default_config_path() -> Path:
    return get_config_dir() / "config.toml"


def load_settings(path: Path | None = None, *, env_override: bool = True) -> AppSettings:
    """Load settings from TOML, falling back to defaults for missing values.

    The file is read with ``tomllib``; unknown keys are ignored so a newer app
    version can read an older config. Invalid known keys raise
    ``ConfigurationError`` via pydantic.
    """
    config_path = path or get_default_config_path()
    raw: dict[str, Any] = {}
    if config_path.exists():
        with config_path.open("rb") as handle:
            raw = tomllib.load(handle)
    if env_override:
        env_source = os.environ.get("BINARY_BOT_DATA_SOURCE")
        if env_source:
            raw.setdefault("data_source", {})["source"] = env_source
        env_db = os.environ.get("BINARY_BOT_DB_PATH")
        if env_db:
            raw.setdefault("storage", {})["db_path"] = env_db
    try:
        return AppSettings.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError -> domain error
        from binary_bot.core.exceptions import ConfigurationError

        raise ConfigurationError(f"Invalid configuration in {config_path}", detail=str(exc)) from exc


def _toml_value(value: Any) -> str | None:
    """Render a single value as TOML; None means 'skip this key'."""
    import json

    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, Path):
        return json.dumps(str(value), ensure_ascii=False)
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        items = [_toml_value(item) for item in value]
        return "[" + ", ".join(item for item in items if item is not None) + "]"
    return json.dumps(str(value), ensure_ascii=False)


def _render_toml(data: dict[str, Any], prefix: str = "") -> list[str]:
    lines: list[str] = []
    tables: list[tuple[str, dict[str, Any]]] = []
    for key, value in data.items():
        if isinstance(value, dict):
            tables.append((key, value))
            continue
        rendered = _toml_value(value)
        if rendered is not None:
            lines.append(f"{key} = {rendered}")
    for key, value in tables:
        path = f"{prefix}.{key}" if prefix else key
        lines.append(f"[{path}]")
        lines.extend(_render_toml(value, prefix=path))
    return lines


def save_settings(settings: AppSettings, path: Path | None = None) -> Path:
    """Persist settings as TOML (used by the Settings dialog and tests)."""
    config_path = path or get_default_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    payload = settings.to_toml_dict()
    config_path.write_text("\n".join(_render_toml(payload)) + "\n", encoding="utf-8")
    return config_path
