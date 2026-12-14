from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field


class WorkingHoursIn(BaseModel):
    weekday: int = Field(ge=0, le=6, description="0=Mon ... 6=Sun")
    start_time: time
    end_time: time
    slot_duration_minutes: int = Field(gt=0, le=600)


class WorkingHoursOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    weekday: int
    start_time: time
    end_time: time
    slot_duration_minutes: int


class MasterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    telegram_chat_id: str | None = None


class MasterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    telegram_chat_id: str | None
    created_at: datetime
    working_hours: list[WorkingHoursOut] = []


class SlotOut(BaseModel):
    start_at: datetime


class BookingCreate(BaseModel):
    master_id: int
    client_name: str = Field(min_length=1, max_length=255)
    client_contact: str = Field(min_length=1, max_length=255)
    start_at: datetime


class BookingUpdate(BaseModel):
    """Move a booking to a new start time."""

    start_at: datetime


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    master_id: int
    client_name: str
    client_contact: str
    start_at: datetime
    duration_minutes: int
    status: str
    created_at: datetime


class HealthOut(BaseModel):
    status: str = "ok"
