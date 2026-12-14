"""Simple master authorization helper.

This project keeps auth intentionally minimal: mutation endpoints verify
that the master exists before proceeding. Extend with token-based auth later.
"""

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Master


async def get_master_or_404(session: AsyncSession, master_id: int) -> Master:
    master = await session.get(Master, master_id)
    if master is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Master {master_id} not found",
        )
    return master
