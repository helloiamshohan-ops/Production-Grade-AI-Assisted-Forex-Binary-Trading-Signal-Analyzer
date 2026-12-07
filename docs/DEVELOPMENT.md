# Development Guide

## Prerequisites

- Python 3.11 (64-bit)
- Windows 10/11 for MT5 integration and the GUI
- MetaTrader 5 terminal for live-data work (optional for core/research work)

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,mt5]"
```

`requirements.lock` holds the fully pinned dependency closure used for
reproducible builds. Regenerate it with `pip install -e ".[dev]" && pip freeze`.

On Linux/macOS, install `.[dev]` only; the MT5 package is Windows-only and the
GUI needs `libGL` (present on Windows and most desktop Linux distributions).

## Layout

See [ARCHITECTURE.md](ARCHITECTURE.md) and
[MODULE_DEPENDENCY_MAP.md](MODULE_DEPENDENCY_MAP.md).

## Running

```powershell
# GUI (normal)
python -m binary_bot.main

# Synthetic development feed (explicitly labelled, never live)
python -m binary_bot.main --synthetic

# Headless engine
python -m binary_bot.main --headless

# Environment report
python -m binary_bot.main --diagnose

# Backtest a CSV of M1 candles
python -m binary_bot.main --backtest tests/fixtures/eurusd_m1_sample.csv
```

## Quality gates

```powershell
ruff check src tests scripts
mypy src
pytest
python scripts/run_fixture_regression.py
```

All gates must pass before a milestone is declared complete. Tests that require
a real MT5 terminal are skipped automatically when it is absent; they are not
deleted to make CI green.

## Synthetic data policy

`SyntheticDataSource` exists for deterministic tests and development. It is:

- tagged `source="synthetic"` on every record,
- rejected by `validate_settings` unless `signals.allow_synthetic_source=true`,
- never used in a production code path.

Never present synthetic output as live market data.

## Debugging

- Logs: `%LOCALAPPDATA%\BinaryBot\logs`
- Diagnostics export: **Tools → Export diagnostics** or `Application.export_diagnostics()`
- Database: `%LOCALAPPDATA%\BinaryBot\binary_bot.db`

## Common tasks

| Task | Command |
|---|---|
| Add a migration | append to `storage/migrations.py`, bump `SCHEMA_VERSION` |
| Add a strategy | subclass `strategies.base.Strategy`, register in `strategy_manager.default_strategies` |
| Add an indicator | pure numpy in `indicators/`, causal by construction |
| Add an event | dataclass in `core/events.py`, publish on the bus |
| Add a settings field | `config/settings.py` + `config/default_config.toml` + settings page |

## Prohibited changes

- Any order/trade/position API.
- Reading data after the decision cutoff.
- Hardcoded performance numbers in production paths.
- Committing credentials, databases, or user data.
