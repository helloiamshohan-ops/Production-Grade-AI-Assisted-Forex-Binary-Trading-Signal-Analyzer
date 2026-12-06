"""Thread-safe publish/subscribe event bus.

Workers publish immutable event dataclasses; the GUI subscribes and renders.
The bus never blocks publishers: subscriber callbacks are invoked on the
publisher's thread, so GUI subscribers must marshal to the Qt thread via a
signal (see ``gui.state``).
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

EventHandler = Callable[[Any], None]


class EventBus:
    """A minimal, thread-safe synchronous event bus.

    Attributes:
        drop_on_error: if True, a subscriber raising does not propagate to the
            publisher (the error is logged). Publisher code must never depend
            on subscriber success.
    """

    def __init__(self, *, drop_on_error: bool = True) -> None:
        self._handlers: dict[type, list[EventHandler]] = defaultdict(list)
        self._lock = threading.RLock()
        self._drop_on_error = drop_on_error
        self._published = 0

    def subscribe(self, event_type: type, handler: EventHandler) -> Callable[[], None]:
        """Register ``handler`` for ``event_type``. Returns an unsubscribe fn."""
        with self._lock:
            self._handlers[event_type].append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers = self._handlers.get(event_type)
                if handlers and handler in handlers:
                    handlers.remove(handler)

        return unsubscribe

    def publish(self, event: Any) -> int:
        """Dispatch ``event`` to subscribers of its concrete type.

        Returns the number of handlers invoked. Also dispatches to handlers
        registered for base classes (e.g. ``BinaryBotError``).
        """
        with self._lock:
            handlers: list[EventHandler] = []
            for registered, callbacks in list(self._handlers.items()):
                if isinstance(event, registered):
                    handlers.extend(callbacks)
            self._published += 1

        invoked = 0
        for handler in handlers:
            try:
                handler(event)
                invoked += 1
            except Exception:  # noqa: BLE001 - subscriber errors must not break publishers
                if self._drop_on_error:
                    log.exception("Event handler %r failed for %r", handler, event)
                else:
                    raise
        return invoked

    def handler_count(self, event_type: type | None = None) -> int:
        with self._lock:
            if event_type is None:
                return sum(len(h) for h in self._handlers.values())
            return len(self._handlers.get(event_type, []))

    @property
    def published(self) -> int:
        return self._published

    def clear(self) -> None:
        with self._lock:
            self._handlers.clear()
