"""Deterministic regression tests for the strategy-abstention audit.

Scope and limits
----------------
These tests pin down *why* strategies abstain and *which* stage of the
pipeline suppresses a signal. They never force a CALL/PUT outcome on real
market data and never weaken a validation gate to make a signal appear:

* supported/unsupported regimes only assert the *regime gate* marker, not a
  trade direction;
* candidate-preparation tests use synthetic StrategyResult objects to pin down
  assembly/consensus behaviour, not to manufacture market signals;
* no threshold is relaxed anywhere.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from binary_bot.core.application import Application
from binary_bot.core.event_bus import EventBus
from binary_bot.data.mt5_connector import MarketDataSource
from binary_bot.data.reconnect import ReconnectManager
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.data.types import (
    Candle,
    ConnectionState,
    DataSourceStatus,
    Direction,
    SymbolInfo,
    Tick,
)
from binary_bot.indicators import volatility as vi
from binary_bot.monitoring.health import HealthMonitor
from binary_bot.signals.generator import SignalGenerator
from binary_bot.signals.models import SignalCandidate
from binary_bot.signals.publisher import SignalPublisher
from binary_bot.signals.validator import SignalValidator
from binary_bot.strategies.base import StrategyContext, StrategyResult
from binary_bot.strategies.liquidity_strategy import LiquidityStrategy
from binary_bot.strategies.momentum_strategy import MomentumStrategy
from binary_bot.strategies.statistical_strategy import StatisticalStrategy
from binary_bot.strategies.strategy_manager import StrategyManager, default_strategies
from binary_bot.strategies.structure_strategy import StructureStrategy
from binary_bot.strategies.volatility_strategy import VolatilityStrategy
from tests.conftest import make_candles, make_ticks


def _m1_candles(count: int = 150, seed: int = 42):
    """Deterministic M1-like candles with realistic 5-8 pip ranges."""
    from datetime import timedelta

    import numpy as np

    rng = np.random.default_rng(seed)
    base = datetime(2026, 1, 1, tzinfo=UTC)
    price = 1.1000
    candles = []
    for index in range(count):
        open_price = price
        close = open_price + rng.normal(0.0, 0.0004)
        high = max(open_price, close) + abs(rng.normal(0.0, 0.0002))
        low = min(open_price, close) - abs(rng.normal(0.0, 0.0002))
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

ALL_STRATEGIES = [
    MomentumStrategy,
    StructureStrategy,
    VolatilityStrategy,
    LiquidityStrategy,
    StatisticalStrategy,
]

UNIVERSALLY_SUPPORTED = ("trending", "volatility_expansion")
# Every strategy overrides suitable_regimes; neither of these is in any of them.
UNIVERSALLY_UNSUPPORTED = ("unsuitable", "volatility_contraction")


def _context(candles, *, regime: str, regime_reasons: tuple[str, ...] = (), ticks=None):
    return StrategyContext(
        symbol="EURUSD",
        candles=candles,
        ticks=ticks or [],
        cutoff=candles[-1].time,
        regime=regime,
        regime_reasons=regime_reasons,
    )


# ---------------------------------------------------------------- regime gate
def test_spread_gate_compares_like_with_like():
    """EURUSD-like spread (0.09% of price) vs M1 ATR (~0.014% of price).

    Both are expressed in percent of price; the ratio is ~6x. The old code
    divided spread_percent (percent units) by atr_value (price units) and the
    ratio was ~90x, forcing "unsuitable" on essentially every live candle.
    """
    # 1 pip spread on a 1.10 pair is 0.0091% of price; a 15-point M1 ATR is
    # 0.136% of price. Same unit (percent), ratio ~0.07 -> must not trip.
    assessment = vi.classify_regime(
        atr_value=0.0015,
        atr_ratio=1.0,
        bb_width=0.01,
        realized_vol=None,
        trend_strength=22.0,
        spread_percent=0.0091,
        atr_percent=0.1364,
    )
    assert assessment.regime != "unsuitable" or not any(
        "spread" in reason for reason in assessment.reasons
    )


def test_spread_gate_still_fires_on_a_realistically_huge_spread():
    assessment = vi.classify_regime(
        atr_value=0.0015,
        atr_ratio=1.3,
        bb_width=0.05,
        realized_vol=None,
        trend_strength=22.0,
        spread_percent=1.0,  # 1% of price, ~7x ATR
        atr_percent=0.1364,
    )
    assert assessment.regime == "unsuitable"
    assert any("spread" in reason for reason in assessment.reasons)


def test_regime_from_candles_spread_gate_same_units():
    candles = _m1_candles(150)
    assessment = vi.regime_from_candles(candles, spread=0.0001)  # 1 pip
    assert not any("spread" in reason for reason in assessment.reasons)


# ------------------------------------------------------- abstention behaviour
@pytest.mark.parametrize("strategy_cls", ALL_STRATEGIES, ids=lambda cls: cls.name)
@pytest.mark.parametrize("regime", UNIVERSALLY_UNSUPPORTED)
def test_strategies_abstain_in_unsupported_regimes_with_precise_reason(strategy_cls, regime):
    candles = make_candles(120)
    classifier_detail = (
        "spread 1.0000% of price > 50% of ATR 0.0136%"
        if regime == "unsuitable"
        else "BB width narrow"
    )
    ctx = _context(candles, regime=regime, regime_reasons=(classifier_detail,))
    result = strategy_cls().evaluate(ctx)
    assert result.direction is Direction.NEUTRAL
    assert not result.passed
    assert result.strength == 0.0
    # Strategy-specific, with the classifier's own reason attached.
    assert strategy_cls.name in result.reason
    assert regime in result.reason
    assert classifier_detail in result.reason


@pytest.mark.parametrize("strategy_cls", ALL_STRATEGIES, ids=lambda cls: cls.name)
@pytest.mark.parametrize("regime", UNIVERSALLY_SUPPORTED)
def test_strategies_do_not_blame_regime_gate_in_supported_regimes(strategy_cls, regime):
    candles = make_candles(120)
    ctx = _context(candles, regime=regime, regime_reasons=("candidate regime",))
    result = strategy_cls().evaluate(ctx)
    # The strategy may abstain for its own documented reasons, but never with
    # the regime-gate marker in a supported regime.
    assert "unsuitable for" not in result.reason


@pytest.mark.parametrize("strategy_cls", ALL_STRATEGIES, ids=lambda cls: cls.name)
def test_insufficient_warm_up_abstains(strategy_cls):
    candles = make_candles(10)
    ctx = _context(candles, regime="trending")
    result = strategy_cls().evaluate(ctx)
    assert result.direction is Direction.NEUTRAL
    assert "insufficient candles" in result.reason


def test_manager_returns_nothing_and_notes_warm_up_shortfall(settings):
    bus = EventBus()
    manager = StrategyManager(settings, bus)
    context = SymbolContext(symbol="EURUSD")
    context.candles.extend(make_candles(10))
    results = manager.evaluate_symbol("EURUSD", context, context.candles[-1].time)
    assert results == []
    assert context.missing_reason is not None
    assert "insufficient candles" in context.missing_reason


def test_manager_propagates_classifier_reasons_to_strategies(settings):
    bus = EventBus()
    manager = StrategyManager(settings, bus)
    context = SymbolContext(symbol="EURUSD")
    candles = make_candles(300)
    context.candles.extend(candles)
    # A 1% spread on a 1.10 pair dwarfs any M1 ATR: classifier must force
    # "unsuitable" and every strategy must quote the classifier detail.
    context.ticks.extend(
        make_ticks(5, start=candles[-1].time, start_price=1.1, step=0.0)
    )
    huge = make_ticks(1, start=candles[-1].time, start_price=1.1, step=0.0)[0]
    context.ticks.clear()
    context.ticks.append(
        Tick(
            symbol="EURUSD",
            time=huge.time,
            bid=1.1,
            ask=1.111,  # ~1% spread
            volume=1.0,
            spread=0.011,
            source="test",
        )
    )
    results = manager.evaluate_symbol("EURUSD", context, candles[-1].time)
    assert results
    assert context.regime == "unsuitable"
    for result in results:
        assert result.direction is Direction.NEUTRAL
        assert "spread" in result.reason


# ----------------------------------------------------- candidate preparation
def _result(name, direction, *, strength, confidence, sample_size=300):
    return StrategyResult(
        strategy=name,
        symbol="EURUSD",
        direction=direction,
        strength=strength,
        confidence=confidence,
        passed=direction is not Direction.NEUTRAL,
        reason="synthetic assembly fixture",
        regime="trending",
        sample_size=sample_size,
        hypothesis="h",
    )


def test_generator_abstains_when_no_strategy_aligns(settings):
    generator = SignalGenerator(settings)
    results = [
        _result(name, Direction.NEUTRAL, strength=0.0, confidence=0.0)
        for name in default_strategies()
    ]
    candidate = generator.generate(
        "EURUSD",
        results,
        regime="trending",
        data_quality=0.95,
        prepared_at=datetime(2026, 1, 1, tzinfo=UTC),
        cutoff=datetime(2026, 1, 1, tzinfo=UTC),
    )
    assert candidate is None


def test_generator_assembles_candidate_from_aligned_strategies(settings):
    generator = SignalGenerator(settings)
    results = [
        _result("structure", Direction.CALL, strength=0.9, confidence=0.9),
        _result("momentum", Direction.CALL, strength=0.9, confidence=0.9),
        _result("statistical", Direction.CALL, strength=0.9, confidence=0.9),
    ]
    candidate = generator.generate(
        "EURUSD",
        results,
        regime="trending",
        data_quality=0.95,
        prepared_at=datetime(2026, 1, 1, tzinfo=UTC),
        cutoff=datetime(2026, 1, 1, tzinfo=UTC),
    )
    assert candidate is not None
    assert candidate.direction is Direction.CALL
    assert candidate.supporting_strategies
    assert candidate.data_quality == pytest.approx(0.95)


def test_validator_rejects_candidate_in_unsuitable_regime(settings):
    validator = SignalValidator(settings)
    candidate = SignalCandidate(
        symbol="EURUSD",
        direction=Direction.CALL,
        triggered_strategy="momentum",
        supporting_strategies=("structure",),
        strength=0.9,
        confidence=0.9,
        regime="unsuitable",
        explanation="fixture",
        data_quality=0.95,
        results=[_result("momentum", Direction.CALL, strength=0.9, confidence=0.9)],
        prepared_at=datetime(2026, 1, 1, tzinfo=UTC),
        cutoff=datetime(2026, 1, 1, tzinfo=UTC),
    )
    decision = validator.validate(candidate, regime="unsuitable")
    assert not decision.passed
    assert any("regime" in reason for reason in decision.reasons)


# --------------------------------------------------------- suppression reason
def test_publisher_records_no_candidate_prepared(settings, repos, tmp_path):
    from binary_bot.core.events import SignalSuppressed

    bus = EventBus()
    suppressed = []
    bus.subscribe(SignalSuppressed, suppressed.append)
    publisher = SignalPublisher(settings, repos, bus)
    context = SymbolContext(symbol="EURUSD")
    observed = datetime(2026, 1, 1, tzinfo=UTC)
    assert (
        publisher.publish("EURUSD", observed, None, observed, context, regime="trending")
        is None
    )
    assert suppressed
    assert suppressed[0].reason == "no candidate prepared"


# ---------------------------------------------------------- live diagnostics
class _LiveSource(MarketDataSource):
    name = "live-stub"

    def __init__(self) -> None:
        self.state = ConnectionState(
            status=DataSourceStatus.READY,
            broker="MetaQuotes Ltd.",
            server="MetaQuotes-Demo",
            server_timezone_offset_hours=3.0,
            time_mode="server-clock",
            offset_source="tick-detection(future-tick)",
            last_tick_time=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        )

    def connect(self) -> ConnectionState:
        return self.state

    def disconnect(self) -> None:
        return None

    def connection_state(self) -> ConnectionState:
        return self.state

    def discover_symbols(self, canonicals) -> dict[str, SymbolInfo]:
        return {}

    def get_tick(self, symbol) -> Tick | None:
        return None

    def get_ticks_range(self, symbol, start, end):
        return []

    def get_candles(self, symbol, timeframe_minutes, count):
        return []


def test_reconnect_manager_reports_live_state_to_callback(settings):
    received = []
    manager = ReconnectManager(
        settings,
        _LiveSource(),
        EventBus(),
        HealthMonitor(),
        poll_interval=0.01,
        on_live_state=received.append,
    )
    assert manager.step() == pytest.approx(0.01)
    assert received, "live connection state must reach the application"
    state = received[0]
    assert state.last_tick_time == datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    assert state.server_timezone_offset_hours == pytest.approx(3.0)
    assert state.time_mode == "server-clock"
    assert state.offset_source == "tick-detection(future-tick)"


def test_application_live_connection_cache_refreshes_snapshot(settings):
    app = Application(settings)
    app._running = True  # simulate a started app without touching MT5
    fresh = ConnectionState(
        status=DataSourceStatus.READY,
        server_timezone_offset_hours=3.0,
        last_tick_time=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
    )
    app._on_live_connection(fresh)
    snapshot = app.snapshot()
    assert snapshot["connection"] is fresh
    assert snapshot["connection"].last_tick_time == fresh.last_tick_time


# ------------------------------------------- live diagnostic binding (audit 2)
def test_snapshot_overlays_freshest_accepted_tick_into_connection(settings):
    """GUI 'Last tick (UTC)' must reflect ticks accepted from the subscribed
    pairs even when the connection_state() probe finds no tick of its own."""
    app = Application(settings)
    app._connection = ConnectionState(
        status=DataSourceStatus.READY,
        last_tick_time=None,  # startup probe found nothing
        server_timezone_offset_hours=2.0,
        time_mode="server-clock",
        offset_source="tick-detection(future-tick)",
    )

    class _Feed:
        def __init__(self, contexts):
            self._contexts = contexts

        @property
        def contexts(self):
            return dict(self._contexts)

    older = SymbolContext(symbol="EURUSD")
    newer = SymbolContext(symbol="GBPUSD")
    older.last_tick_time = datetime(2026, 12, 7, 14, 30, 1, tzinfo=UTC)
    newer.last_tick_time = datetime(2026, 12, 7, 14, 30, 9, tzinfo=UTC)
    app._feed = _Feed({"EURUSD": older, "GBPUSD": newer})

    snapshot = app.snapshot()
    connection = snapshot["connection"]
    assert connection.last_tick_time == newer.last_tick_time
    # Display copy only: cached detection state untouched.
    assert app._connection.last_tick_time is None


def test_snapshot_keeps_probe_tick_when_newer_than_contexts(settings):
    app = Application(settings)
    probe_tick = datetime(2026, 12, 7, 14, 30, 30, tzinfo=UTC)
    app._connection = ConnectionState(
        status=DataSourceStatus.READY,
        last_tick_time=probe_tick,
        server_timezone_offset_hours=2.0,
    )
    context = SymbolContext(symbol="EURUSD")
    context.last_tick_time = datetime(2026, 12, 7, 14, 30, 1, tzinfo=UTC)

    class _Feed:
        @property
        def contexts(self):
            return {"EURUSD": context}

    app._feed = _Feed()
    assert app.snapshot()["connection"].last_tick_time == probe_tick


def test_build_state_probes_beyond_first_accessible_symbol(monkeypatch):
    """_build_state must not depend on symbols_get() order: if the first
    accessible symbol has no usable tick, later ones are probed."""
    import types

    import binary_bot.data.mt5_connector as mt5_module
    from binary_bot.data.mt5_connector import MT5Connector

    fixed_now = datetime(2026, 12, 7, 14, 30, 0, tzinfo=UTC)
    tick_epoch_ms = int((fixed_now.timestamp() + 2 * 3600.0 - 1.0) * 1000)

    fake = types.SimpleNamespace()
    fake.TIMEFRAME_M1 = 1
    fake.initialize = lambda **kwargs: True
    fake.last_error = lambda: (0, "ok")
    server_epoch = fixed_now.timestamp() + 2 * 3600.0
    fake.terminal_info = lambda: types.SimpleNamespace(
        build=6259, connected=True,
        time_update=int(server_epoch), time_update_msc=int(server_epoch * 1000),
    )
    fake.account_info = lambda: types.SimpleNamespace(
        company="MetaQuotes Ltd.", server="MetaQuotes-Demo", login=1,
        currency="USD",
    )
    fake.symbols_get = lambda: [
        types.SimpleNamespace(name="DEADSTOCK", visible=True),  # no tick stream
        types.SimpleNamespace(name="EURUSD", visible=True),
    ]

    def symbol_info_tick(symbol):
        if symbol == "DEADSTOCK":
            return None
        return types.SimpleNamespace(
            symbol=symbol, time=tick_epoch_ms // 1000, time_msc=tick_epoch_ms,
            bid=1.1, ask=1.1002, last=0.0, volume=1.0, flags=2,
        )

    fake.symbol_info_tick = symbol_info_tick

    monkeypatch.setattr(mt5_module, "_load_mt5", lambda: fake)
    monkeypatch.setattr(mt5_module, "utc_now", lambda: fixed_now)
    monkeypatch.setattr(mt5_module, "discover_terminal", lambda path=None: "C:\\fake\\terminal64.exe")
    monkeypatch.setattr(mt5_module, "is_running", lambda: True)

    connector = MT5Connector(timeout=1.0)
    state = connector.connect()
    assert state.status is DataSourceStatus.CONNECTED
    assert state.last_tick_time is not None
