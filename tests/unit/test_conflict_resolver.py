from datetime import UTC, datetime

from binary_bot.data.types import Direction
from binary_bot.signals.conflict_resolver import ConflictResolver
from binary_bot.strategies.base import StrategyResult


def _result(strategy, direction, strength=0.7, confidence=0.7, sample=300):
    return StrategyResult(
        strategy=strategy,
        symbol="EURUSD",
        direction=direction,
        strength=strength,
        confidence=confidence,
        passed=direction is not Direction.NEUTRAL and strength > 0,
        reason="test",
        regime="trending",
        sample_size=sample,
        hypothesis="test",
        evaluated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_three_call_two_neutral_resolves_call():
    results = [
        _result("structure", Direction.CALL),
        _result("momentum", Direction.CALL),
        _result("liquidity", Direction.CALL),
        _result("volatility", Direction.NEUTRAL),
        _result("statistical", Direction.NEUTRAL),
    ]
    resolution = ConflictResolver(min_agreement=0.1, min_ratio=0.5).resolve("EURUSD", results)
    assert not resolution.suppressed
    assert resolution.direction is Direction.CALL


def test_material_conflict_suppressed():
    results = [
        _result("structure", Direction.CALL),
        _result("liquidity", Direction.CALL),
        _result("momentum", Direction.PUT),
        _result("statistical", Direction.PUT),
        _result("volatility", Direction.NEUTRAL),
    ]
    resolution = ConflictResolver(
        min_agreement=0.01, min_ratio=0.5, conflict_suppress_ratio=0.4
    ).resolve("EURUSD", results)
    assert resolution.suppressed
    assert "conflict" in resolution.reason


def test_no_candidates_suppressed():
    resolution = ConflictResolver().resolve("EURUSD", [])
    assert resolution.suppressed


def test_correlated_strategies_discounted():
    correlated = [
        _result("structure", Direction.CALL, strength=0.9, confidence=0.9),
        _result("liquidity", Direction.CALL, strength=0.9, confidence=0.9),
    ]
    independent = [
        _result("volatility", Direction.CALL, strength=0.9, confidence=0.9),
        _result("momentum", Direction.CALL, strength=0.9, confidence=0.9),
    ]
    correlated_resolution = ConflictResolver(min_agreement=5.0).resolve("EURUSD", correlated)
    independent_resolution = ConflictResolver(min_agreement=5.0).resolve("EURUSD", independent)
    assert correlated_resolution.suppressed
    assert independent_resolution.suppressed
    # Correlated weights are lower for the same nominal strength.
    assert sum(correlated_resolution.weights.values()) < sum(
        independent_resolution.weights.values()
    )


def test_weak_single_candidate_suppressed():
    results = [_result("structure", Direction.CALL, strength=0.2, confidence=0.3)]
    resolution = ConflictResolver(min_agreement=0.1).resolve("EURUSD", results)
    assert resolution.suppressed
