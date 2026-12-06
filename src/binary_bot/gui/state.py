"""GUI state store.

Workers never touch Qt. The store polls the application snapshot on a QTimer
(GUI thread) and subscribes to the event bus for feed items. Event handlers run
on worker threads; emitting a Qt signal from there is safe (queued connection).
"""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal

from binary_bot.core.events import ConnectionChanged, SignalPublished, SignalSuppressed


class GuiStore(QObject):
    updated = Signal()
    alert = Signal(str, str)  # level, message

    def __init__(self, application, *, interval_ms: int = 250, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self.snapshot: dict = {}
        self.signals: deque[SignalPublished] = deque(maxlen=200)
        self.suppressions: deque[SignalSuppressed] = deque(maxlen=200)
        self._unsubscribe = []
        self._last_published = 0
        self._last_suppressed = 0

        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

        bus = application.event_bus
        self._unsubscribe.append(bus.subscribe(SignalPublished, self._on_published))
        self._unsubscribe.append(bus.subscribe(SignalSuppressed, self._on_suppressed))
        self._unsubscribe.append(bus.subscribe(ConnectionChanged, self._on_connection))

    def shutdown(self) -> None:
        self._timer.stop()
        for unsubscribe in self._unsubscribe:
            unsubscribe()

    def refresh(self) -> None:
        try:
            self.snapshot = self._app.snapshot()
        except Exception as exc:  # noqa: BLE001 - never let polling kill the GUI
            self.alert.emit("error", f"snapshot failed: {exc}")
            return
        metrics = self.snapshot.get("metrics", {}).get("counters", {})
        published = int(metrics.get("signals_published", 0))
        suppressed = int(metrics.get("signals_suppressed", 0))
        if published < self._last_published or suppressed < self._last_suppressed:
            # Counter reset (e.g. restart): clear feed to avoid stale duplicates.
            self.signals.clear()
            self.suppressions.clear()
        self._last_published = published
        self._last_suppressed = suppressed
        self.updated.emit()

    # -- event handlers (worker threads) ------------------------------------- #
    def _on_published(self, event: SignalPublished) -> None:
        self.signals.appendleft(event)
        self.alert.emit("signal", f"{event.symbol} {event.direction}")

    def _on_suppressed(self, event: SignalSuppressed) -> None:
        self.suppressions.appendleft(event)

    def _on_connection(self, event: ConnectionChanged) -> None:
        state = event.state
        level = "ok" if state.is_live_data else "warning"
        self.alert.emit(level, f"MT5: {state.status.value}")

    # -- convenience --------------------------------------------------------- #
    def pair_snapshot(self, symbol: str) -> dict:
        return self.snapshot.get("symbols", {}).get(symbol, {})

    def connection(self):
        return self.snapshot.get("connection")

    def health(self) -> dict:
        return self.snapshot.get("health", {})
