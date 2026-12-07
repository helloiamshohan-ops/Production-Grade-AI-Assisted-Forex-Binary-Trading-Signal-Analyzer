
from binary_bot.core.event_bus import EventBus
from binary_bot.core.events import SignalPublished, SignalSuppressed
from binary_bot.data.symbol_context import SymbolContext
from binary_bot.signals.generator import SignalGenerator
from binary_bot.signals.publisher import SignalPublisher
from binary_bot.signals.validator import SignalValidator
from binary_bot.strategies.strategy_manager import StrategyManager
from tests.conftest import make_candles


def _context(candles):
    context = SymbolContext(symbol="EURUSD")
    context.candles.extend(candles)
    context.last_tick_time = candles[-1].time
    context.last_price = candles[-1].close
    return context


def test_candidate_to_publication(settings, repos):
    candles = make_candles(300)
    bus = EventBus()
    manager = StrategyManager(settings, bus)
    context = _context(candles)
    results = manager.evaluate_symbol("EURUSD", context, candles[-1].time)
    generator = SignalGenerator(settings)
    candidate = generator.generate(
        "EURUSD",
        results,
        regime=context.regime,
        data_quality=0.95,
        prepared_at=candles[-1].time,
        cutoff=candles[-1].time,
    )
    if candidate is None:
        # No strategy alignment on this deterministic series: the pipeline must
        # suppress, not fabricate.
        suppressed = []
        bus.subscribe(SignalSuppressed, lambda event: suppressed.append(event))
        publisher = SignalPublisher(settings, repos, bus)
        assert (
            publisher.publish(
                "EURUSD", candles[-1].time, None, candles[-1].time, context, regime=context.regime
            )
            is None
        )
        assert suppressed
        return

    published = []
    bus.subscribe(SignalPublished, lambda event: published.append(event))
    publisher = SignalPublisher(settings, repos, bus)
    signal = publisher.publish(
        "EURUSD", candles[-1].time, candidate, candles[-1].time, context, regime=context.regime
    )
    assert signal is not None
    assert len(published) == 1
    assert repos.signals.count() == 1
    assert len(repos.evaluations.list_for_signal(signal.id)) > 0


def test_duplicate_publication_blocked(settings, repos):
    candles = make_candles(300)
    bus = EventBus()
    manager = StrategyManager(settings, bus)
    context = _context(candles)
    results = manager.evaluate_symbol("EURUSD", context, candles[-1].time)
    candidate = SignalGenerator(settings).generate(
        "EURUSD",
        results,
        regime=context.regime,
        data_quality=0.95,
        prepared_at=candles[-1].time,
        cutoff=candles[-1].time,
    )
    if candidate is None:
        return
    publisher = SignalPublisher(settings, repos, bus)
    assert (
        publisher.publish(
            "EURUSD", candles[-1].time, candidate, candles[-1].time, context, regime=context.regime
        )
        is not None
    )
    assert (
        publisher.publish(
            "EURUSD", candles[-1].time, candidate, candles[-1].time, context, regime=context.regime
        )
        is None
    )
    assert repos.signals.count() == 1


def test_validator_rejects_low_quality(settings):
    from binary_bot.data.types import Direction
    from binary_bot.signals.models import SignalCandidate

    candidate = SignalCandidate(
        symbol="EURUSD",
        direction=Direction.CALL,
        triggered_strategy="structure",
        supporting_strategies=("momentum",),
        strength=0.9,
        confidence=0.9,
        regime="trending",
        explanation="test",
        data_quality=0.2,
    )
    decision = SignalValidator(settings).validate(candidate, regime="trending")
    assert not decision.passed
    assert any("data quality" in reason for reason in decision.reasons)


def test_material_conflict_suppresses(settings, repos):
    candles = make_candles(300)
    context = _context(candles)
    bus = EventBus()
    suppressed = []
    bus.subscribe(SignalSuppressed, lambda event: suppressed.append(event))
    publisher = SignalPublisher(settings, repos, bus)
    publisher.publish(
        "EURUSD", candles[-1].time, None, candles[-1].time, context, regime=context.regime
    )
    assert suppressed
    assert repos.signals.count() == 0
