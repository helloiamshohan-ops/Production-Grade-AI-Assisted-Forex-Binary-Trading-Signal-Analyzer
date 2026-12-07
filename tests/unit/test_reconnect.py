"""Regression tests for reconnection with exponential backoff (FR-1.8)."""

import pytest

from binary_bot.core.event_bus import EventBus
from binary_bot.data.mt5_connector import MarketDataSource
from binary_bot.data.reconnect import ReconnectManager
from binary_bot.data.types import Candle, ConnectionState, DataSourceStatus, SymbolInfo, Tick
from binary_bot.monitoring.health import HealthMonitor


class FakeSource(MarketDataSource):
    """Source whose connect() succeeds only after ``fail_times`` failures."""

    name = "fake"

    def __init__(self, fail_times: int) -> None:
        self.fail_times = fail_times
        self.connect_calls = 0
        self.state = ConnectionState(status=DataSourceStatus.DISCONNECTED)
        self.disconnected = False

    def connect(self) -> ConnectionState:
        self.connect_calls += 1
        if self.connect_calls <= self.fail_times:
            self.state = ConnectionState(
                status=DataSourceStatus.DISCONNECTED, error="still down"
            )
        else:
            self.state = ConnectionState(status=DataSourceStatus.READY)
        return self.state

    def disconnect(self) -> None:
        self.disconnected = True
        self.state = ConnectionState(status=DataSourceStatus.DISCONNECTED)

    def connection_state(self) -> ConnectionState:
        return self.state

    def discover_symbols(self, canonicals: tuple[str, ...]) -> dict[str, SymbolInfo]:
        return {}

    def get_tick(self, symbol: str) -> Tick | None:
        return None

    def get_ticks_range(self, symbol: str, start, end) -> list[Tick]:
        return []

    def get_candles(self, symbol: str, timeframe_minutes: int, count: int) -> list[Candle]:
        return []


def _manager(settings, source, *, on_recovered=None, poll_interval: float = 5.0):
    return ReconnectManager(
        settings,
        source,
        EventBus(),
        HealthMonitor(),
        poll_interval=poll_interval,
        on_recovered=on_recovered,
    )


def test_live_source_is_not_reconnected(settings):
    source = FakeSource(fail_times=0)
    source.state = ConnectionState(status=DataSourceStatus.READY)
    manager = _manager(settings, source)
    assert manager.step() == 5.0
    assert source.connect_calls == 0


def test_reconnect_uses_backoff_then_recovers(settings):
    source = FakeSource(fail_times=2)
    recovered = []
    manager = _manager(settings, source, on_recovered=lambda: recovered.append(True))

    first = manager.step()  # attempt 1 fails, delay grows to 2s
    assert source.connect_calls == 1
    assert first == pytest.approx(2.0)
    second = manager.step()  # attempt 2 fails, delay grows to 4s
    assert source.connect_calls == 2
    assert second == pytest.approx(4.0)
    third = manager.step()  # attempt 3 succeeds
    assert source.connect_calls == 3
    assert third == 5.0
    assert recovered == [True]
    assert manager.attempts == 0


def test_reconnect_cap_holds_at_max_delay(settings):
    settings = settings.model_copy(
        update={
            "mt5": settings.mt5.model_copy(
                update={
                    "reconnect_max_attempts": 3,
                    "reconnect_initial_delay": 1.0,
                    "reconnect_backoff_factor": 2.0,
                    "reconnect_max_delay": 7.0,
                }
            )
        }
    )
    source = FakeSource(fail_times=100)
    manager = _manager(settings, source)
    for _ in range(3):
        manager.step()
    assert source.connect_calls == 3
    # Cap reached: keep retrying but never faster than the capped delay.
    assert manager.step() == 7.0
    assert manager.step() == 7.0
    assert source.connect_calls == 3


def test_recovery_callback_failure_does_not_kill_supervision(settings):
    source = FakeSource(fail_times=0)

    def boom():
        raise RuntimeError("callback failed")

    manager = _manager(settings, source, on_recovered=boom)
    source.state = ConnectionState(status=DataSourceStatus.DISCONNECTED)
    assert manager.step() == 5.0
