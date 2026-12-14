import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy import select

from app.api import bookings, masters, slots
from app.db import AsyncSessionLocal
from app.models import Booking, Master
from app.notify import notify_booking_reminder
from app.schemas import HealthOut

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("booking.main")

REMINDER_INTERVAL = 60  # seconds
REMINDER_LOW_MIN = 55
REMINDER_HIGH_MIN = 65


async def _reminder_loop() -> None:
    """Simple asyncio scheduler: scan for bookings due in ~1 hour."""
    while True:
        try:
            now = datetime.now(UTC)
            low = now + timedelta(minutes=REMINDER_LOW_MIN)
            high = now + timedelta(minutes=REMINDER_HIGH_MIN)
            async with AsyncSessionLocal() as session:
                result = await session.execute(
                    select(Booking, Master)
                    .join(Master, Master.id == Booking.master_id)
                    .where(
                        Booking.status == "active",
                        Booking.start_at >= low,
                        Booking.start_at <= high,
                    )
                )
                for booking, master in result.all():
                    await notify_booking_reminder(
                        master.telegram_chat_id,
                        booking.client_contact,
                        booking.client_name,
                        booking.start_at.isoformat(),
                    )
        except Exception:  # noqa: BLE001
            logger.exception("Reminder loop iteration failed")
        await asyncio.sleep(REMINDER_INTERVAL)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(_reminder_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Booking Service", version="1.0.0", lifespan=lifespan)

api_prefix = "/api/v1"
app.include_router(masters.router, prefix=api_prefix)
app.include_router(slots.router, prefix=api_prefix)
app.include_router(bookings.router, prefix=api_prefix)


@app.get("/health", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok")
