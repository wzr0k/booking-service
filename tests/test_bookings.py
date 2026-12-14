from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def _create_master_with_hours(client: AsyncClient) -> int:
    r = await client.post("/api/v1/masters", json={"name": "Master"})
    assert r.status_code == 201
    master_id = r.json()["id"]
    hours = [
        {
            "weekday": wd,
            "start_time": "09:00:00",
            "end_time": "18:00:00",
            "slot_duration_minutes": 30,
        }
        for wd in range(7)
    ]
    r = await client.post(f"/api/v1/masters/{master_id}/hours", json=hours)
    assert r.status_code == 201
    return master_id


def _future_slot() -> datetime:
    base = datetime.now(UTC) + timedelta(days=7)
    return base.replace(hour=10, minute=0, second=0, microsecond=0)


async def test_booking_success(client: AsyncClient) -> None:
    master_id = await _create_master_with_hours(client)
    slot = _future_slot()
    r = await client.post(
        "/api/v1/bookings",
        json={
            "master_id": master_id,
            "client_name": "Ivan",
            "client_contact": "@ivan",
            "start_at": slot.isoformat(),
        },
    )
    assert r.status_code == 201
    assert r.json()["status"] == "active"


async def test_booking_conflict(client: AsyncClient) -> None:
    master_id = await _create_master_with_hours(client)
    payload = {
        "master_id": master_id,
        "client_name": "Ivan",
        "client_contact": "@ivan",
        "start_at": _future_slot().isoformat(),
    }
    r1 = await client.post("/api/v1/bookings", json=payload)
    assert r1.status_code == 201
    r2 = await client.post("/api/v1/bookings", json=payload)
    assert r2.status_code == 409


async def test_booking_outside_working_hours(client: AsyncClient) -> None:
    master_id = await _create_master_with_hours(client)
    slot = _future_slot().replace(hour=22, minute=0)
    r = await client.post(
        "/api/v1/bookings",
        json={
            "master_id": master_id,
            "client_name": "Ivan",
            "client_contact": "@ivan",
            "start_at": slot.isoformat(),
        },
    )
    assert r.status_code == 400


async def test_cancel_booking_frees_slot(client: AsyncClient) -> None:
    master_id = await _create_master_with_hours(client)
    payload = {
        "master_id": master_id,
        "client_name": "Ivan",
        "client_contact": "@ivan",
        "start_at": _future_slot().isoformat(),
    }
    r = await client.post("/api/v1/bookings", json=payload)
    booking_id = r.json()["id"]

    r = await client.delete(f"/api/v1/bookings/{booking_id}")
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"

    # Slot is free again -> re-booking succeeds.
    r = await client.post("/api/v1/bookings", json=payload)
    assert r.status_code == 201
