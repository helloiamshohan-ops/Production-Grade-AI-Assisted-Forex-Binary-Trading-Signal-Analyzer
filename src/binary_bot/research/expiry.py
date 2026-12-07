"""Expiry evaluation for one-minute binary contracts.

A one-minute contract entered at ``entry_time`` expires at
``entry_time + expiry_seconds``. The settlement price is the **first valid
observable price at or after the expiry timestamp** - never a price from before
it and never a fabricated value.

Two evaluation modes are provided:

``tick``
    Preferred. Uses the first :class:`~binary_bot.data.types.Tick` whose time is
    at or after the expiry timestamp.
``next_open``
    OHLC-only approximation. The first observable price at or after the expiry
    of candle ``i`` (which opens at ``T``) is the open of candle ``i + 1`` (which
    opens at ``T + 60s``). This is the closest OHLC representation of the tick
    rule.
``same_close``
    Legacy approximation retained for reproducing older reports: the close of
    the entry candle. The close is the *last* tick *before* the expiry
    timestamp, so it can disagree with the tick rule at the boundary. It is
    kept only for backward compatibility and is documented as an approximation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from binary_bot.data.data_validator import validate_tick
from binary_bot.data.types import Candle, Direction, Tick
from binary_bot.utils.time_utils import as_utc, utc_now

TICK_MODE = "tick"
NEXT_OPEN_MODE = "next_open"
SAME_CLOSE_MODE = "same_close"
VALID_MODES = (TICK_MODE, NEXT_OPEN_MODE, SAME_CLOSE_MODE)


@dataclass(frozen=True, slots=True)
class ExpiryEvaluation:
    """Result of evaluating one contract at expiry."""

    entry_time: datetime
    expiry_time: datetime
    entry_price: float
    exit_price: float
    exit_time: datetime | None
    outcome: str  # win | loss | tie
    mode: str


def resolve_outcome(direction: Direction, entry_price: float, exit_price: float) -> str:
    """Classify a resolved contract. A tie returns the stake (void)."""
    if exit_price > entry_price:
        return "win" if direction is Direction.CALL else "loss"
    if exit_price < entry_price:
        return "win" if direction is Direction.PUT else "loss"
    return "tie"


def first_tick_at_or_after(
    ticks: list[Tick],
    moment: datetime,
    *,
    now: datetime | None = None,
) -> Tick | None:
    """Return the earliest *valid* tick at or after ``moment``.

    Validity uses the same rules as the live ingest path, so a corrupted or
    future-dated tick can never become a settlement price.
    """
    reference = utc_now() if now is None else as_utc(now)
    target = as_utc(moment)
    best: tuple[datetime, Tick] | None = None
    for tick in ticks:
        tick_time = as_utc(tick.time)
        if tick_time < target:
            continue
        if not validate_tick(tick, now=reference).valid:
            continue
        if best is None or tick_time < best[0]:
            best = (tick_time, tick)
    return best[1] if best is not None else None


def evaluate_tick_expiry(
    *,
    direction: Direction,
    entry_time: datetime,
    entry_price: float,
    expiry_time: datetime,
    ticks: list[Tick],
    now: datetime | None = None,
) -> ExpiryEvaluation | None:
    """Settle from the first observable tick at or after ``expiry_time``.

    Returns ``None`` when no valid tick has yet been observed at or after the
    expiry timestamp - the caller must retry later rather than guess.
    """
    tick = first_tick_at_or_after(ticks, expiry_time, now=now)
    if tick is None:
        return None
    return ExpiryEvaluation(
        entry_time=as_utc(entry_time),
        expiry_time=as_utc(expiry_time),
        entry_price=float(entry_price),
        exit_price=float(tick.bid),
        exit_time=as_utc(tick.time),
        outcome=resolve_outcome(direction, entry_price, tick.bid),
        mode=TICK_MODE,
    )


def evaluate_ohlc_expiry(
    *,
    direction: Direction,
    entry_candle: Candle,
    next_candle: Candle | None = None,
    expiry_seconds: float = 60.0,
    mode: str = NEXT_OPEN_MODE,
) -> ExpiryEvaluation | None:
    """Settle from OHLC candles only.

    ``next_open`` (default) uses the open of the following candle - the first
    observable price at or after the expiry timestamp. ``same_close`` reproduces
    the legacy close-of-entry-candle rule.
    """
    if mode not in {NEXT_OPEN_MODE, SAME_CLOSE_MODE}:
        raise ValueError(f"unknown OHLC expiry mode: {mode}")
    entry_time = as_utc(entry_candle.time)
    expiry_time = entry_time + timedelta(seconds=expiry_seconds)
    if mode == SAME_CLOSE_MODE:
        exit_price = float(entry_candle.close)
        exit_time = expiry_time
    else:
        if next_candle is None:
            return None
        exit_price = float(next_candle.open)
        exit_time = as_utc(next_candle.time)
    return ExpiryEvaluation(
        entry_time=entry_time,
        expiry_time=expiry_time,
        entry_price=float(entry_candle.open),
        exit_price=exit_price,
        exit_time=exit_time,
        outcome=resolve_outcome(direction, entry_candle.open, exit_price),
        mode=mode,
    )
