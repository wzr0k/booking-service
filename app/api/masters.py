from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_session
from app.models import Master, WorkingHours
from app.schemas import MasterCreate, MasterOut, WorkingHoursIn, WorkingHoursOut
from app.security import get_master_or_404

router = APIRouter(prefix="/masters", tags=["masters"])


@router.post("", response_model=MasterOut, status_code=status.HTTP_201_CREATED)
async def create_master(
    payload: MasterCreate, session: AsyncSession = Depends(get_session)
) -> Master:
    master = Master(name=payload.name, telegram_chat_id=payload.telegram_chat_id)
    session.add(master)
    await session.commit()
    await session.refresh(master, attribute_names=["working_hours"])
    return master


@router.get("/{master_id}", response_model=MasterOut)
async def get_master(
    master_id: int, session: AsyncSession = Depends(get_session)
) -> Master:
    result = await session.execute(
        select(Master)
        .where(Master.id == master_id)
        .options(selectinload(Master.working_hours))
    )
    master = result.scalar_one_or_none()
    if master is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Master {master_id} not found",
        )
    return master


@router.post(
    "/{master_id}/hours",
    response_model=list[WorkingHoursOut],
    status_code=status.HTTP_201_CREATED,
)
async def set_working_hours(
    master_id: int,
    hours: list[WorkingHoursIn],
    session: AsyncSession = Depends(get_session),
) -> list[WorkingHours]:
    await get_master_or_404(session, master_id)

    if not hours:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Working hours list must not be empty",
        )

    for wh in hours:
        if wh.start_time >= wh.end_time:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="start_time must be before end_time",
            )

    created: list[WorkingHours] = []
    for wh in hours:
        entry = WorkingHours(
            master_id=master_id,
            weekday=wh.weekday,
            start_time=wh.start_time,
            end_time=wh.end_time,
            slot_duration_minutes=wh.slot_duration_minutes,
        )
        session.add(entry)
        created.append(entry)

    await session.commit()
    for entry in created:
        await session.refresh(entry)
    return created
