"""Connection supervision and exponential-backoff reconnection.

The market-data source is checked periodically. When it is not live, the
manager re-initialises it with exponential backoff (capped, with optional
jitter) and publishes a :class:`ConnectionChanged` event on every transition.
Recovery never fabricates data: until ``connect`` reports a live state, the
readers keep rejecting ticks and the scheduler keeps suppressing.

This implements FR-1.8 (automatic reconnection with backoff, retry caps and
resumption). It is deliberately independent of MT5 so it can be tested against
any :class:`~binary_bot.data.mt5_connector.MarketDataSource`.
"""

from __future__ import annotations

import random
import threading
from collections.abc import Callable

from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import ConnectionChanged
from binary_bot.data.mt5_connector import MarketDataSource
from binary_bot.data.types import ConnectionState
from binary_bot.monitoring.health import HealthMonitor
from binary_bot.utils.logging import get_logger

log = get_logger("data.reconnect", "mt5")


class ReconnectManager(threading.Thread):
    """Supervises a market-data source and reconnects it when it drops."""

    def __init__(
        self,
        settings,
        source: MarketDataSource,
        event_bus: EventBus,
        health: HealthMonitor,
        *,
        poll_interval: float = 5.0,
        jitter: float = 0.0,
        on_recovered: Callable[[], None] | None = None,
        on_live_state: Callable[[ConnectionState], None] | None = None,
    ) -> None:
        super().__init__(name="reconnect-monitor", daemon=True)
        self._settings = settings
        self._source = source
        self._bus = event_bus
        self._health = health
        self._poll_interval = poll_interval
        self._jitter = jitter
        self._on_recovered = on_recovered
        self._on_live_state = on_live_state
        self._stop_event = threading.Event()
        self._delay = float(settings.mt5.reconnect_initial_delay)
        self._attempts = 0

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        log.info("Reconnect monitor started")
        while not self._stop_event.is_set():
            try:
                delay = self.step()
            except Exception:  # noqa: BLE001 - supervision must never die
                log.exception("Reconnect step failed")
                delay = self._poll_interval
            self._stop_event.wait(delay)
        log.info("Reconnect monitor stopped")

    def step(self) -> float:
        """Run one supervision cycle. Returns the seconds to wait next."""
        state = self._source.connection_state()
        if state.is_live_data:
            self._attempts = 0
            self._delay = float(self._settings.mt5.reconnect_initial_delay)
            # Keep the mt5 component fresh so the aggregate health does not
            # decay to "stale" merely because nothing published an event.
            self._health.set(
                "mt5",
                True,
                state.status.value,
                last_tick=state.last_tick_time.isoformat() if state.last_tick_time else None,
                offset_h=state.server_timezone_offset_hours,
            )
            if self._on_live_state is not None:
                try:
                    self._on_live_state(state)
                except Exception:  # noqa: BLE001 - freshness must never kill supervision
                    log.exception("live-state callback failed")
            return self._poll_interval

        self._bus.publish(ConnectionChanged(state))
        self._health.set("mt5", False, f"connection lost: {state.status.value}")

        max_attempts = int(self._settings.mt5.reconnect_max_attempts)
        if self._attempts >= max_attempts:
            # Retry cap reached: keep retrying, but only at the capped delay so
            # a dead terminal cannot spin the log or the CPU.
            log.warning(
                "Reconnect attempts exhausted (%d); retrying at %.0fs intervals",
                self._attempts,
                self._settings.mt5.reconnect_max_delay,
            )
            return float(self._settings.mt5.reconnect_max_delay)

        self._attempts += 1
        new_state = self._source.connect()
        if new_state.is_live_data:
            log.info("Reconnected to market data source")
            self._bus.publish(ConnectionChanged(new_state))
            self._health.set("mt5", True, "reconnected")
            self._attempts = 0
            self._delay = float(self._settings.mt5.reconnect_initial_delay)
            if self._on_recovered is not None:
                try:
                    self._on_recovered()
                except Exception:  # noqa: BLE001
                    log.exception("Post-reconnect recovery callback failed")
            return self._poll_interval

        self._delay = min(
            self._delay * float(self._settings.mt5.reconnect_backoff_factor),
            float(self._settings.mt5.reconnect_max_delay),
        )
        wait = self._delay
        if self._jitter > 0:
            wait *= 1.0 + random.uniform(-self._jitter, self._jitter)
        log.warning(
            "Reconnect attempt %d failed (%s); next attempt in %.1fs",
            self._attempts,
            new_state.status.value,
            wait,
        )
        return max(0.1, wait)

    @property
    def attempts(self) -> int:
        return self._attempts


def is_live(state: ConnectionState) -> bool:
    """Convenience predicate used by tests and diagnostics."""
    return state.is_live_data
