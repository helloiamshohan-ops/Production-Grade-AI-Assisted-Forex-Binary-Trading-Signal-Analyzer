"""Wiring tests: symbol subscription and supervisor lifecycle."""

import time

import pytest

from binary_bot.core.application import Application
from binary_bot.data.mt5_connector import MarketDataSource
from binary_bot.data.types import (
    Candle,
    ConnectionState,
    DataSourceStatus,
    SymbolInfo,
    Tick,
)


class StubSource(MarketDataSource):
    name = "stub"

    def __init__(self, *, select_ok: bool = True) -> None:
        self.selected: list[str] = []
        self._select_ok = select_ok

    def connect(self) -> ConnectionState:
        return ConnectionState(status=DataSourceStatus.READY)

    def disconnect(self) -> None:
        return None

    def connection_state(self) -> ConnectionState:
        return ConnectionState(status=DataSourceStatus.READY)

    def discover_symbols(self, canonicals: tuple[str, ...]) -> dict[str, SymbolInfo]:
        return {
            canonical: SymbolInfo(canonical=canonical, broker_symbol=canonical)
            for canonical in canonicals
        }

    def select_symbol(self, symbol: str) -> bool:
        self.selected.append(symbol)
        return self._select_ok

    def get_tick(self, symbol: str) -> Tick | None:
        return None

    def get_ticks_range(self, symbol: str, start, end) -> list[Tick]:
        return []

    def get_candles(self, symbol: str, timeframe_minutes: int, count: int) -> list[Candle]:
        return []


def test_prepare_symbols_subscribes_every_pair(settings):
    app = Application(settings)
    source = StubSource()
    app._source = source

    app._prepare_symbols()

    assert set(source.selected) == set(settings.symbols)
    assert app._broker_symbols


def test_select_symbol_failure_is_reported_not_raised(settings):
    app = Application(settings)
    source = StubSource(select_ok=False)
    app._source = source

    app._prepare_symbols()

    assert set(source.selected) == set(settings.symbols)
    messages = [entry.message for entry in app.diagnostics.recent(category="symbols")]
    assert any("subscribed" in message for message in messages)


@pytest.mark.integration
def test_application_starts_supervisors(synthetic_settings, tmp_path):
    synthetic_settings = synthetic_settings.model_copy(
        update={
            "storage": synthetic_settings.storage.model_copy(
                update={"db_path": tmp_path / "app.db"}
            )
        }
    )
    app = Application(synthetic_settings)
    app.start()
    try:
        assert app._outcomes is not None and app._outcomes.is_alive()
        assert app._reconnect is not None and app._reconnect.is_alive()
        time.sleep(0.2)
    finally:
        app.stop()
    assert not app.running
