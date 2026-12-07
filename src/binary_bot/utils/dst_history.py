"""Historical timestamp assignment for MT5 wall-clock-carried epochs.

MT5 carries the *broker server wall clock* inside epoch-shaped fields. A
single offset ("current") applied to every row in a history that spans a
broker DST transition mis-assigns rows from the other segment by one hour —
e.g. winter candles stamped an hour early while the broker is on summer
time. This module assigns each row its segment's offset instead.

Layers:

1.  With ``rule="eu"`` or ``rule="us"`` configured, each row is classified
    summer/winter from its wall date (EU: last Sunday of March → last
    Sunday of October; US: second Sunday of March → first Sunday of
    November). The winter offset ``w`` is derived from the trusted current
    offset: inside the summer window the current offset *is* the summer
    offset, so ``w = current − 1``; otherwise ``w = current``.
2.  The autumn fall-back hour is ambiguous in wall labels (the same local
    hour happens twice). It is resolved from raw carried epochs within the
    duplicated hour on the transition Sunday: the epoch steps backward
    (~3540 s) exactly once, separating the summer pass from the winter
    pass. Both passes are then labelled with their own offset.
3.  Without a rule there is deliberately no correction at all — only
    detection. The skipped spring hour typically falls on a Sunday with no
    candles, so it is invisible in the data, and guessing would be
    fabrication. Pre-transition rows keep the blind-current-offset value
    and candle order is restored downstream by sorting; a seam warning is
    emitted for the operator and ``mt5.broker_dst_rule`` is recommended for
    multi-season fidelity.
4.  Rows are never dropped, invented or reordered here; offsets are whole
    hours within ±14.
"""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, time

RULE_EU = "eu"
RULE_US = "us"
RULES = (RULE_EU, RULE_US)

_MAX_ABS_OFFSET_HOURS = 14.0
# Raw epoch step-back at a fall seam (seconds).
_FALL_BACK_JUMP_SECONDS = 1800.0


def _last_sunday(year: int, month: int) -> date:
    cal = calendar.monthcalendar(year, month)
    sundays = [week[calendar.SUNDAY] for week in cal if week[calendar.SUNDAY]]
    return date(year, month, max(sundays))


def _nth_sunday(year: int, month: int, n: int) -> date:
    cal = calendar.monthcalendar(year, month)
    seen = 0
    for week in cal:
        day = week[calendar.SUNDAY]
        if day:
            seen += 1
            if seen == n:
                return date(year, month, day)
    raise AssertionError("unreachable")


def _season_dates(rule: str, year: int) -> tuple[date, date]:
    if rule == RULE_EU:
        return _last_sunday(year, 3), _last_sunday(year, 10)
    return _nth_sunday(year, 3, 2), _nth_sunday(year, 11, 1)


def _is_summer_utc(rule: str, moment: datetime) -> bool:
    """Determine the current broker DST season from the UTC transition instant.

    EU transitions occur at 01:00 UTC; US transitions occur at 07:00 UTC in
    spring (02:00 EST) and 06:00 UTC in autumn (02:00 EDT). Comparing UTC
    clock hours as though they were broker wall hours causes one-hour
    misclassification windows around each transition.
    """
    instant = moment.astimezone(UTC) if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
    spring, fall = _season_dates(rule, instant.year)
    if rule == RULE_EU:
        start_hour, end_hour = 1, 1
    elif rule == RULE_US:
        start_hour, end_hour = 7, 6
    else:
        return False

    start = datetime.combine(spring, time(start_hour), tzinfo=UTC)
    end = datetime.combine(fall, time(end_hour), tzinfo=UTC)
    return start <= instant < end


def _is_summer_day(rule: str, wall: datetime, winter_offset: float) -> bool:
    y = wall.year
    spring, fall = _season_dates(rule, y)
    d = wall.date()
    if rule == RULE_EU:
        w = int(round(winter_offset))
        if d == spring:
            return wall.hour >= w + 2  # first summer label hour (01:00 UTC switch)
        if d == fall:
            return wall.hour < w + 1  # before the switch; duplicated hour excluded
    else:
        if d == spring:
            return wall.hour >= 3  # 02:00 → 03:00 local switch
        if d == fall:
            return wall.hour < 2  # before 02:00 switch; duplicated hour excluded
    return spring < d < fall


def _duplicated_hour(rule: str, wall: datetime, winter_offset: float) -> int | None:
    """Hour of the local wall clock that occurs twice on the fall Sunday."""
    spring, fall = _season_dates(rule, wall.year)
    if wall.date() != fall or rule not in RULES:
        return None
    if rule == RULE_EU:
        return int(round(winter_offset)) + 1  # e.g. EET: 03:00–03:59 twice
    return 1  # US: 01:00–01:59 twice


def assign_utc_times(
    epochs: list[float],
    current_offset_hours: float,
    *,
    rule: str | None = None,
    now: datetime | None = None,
) -> tuple[list[datetime], bool, bool]:
    """Assign aware-UTC datetimes to MT5 wall-clock-carried epochs.

    ``epochs`` in delivered order (wall-clock chronological). ``now``
    anchors the season of the trusted current offset (defaults to the
    batch's newest row, fine for recent warm-up data). Returns
    ``(assigned, dst_seam_seen, rule_applied)``.
    """
    count = len(epochs)
    if count == 0:
        return [], False, False

    current = float(current_offset_hours)
    wall = [datetime.fromtimestamp(float(e), tz=UTC) for e in epochs]
    # "now" is a UTC instant supplied by the connector. If omitted,
    # derive an approximate UTC anchor from the newest broker-wall epoch and
    # the trusted current offset (not by treating that epoch as UTC).
    if now is not None:
        now_utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    else:
        now_utc = datetime.fromtimestamp(float(epochs[-1]) - current * 3600.0, tz=UTC)
    seam_seen = any(
        float(epochs[i]) - float(epochs[i + 1]) > _FALL_BACK_JUMP_SECONDS
        for i in range(count - 1)
    )

    if rule not in RULES:
        merged = [datetime.fromtimestamp(float(e) - current * 3600.0, tz=UTC) for e in epochs]
        return merged, seam_seen, False

    w = current - 1.0 if _is_summer_utc(rule, now_utc) else current
    if abs(w) > _MAX_ABS_OFFSET_HOURS:
        w = current  # implausible; do not magnify a bad input
    s = w + 1.0
    offsets = [s if _is_summer_day(rule, wt, w) else w for wt in wall]

    # Resolve the duplicated fall-back hour from raw epochs: on the fall
    # Sunday, rows with the duplicated wall hour are summer until the raw
    # epoch steps backward, then winter.
    year_seen: set[int] = set()
    for i in range(count):
        h = _duplicated_hour(rule, wall[i], w)
        if h is None or wall[i].hour != h:
            continue
        if wall[i].year in year_seen:
            continue
        year_seen.add(wall[i].year)
        in_summer_pass = True
        prev_epoch = float(epochs[i])
        for j in range(i, count):
            wj = wall[j]
            hj = _duplicated_hour(rule, wj, w)
            if wj.date() != wall[i].date() or hj != h:
                break
            if float(epochs[j]) < prev_epoch - _FALL_BACK_JUMP_SECONDS:
                in_summer_pass = False  # epoch stepped backward: winter pass
            offsets[j] = s if in_summer_pass else w
            prev_epoch = float(epochs[j])

    assigned = [
        datetime.fromtimestamp(float(e) - o * 3600.0, tz=UTC)
        for e, o in zip(epochs, offsets, strict=True)
    ]
    return assigned, seam_seen, True
