"""Market-data validation.

Everything rejected here is rejected for a reason that is logged and surfaced
in diagnostics; the app never silently drops bad data and then claims quality.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from binary_bot.data.types import Candle, DataQuality, Tick
from binary_bot.utils.helpers import is_finite_number
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, utc_now

log = get_logger("data.data_validator", "market")

MIN_FOREX_PRICE = 0.00001
MAX_FOREX_PRICE = 100000.0


@dataclass
class ValidationReport:
    valid: bool
    reason: str | None = None
    field: str | None = None


@dataclass
class CleanResult:
    candles: list[Candle] = field(default_factory=list)
    removed: int = 0
    duplicates: int = 0
    out_of_order: int = 0
    invalid: int = 0
    reasons: list[str] = field(default_factory=list)


def validate_price(value: object) -> ValidationReport:
    if not is_finite_number(value):
        return ValidationReport(False, "non-finite", "price")
    price = float(value)  # type: ignore[arg-type]
    if price <= 0:
        return ValidationReport(False, "non-positive", "price")
    if price < MIN_FOREX_PRICE or price > MAX_FOREX_PRICE:
        return ValidationReport(False, "out-of-range", "price")
    return ValidationReport(True)


def validate_tick(tick: Tick, *, now: datetime | None = None) -> ValidationReport:
    reference = utc_now() if now is None else as_utc(now)
    if tick.time.tzinfo is None:
        return ValidationReport(False, "naive timestamp", "time")
    if as_utc(tick.time) > reference + timedelta(seconds=30):
        return ValidationReport(False, "future timestamp", "time")
    for name, value in (("bid", tick.bid), ("ask", tick.ask)):
        report = validate_price(value)
        if not report.valid:
            return ValidationReport(False, report.reason, name)
    if tick.bid > tick.ask:
        return ValidationReport(False, "bid > ask", "spread")
    if tick.spread is not None and tick.spread < 0:
        return ValidationReport(False, "negative spread", "spread")
    return ValidationReport(True)


def validate_candle(candle: Candle) -> ValidationReport:
    if candle.time.tzinfo is None:
        return ValidationReport(False, "naive timestamp", "time")
    for name in ("open", "high", "low", "close"):
        report = validate_price(getattr(candle, name))
        if not report.valid:
            return ValidationReport(False, report.reason, name)
    if candle.high < candle.low:
        return ValidationReport(False, "high < low", "ohlc")
    if candle.high < max(candle.open, candle.close):
        return ValidationReport(False, "high below body", "ohlc")
    if candle.low > min(candle.open, candle.close):
        return ValidationReport(False, "low above body", "ohlc")
    return ValidationReport(True)


def clean_candles(candles: list[Candle], *, symbol: str | None = None) -> CleanResult:
    """Sort, deduplicate and drop invalid candles. Never fabricates data."""
    result = CleanResult()
    if not candles:
        result.reasons.append("empty candle list")
        return result

    seen: set[datetime] = set()
    cleaned: list[Candle] = []
    previous_time: datetime | None = None
    for candle in sorted(candles, key=lambda c: c.time):
        report = validate_candle(candle)
        if not report.valid:
            result.invalid += 1
            result.removed += 1
            log.debug("Dropped invalid candle %s: %s", candle.time, report.reason)
            continue
        if candle.time in seen:
            result.duplicates += 1
            result.removed += 1
            continue
        if previous_time is not None and candle.time < previous_time:
            result.out_of_order += 1
        seen.add(candle.time)
        previous_time = candle.time
        cleaned.append(candle)

    result.candles = cleaned
    if result.invalid:
        result.reasons.append(f"{result.invalid} invalid candles")
    if result.duplicates:
        result.reasons.append(f"{result.duplicates} duplicate candles")
    if symbol:
        for candle in cleaned:
            candle.symbol = symbol
    return result


def assess_quality(
    *,
    symbol: str,
    ticks: list[Tick],
    candles: list[Candle],
    min_candles: int,
    tick_max_age: timedelta,
    candle_max_age: timedelta,
    now: datetime | None = None,
) -> DataQuality:
    """Compute a 0..1 data-quality score with explicit reasons."""
    reference = utc_now() if now is None else as_utc(now)
    quality = DataQuality(score=1.0, tick_count=len(ticks), candle_count=len(candles))

    valid_ticks = [t for t in ticks if validate_tick(t, now=reference).valid]
    quality.invalid_rows += len(ticks) - len(valid_ticks)

    if not valid_ticks:
        quality.score = 0.0
        quality.stale = True
        quality.add_reason("no valid ticks")
        return quality

    last_tick = max(t.time for t in valid_ticks)
    age = (reference - as_utc(last_tick)).total_seconds()
    quality.last_tick_age_seconds = age
    if age > tick_max_age.total_seconds():
        quality.stale = True
        quality.add_reason(f"last tick {age:.1f}s old (> {tick_max_age.total_seconds():.0f}s)")
        quality.score -= 0.5
    elif age > tick_max_age.total_seconds() * 0.6:
        quality.score -= 0.1
        quality.add_reason(f"tick age {age:.1f}s approaching limit")

    if len(candles) < min_candles:
        quality.insufficient_history = True
        quality.add_reason(f"{len(candles)} candles < required {min_candles}")
        quality.score -= 0.4

    if candles:
        last_candle_age = (reference - as_utc(candles[-1].time)).total_seconds()
        if last_candle_age > candle_max_age.total_seconds():
            quality.add_reason(f"last candle {last_candle_age:.0f}s old")
            quality.score -= 0.15

    quality.score = max(0.0, min(1.0, quality.score))
    return quality


def is_nan_or_inf(value: float) -> bool:
    return not math.isfinite(value)
