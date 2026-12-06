"""Default constants for Binary Bot configuration."""

from __future__ import annotations

from datetime import timedelta

APP_NAME = "Binary Bot"
APP_VERSION = "0.1.0"

# Canonical monitored pairs.
DEFAULT_SYMBOLS: tuple[str, ...] = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "AUDUSD",
)

# Timeframes.
SIGNAL_TIMEFRAME = "M1"
M1_SECONDS = 60

# Data quality.
TICK_MAX_AGE = timedelta(seconds=10)
CANDLE_MAX_AGE = timedelta(seconds=120)
MIN_HISTORY_CANDLES = 240
MIN_TICKS_PER_CANDLE = 1

# Reconnection.
RECONNECT_INITIAL_DELAY = 1.0
RECONNECT_MAX_DELAY = 60.0
RECONNECT_BACKOFF_FACTOR = 2.0
RECONNECT_MAX_ATTEMPTS = 12
RECONNECT_JITTER = 0.25

# MT5.
MT5_CONNECTION_TIMEOUT = 10.0
MT5_SYMBOL_SEARCH_MAX = 40
DEFAULT_MT5_PATHS: tuple[str, ...] = (
    r"C:\Program Files\MetaTrader 5\terminal64.exe",
    r"C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe",
)

# Signals.
EXPIRY_SECONDS = 60
MIN_STRENGTH = 0.55
CONSENSUS_MIN_AGREEMENT = 2
CONSENSUS_MIN_WEIGHT = 0.35
CONSENSUS_MIN_RATIO = 0.6
SINGLE_STRATEGY_MIN_STRENGTH = 0.65
SINGLE_STRATEGY_MIN_CONFIDENCE = 0.60
CONFLICT_SUPPRESS_RATIO = 0.5
SIGNAL_COOLDOWN_SECONDS = 60
MAX_PUBLICATION_LATENCY = 8.0

# Strategies.
STRATEGY_NAMES: tuple[str, ...] = (
    "structure",
    "momentum",
    "volatility",
    "liquidity",
    "statistical",
)

# GUI.
GUI_UPDATE_INTERVAL_MS = 250
GUI_MAX_FEED_ITEMS = 200
GUI_CHART_CANDLES = 120

# Storage.
DB_FILENAME = "binary_bot.db"
DB_BUSY_TIMEOUT_MS = 5000
DB_RETAIN_DAYS = 365
DB_BACKUP_COUNT = 5

# Research.
RESEARCH_MIN_SAMPLES = 100
RESEARCH_OOS_RATIO = 0.35
RESEARCH_BOOTSTRAP_SAMPLES = 2000
RESEARCH_DEFAULT_PAYOUT = 0.80
