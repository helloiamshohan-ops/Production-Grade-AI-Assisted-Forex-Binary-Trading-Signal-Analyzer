"""Shared pytest fixtures."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from binary_bot.config.settings import AppSettings  # noqa: E402
from binary_bot.data.synthetic_feed import SyntheticDataSource  # noqa: E402
from binary_bot.data.types import Candle, Tick  # noqa: E402
from binary_bot.storage.database import Database  # noqa: E402
from binary_bot.storage.repositories import RepositorySet  # noqa: E402


@pytest.fixture
def settings() -> AppSettings:
    return AppSettings()


@pytest.fixture
def synthetic_settings(settings: AppSettings) -> AppSettings:
    data_source = settings.data_source.model_copy(update={"source": "synthetic"})
    signals = settings.signals.model_copy(update={"allow_synthetic_source": True})
    return settings.model_copy(update={"data_source": data_source, "signals": signals})


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture
def repos(db: Database) -> RepositorySet:
    return RepositorySet(db)


@pytest.fixture
def candles_300() -> list[Candle]:
    source = SyntheticDataSource(("EURUSD",), seed=7)
    return source.get_candles("EURUSD", 1, 300)


@pytest.fixture
def synthetic_source() -> SyntheticDataSource:
    return SyntheticDataSource(("EURUSD", "GBPUSD"), seed=11)


def make_candles(
    count: int,
    *,
    start: datetime | None = None,
    start_price: float = 1.1000,
    step: float = 0.0001,
) -> list[Candle]:
    """Deterministic trending candles for unit tests."""
    base = start or datetime(2026, 1, 1, tzinfo=UTC)
    candles: list[Candle] = []
    price = start_price
    for index in range(count):
        open_price = price
        close = open_price + step
        high = max(open_price, close) + step * 0.5
        low = min(open_price, close) - step * 0.5
        candles.append(
            Candle(
                symbol="EURUSD",
                time=base + timedelta(minutes=index),
                open=open_price,
                high=high,
                low=low,
                close=close,
                tick_volume=100.0,
                source="test",
            )
        )
        price = close
    return candles


def make_ticks(
    count: int,
    *,
    start: datetime | None = None,
    start_price: float = 1.1000,
    step: float = 0.00001,
) -> list[Tick]:
    base = start or datetime(2026, 1, 1, tzinfo=UTC)
    ticks: list[Tick] = []
    price = start_price
    for index in range(count):
        ticks.append(
            Tick(
                symbol="EURUSD",
                time=base + timedelta(seconds=index),
                bid=price,
                ask=price + 0.0001,
                volume=1.0,
                spread=0.0001,
                source="test",
            )
        )
        price += step
    return ticks
