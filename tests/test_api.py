from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from app.notify import send_message

pytestmark = pytest.mark.asyncio


async def _create_master(client: AsyncClient) -> int:
    r = await client.post("/api/v1/masters", json={"name": "Bob"})
    assert r.status_code == 201
    master_id = r.json()["id"]
    hours = [
        {
            "weekday": wd,
            "start_time": "09:00:00",
            "end_time": "12:00:00",
            "slot_duration_minutes": 60,
        }
        for wd in range(7)
    ]
    r = await client.post(f"/api/v1/masters/{master_id}/hours", json=hours)
    assert r.status_code == 201
    return master_id


async def test_health(client: AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_get_master_with_hours(client: AsyncClient) -> None:
    master_id = await _create_master(client)
    r = await client.get(f"/api/v1/masters/{master_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Bob"
    assert len(body["working_hours"]) == 7


async def test_get_master_not_found(client: AsyncClient) -> None:
    r = await client.get("/api/v1/masters/9999")
    assert r.status_code == 404


async def test_slots_endpoint(client: AsyncClient) -> None:
    master_id = await _create_master(client)
    future = (datetime.now(UTC) + timedelta(days=7)).date()
    r = await client.get(
        f"/api/v1/masters/{master_id}/slots", params={"date": future.isoformat()}
    )
    assert r.status_code == 200
    slots = r.json()
    assert len(slots) == 3  # 09:00, 10:00, 11:00 with 60-min slots and 12:00 close


async def test_list_bookings_for_master(client: AsyncClient) -> None:
    master_id = await _create_master(client)
    day = (datetime.now(UTC) + timedelta(days=7)).date()
    slot = datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)
    await client.post(
        "/api/v1/bookings",
        json={
            "master_id": master_id,
            "client_name": "C",
            "client_contact": "@c",
            "start_at": slot.isoformat(),
        },
    )
    r = await client.get(
        f"/api/v1/bookings/masters/{master_id}/bookings",
        params={"date": day.isoformat()},
    )
    assert r.status_code == 200
    assert len(r.json()) == 1


async def test_send_message_noop_without_token() -> None:
    assert await send_message("123", "hello") is False
