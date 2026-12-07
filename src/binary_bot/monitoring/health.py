"""Component health monitoring."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime

from binary_bot.data.types import ConnectionState, DataSourceStatus
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import utc_now

log = get_logger("monitoring.health", "app")


@dataclass
class ComponentHealth:
    name: str
    healthy: bool
    message: str
    last_update: datetime = field(default_factory=utc_now)
    detail: dict[str, object] = field(default_factory=dict)
    # ``persistent`` marks one-shot startup checks (database schema, engine,
    # symbol mapping) that are not re-probed periodically. They keep their
    # verdict until re-evaluated instead of decaying to "stale" and dragging
    # the overall status to degraded. Live components stay refresh-based.
    persistent: bool = False


class HealthMonitor:
    """Aggregates component health into an overall status."""

    def __init__(self, *, stale_after_seconds: float = 15.0) -> None:
        self._components: dict[str, ComponentHealth] = {}
        self._lock = threading.Lock()
        self._stale_after = stale_after_seconds

    def update(self, component: ComponentHealth) -> None:
        with self._lock:
            self._components[component.name] = component

    def set(
        self,
        name: str,
        healthy: bool,
        message: str,
        *,
        persistent: bool = False,
        **detail: object,
    ) -> None:
        self.update(ComponentHealth(name, healthy, message, detail=dict(detail), persistent=persistent))

    def from_connection(self, state: ConnectionState) -> None:
        healthy = state.status in {
            DataSourceStatus.READY,
            DataSourceStatus.CONNECTED,
            DataSourceStatus.MARKET_CLOSED,
        }
        message = state.status.value
        if state.error:
            message += f": {state.error}"
        self.set(
            "mt5",
            healthy,
            message,
            broker=state.broker,
            server=state.server,
            last_tick=state.last_tick_time.isoformat() if state.last_tick_time else None,
        )

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            components = {
                name: {
                    "healthy": health.healthy,
                    "message": health.message,
                    "last_update": health.last_update.isoformat(),
                    "detail": health.detail,
                }
                for name, health in self._components.items()
            }
        stale = [
            name
            for name, health in self._components.items()
            if not health.persistent
            and (utc_now() - health.last_update).total_seconds() > self._stale_after
        ]
        overall = all(item["healthy"] for item in components.values()) and not stale
        return {
            "healthy": overall,
            "components": components,
            "stale": stale,
            "checked_at": utc_now().isoformat(),
        }

    def overall_healthy(self) -> bool:
        return bool(self.snapshot()["healthy"])
