import logging
from datetime import UTC, datetime, timedelta
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Booking, Master, WorkingHours
from app.notify import notify_master_new_booking
from app.schemas import BookingCreate, BookingOut, BookingUpdate
from app.security import get_master_or_404
from app.slots import slot_matches_working_hours

logger = logging.getLogger("booking.api")
router = APIRouter(prefix="/bookings", tags=["bookings"])



@router.post("", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
async def create_booking(
    payload: BookingCreate, session: AsyncSession = Depends(get_session)
) -> Booking:
    master: Master = await get_master_or_404(session, payload.master_id)

    start_at = payload.start_at
    if start_at.tzinfo is None:
        start_at = start_at.replace(tzinfo=UTC)
    else:
        start_at = start_at.astimezone(UTC)

    now = datetime.now(UTC)
    if start_at < now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot book a slot in the past",
        )

    wh_result = await session.execute(
        select(WorkingHours).where(WorkingHours.master_id == master.id)
    )
    working_hours = list(wh_result.scalars().all())
    wh = slot_matches_working_hours(working_hours, start_at)
    if wh is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Slot is outside working hours",
        )

    # Fast 409 pre-check before relying on the DB constraint.
    existing = await session.execute(
        select(Booking).where(
            Booking.master_id == master.id,
            Booking.start_at == start_at,
            Booking.status == "active",
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot already booked",
        )

    booking = Booking(
        master_id=master.id,
        client_name=payload.client_name,
        client_contact=payload.client_contact,
        start_at=start_at,
        duration_minutes=wh.slot_duration_minutes,
        status="active",
    )
    session.add(booking)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        # DB-level partial unique index caught a race condition.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot already booked",
        ) from None

    await session.refresh(booking)
    await notify_master_new_booking(
        master.telegram_chat_id, booking.client_name, booking.start_at.isoformat()
    )
    return booking


@router.delete("/{booking_id}", response_model=BookingOut)
async def cancel_booking(
    booking_id: int, session: AsyncSession = Depends(get_session)
) -> Booking:
    booking = await session.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking {booking_id} not found",
        )
    if booking.status == "active":
        booking.status = "cancelled"
        await session.commit()
        await session.refresh(booking)
    return booking


@router.get("/masters/{master_id}/bookings", response_model=list[BookingOut])
async def list_bookings_for_master(
    master_id: int,
    date: date_type = Query(..., description="Date YYYY-MM-DD"),
    session: AsyncSession = Depends(get_session),
) -> list[Booking]:
    await get_master_or_404(session, master_id)
    day_start = datetime(date.year, date.month, date.day, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    result = await session.execute(
        select(Booking)
        .where(
            Booking.master_id == master_id,
            Booking.status == "active",
            Booking.start_at >= day_start,
            Booking.start_at < day_end,
        )
        .order_by(Booking.start_at)
    )
    return list(result.scalars().all())

@router.get("/masters/{master_id}/bookings/range", response_model=list[BookingOut])
async def list_bookings_for_master_range(
    master_id: int,
    date_from: date_type = Query(..., description="Start date YYYY-MM-DD (inclusive)"),
    date_to: date_type = Query(..., description="End date YYYY-MM-DD (exclusive)"),
    include_cancelled: bool = Query(False, description="Include cancelled bookings"),
    session: AsyncSession = Depends(get_session),
) -> list[Booking]:
    await get_master_or_404(session, master_id)
    if date_to <= date_from:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_to must be after date_from",
        )
    start = datetime(date_from.year, date_from.month, date_from.day, tzinfo=UTC)
    end = datetime(date_to.year, date_to.month, date_to.day, tzinfo=UTC)
    stmt = select(Booking).where(
        Booking.master_id == master_id,
        Booking.start_at >= start,
        Booking.start_at < end,
    )
    if not include_cancelled:
        stmt = stmt.where(Booking.status == "active")
    stmt = stmt.order_by(Booking.start_at)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.patch("/{booking_id}", response_model=BookingOut)
async def reschedule_booking(
    booking_id: int,
    payload: BookingUpdate,
    session: AsyncSession = Depends(get_session),
) -> Booking:
    """Move an active booking to a new start time."""
    booking = await session.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking {booking_id} not found",
        )
    if booking.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only active bookings can be rescheduled",
        )

    start_at = payload.start_at
    if start_at.tzinfo is None:
        start_at = start_at.replace(tzinfo=UTC)
    else:
        start_at = start_at.astimezone(UTC)

    if start_at < datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot move a booking to the past",
        )
    current = booking.start_at
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    if start_at == current:
        return booking

    wh_result = await session.execute(
        select(WorkingHours).where(WorkingHours.master_id == booking.master_id)
    )
    working_hours = list(wh_result.scalars().all())
    wh = slot_matches_working_hours(working_hours, start_at)
    if wh is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Slot is outside working hours",
        )

    booking.start_at = start_at
    booking.duration_minutes = wh.slot_duration_minutes
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot already booked",
        ) from None

    await session.refresh(booking)
    return booking
