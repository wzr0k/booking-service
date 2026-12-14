from datetime import UTC, date, datetime, time

from app.models import Booking, WorkingHours
from app.slots import generate_slots


def _wh(weekday: int, start: time, end: time, dur: int) -> WorkingHours:
    return WorkingHours(
        id=1,
        master_id=1,
        weekday=weekday,
        start_time=start,
        end_time=end,
        slot_duration_minutes=dur,
    )


def test_slots_sliced_by_working_hours() -> None:
    target = date(2030, 1, 2)
    assert target.weekday() == 2
    wh = _wh(2, time(9, 0), time(11, 0), 30)
    slots = generate_slots([wh], [], target, now=datetime(2020, 1, 1, tzinfo=UTC))
    assert len(slots) == 4
    assert slots[0] == datetime(2030, 1, 2, 9, 0, tzinfo=UTC)
    assert slots[-1] == datetime(2030, 1, 2, 10, 30, tzinfo=UTC)


def test_busy_slots_excluded() -> None:
    target = date(2030, 1, 2)
    wh = _wh(2, time(9, 0), time(11, 0), 30)
    booking = Booking(
        id=1,
        master_id=1,
        client_name="A",
        client_contact="@a",
        start_at=datetime(2030, 1, 2, 9, 30, tzinfo=UTC),
        duration_minutes=30,
        status="active",
    )
    slots = generate_slots(
        [wh], [booking], target, now=datetime(2020, 1, 1, tzinfo=UTC)
    )
    assert datetime(2030, 1, 2, 9, 30, tzinfo=UTC) not in slots
    assert len(slots) == 3


def test_past_slots_excluded() -> None:
    target = date(2030, 1, 2)
    wh = _wh(2, time(9, 0), time(11, 0), 30)
    now = datetime(2030, 1, 2, 10, 0, tzinfo=UTC)
    slots = generate_slots([wh], [], target, now=now)
    assert all(s >= now for s in slots)
    assert datetime(2030, 1, 2, 9, 0, tzinfo=UTC) not in slots


def test_generate_slots_with_naive_booking_start_at() -> None:
    """SQLite returns naive datetimes; overlapping check must not raise."""
    from datetime import date, time

    from app.models import Booking, WorkingHours

    day = date(2030, 1, 7)  # Monday
    wh = WorkingHours(
        master_id=1, weekday=0, start_time=time(9, 0), end_time=time(12, 0),
        slot_duration_minutes=60,
    )
    booking = Booking(
        master_id=1, client_name="A", client_contact="@a",
        start_at=datetime(2030, 1, 7, 9, 0),  # naive, as SQLite returns it
        duration_minutes=60, status="active",
    )
    slots = generate_slots([wh], [booking], day, now=datetime(2029, 1, 1, tzinfo=UTC))
    assert [s.hour for s in slots] == [10, 11]
