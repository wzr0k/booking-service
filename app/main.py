import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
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

STATIC_DIR = Path(__file__).parent / "static"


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

@app.middleware("http")
async def add_no_cache_headers(request, call_next):
    """The UI is plain static files; never let the browser cache them."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

api_prefix = "/api/v1"
app.include_router(masters.router, prefix=api_prefix)
app.include_router(slots.router, prefix=api_prefix)
app.include_router(bookings.router, prefix=api_prefix)


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    """Serve the client booking UI."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/master", include_in_schema=False)
async def master_panel() -> FileResponse:
    """Serve the master panel UI."""
    return FileResponse(STATIC_DIR / "master.html")


@app.get("/health", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok")
