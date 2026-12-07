"""Main dashboard."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from binary_bot import __version__
from binary_bot.gui.components.pair_card import PairCard
from binary_bot.gui.components.signal_feed import SignalFeed
from binary_bot.gui.components.status_badge import StatusBadge
from binary_bot.gui.pages.history_page import HistoryPage
from binary_bot.gui.pages.mt5_page import MT5Page
from binary_bot.gui.pages.performance_page import PerformancePage
from binary_bot.gui.pages.settings_page import SettingsPage
from binary_bot.gui.pages.strategies_page import StrategiesPage
from binary_bot.utils.time_utils import format_local, utc_now


class Dashboard(QWidget):
    def __init__(self, application, store, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self._store = store
        self._cards: dict[str, PairCard] = {}
        self._build()
        self._store.updated.connect(self.refresh)
        self._clock = QTimer(self)
        self._clock.timeout.connect(self._update_clock)
        self._clock.start(1000)

    # -- construction -------------------------------------------------------- #
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_header())

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        for symbol in self._app.settings.symbols:
            card = PairCard(symbol)
            self._cards[symbol] = card
            cards_row.addWidget(card, 1)
        layout.addLayout(cards_row)

        lower = QHBoxLayout()
        lower.setSpacing(12)

        feed_frame = QFrame()
        feed_frame.setObjectName("card")
        feed_layout = QVBoxLayout(feed_frame)
        feed_layout.setContentsMargins(12, 12, 12, 12)
        feed_title = QLabel("Live signal feed")
        feed_title.setObjectName("title")
        feed_layout.addWidget(feed_title)
        self._feed = SignalFeed()
        feed_layout.addWidget(self._feed)
        lower.addWidget(feed_frame, 2)

        self._tabs = QTabWidget()
        self._history = HistoryPage(self._app)
        self._history.populate_pairs(list(self._app.settings.symbols))
        self._strategies = StrategiesPage(self._app, self._store)
        self._performance = PerformancePage(self._app)
        self._mt5 = MT5Page(self._app, self._store)
        self._settings = SettingsPage(self._app, self._store)
        self._tabs.addTab(self._history, "History")
        self._tabs.addTab(self._strategies, "Strategies")
        self._tabs.addTab(self._performance, "Performance")
        self._tabs.addTab(self._mt5, "MT5")
        self._tabs.addTab(self._settings, "Settings")
        self._tabs.currentChanged.connect(self._on_tab_changed)
        lower.addWidget(self._tabs, 3)

        layout.addLayout(lower, 1)
        scroll.setWidget(container)
        outer.addWidget(scroll, 1)

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("card")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 12, 16, 12)

        title = QLabel("Binary Bot")
        title.setObjectName("title")
        version = QLabel(f"v{__version__}")
        version.setObjectName("subtitle")
        layout.addWidget(title)
        layout.addWidget(version)
        layout.addSpacing(20)

        self._connection = StatusBadge("disconnected", "neutral")
        self._health = StatusBadge("health: unknown", "neutral")
        self._clock_label = QLabel("—")
        self._clock_label.setObjectName("subtitle")
        layout.addWidget(self._connection)
        layout.addWidget(self._health)
        layout.addStretch(1)
        layout.addWidget(self._clock_label)
        return header

    # -- refreshing ---------------------------------------------------------- #
    def _on_tab_changed(self, index: int) -> None:
        widget = self._tabs.widget(index)
        if widget is not None and hasattr(widget, "refresh"):
            widget.refresh()

    def _update_clock(self) -> None:
        self._clock_label.setText(format_local(utc_now()))

    def refresh(self) -> None:
        snapshot = self._store.snapshot
        for symbol, card in self._cards.items():
            card.update_from_snapshot(snapshot.get("symbols", {}).get(symbol, {}))
        self._feed.set_items(list(self._store.signals))

        connection = snapshot.get("connection")
        if connection is not None:
            status = connection.status.value
            healthy = connection.is_live_data
            self._connection.set_status(status, "ok" if healthy else "error")

        health = snapshot.get("health", {})
        healthy = bool(health.get("healthy"))
        self._health.set_status(
            "health: ok" if healthy else "health: degraded",
            "ok" if healthy else "warning",
        )
        if healthy:
            self._health.setToolTip("All health checks passing")
        else:
            components = health.get("components", {}) or {}
            stale = set(health.get("stale", []) or [])
            problems = []
            for name, component in components.items():
                if not component.get("healthy"):
                    problems.append(f"{name}: {component.get('message', 'unhealthy')}")
                elif name in stale:
                    problems.append(f"{name}: stale (last update > 15s ago)")
            tooltip = "Unhealthy/stale components — " + "; ".join(problems) if problems else (
                "Health degraded (details unavailable)"
            )
            self._health.setToolTip(tooltip)

        current_index = self._tabs.currentIndex()
        widget = self._tabs.widget(current_index)
        if widget is not None and current_index in {1, 3} and hasattr(widget, "refresh"):
            widget.refresh()

        if self._history._pair.count() <= 1:
            self._history.populate_pairs(list(self._app.settings.symbols))
