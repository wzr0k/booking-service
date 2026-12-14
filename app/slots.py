from collections.abc import Iterable
from datetime import UTC, datetime, time, timedelta
from datetime import date as date_type

from app.models import Booking, WorkingHours


def _combine(day: date_type, t: time) -> datetime:
    return datetime(day.year, day.month, day.day, t.hour, t.minute, t.second, tzinfo=UTC)


def _as_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC.

    PostgreSQL returns aware timestamps for DateTime(timezone=True), but SQLite
    (tests and the local demo) returns naive ones, which breaks comparisons.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def generate_slots(
    working_hours: Iterable[WorkingHours],
    bookings: Iterable[Booking],
    target_date: date_type,
    now: datetime | None = None,
) -> list[datetime]:
    """Return free slot start times (UTC) for a given date.

    * Use working hours matching target_date.weekday().
    * Step from start_time to end_time by slot_duration_minutes.
    * Drop slots that overlap an active booking.
    * Drop slots in the past (relative to now UTC).
    """
    now = _as_utc(now) if now else datetime.now(UTC)

    weekday = target_date.weekday()
    relevant = [wh for wh in working_hours if wh.weekday == weekday]
    if not relevant:
        return []

    active = [b for b in bookings if b.status == "active"]
    result: list[datetime] = []

    for wh in relevant:
        duration = timedelta(minutes=wh.slot_duration_minutes)
        cursor = _combine(target_date, wh.start_time)
        end = _combine(target_date, wh.end_time)

        while cursor + duration <= end:
            slot_start = cursor
            slot_end = cursor + duration
            cursor = slot_end

            if slot_start < now:
                continue

            # A slot is busy if it overlaps any active booking.
            overlaps = any(
                _as_utc(b.start_at) < slot_end
                and _as_utc(b.start_at) + timedelta(minutes=b.duration_minutes) > slot_start
                for b in active
            )
            if overlaps:
                continue

            result.append(slot_start)

    result.sort()
    return result


def slot_matches_working_hours(
    working_hours: Iterable[WorkingHours], start_at: datetime
) -> WorkingHours | None:
    """Return the WorkingHours entry that contains the slot start, or None."""
    start_at = _as_utc(start_at)
    weekday = start_at.weekday()
    slot_time = start_at.timetz().replace(tzinfo=None)
    for wh in working_hours:
        if wh.weekday != weekday:
            continue
        if wh.start_time <= slot_time < wh.end_time:
            return wh
    return None
