from datetime import date as date_type

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Booking, WorkingHours
from app.schemas import SlotOut
from app.security import get_master_or_404
from app.slots import generate_slots

router = APIRouter(prefix="/masters", tags=["slots"])


@router.get("/{master_id}/slots", response_model=list[SlotOut])
async def list_slots(
    master_id: int,
    date: date_type = Query(..., description="Date YYYY-MM-DD"),
    session: AsyncSession = Depends(get_session),
) -> list[SlotOut]:
    await get_master_or_404(session, master_id)

    wh_result = await session.execute(
        select(WorkingHours).where(WorkingHours.master_id == master_id)
    )
    working_hours = list(wh_result.scalars().all())

    b_result = await session.execute(
        select(Booking).where(
            Booking.master_id == master_id, Booking.status == "active"
        )
    )
    bookings = list(b_result.scalars().all())

    slots = generate_slots(working_hours, bookings, date)
    return [SlotOut(start_at=s) for s in slots]
