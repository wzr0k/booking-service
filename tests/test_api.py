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


async def test_list_masters(client: AsyncClient) -> None:
    r = await client.get("/api/v1/masters")
    assert r.status_code == 200

    created = await client.post("/api/v1/masters", json={"name": "API Master"})
    assert created.status_code == 201

    r = await client.get("/api/v1/masters")
    names = [m["name"] for m in r.json()]
    assert "API Master" in names


async def test_working_hours_endpoints(client: AsyncClient) -> None:
    master = await client.post("/api/v1/masters", json={"name": "Hours Master"})
    mid = master.json()["id"]

    created = await client.post(
        f"/api/v1/masters/{mid}/hours",
        json=[
            {
                "weekday": 0,
                "start_time": "09:00:00",
                "end_time": "18:00:00",
                "slot_duration_minutes": 60,
            }
        ],
    )
    assert created.status_code == 201
    hid = created.json()[0]["id"]

    listed = await client.get(f"/api/v1/masters/{mid}/hours")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    deleted = await client.delete(f"/api/v1/masters/{mid}/hours/{hid}")
    assert deleted.status_code == 204

    r = await client.get(f"/api/v1/masters/{mid}/hours")
    assert r.json() == []
    again = await client.delete(f"/api/v1/masters/{mid}/hours/{hid}")
    assert again.status_code == 404


async def test_bookings_range_and_reschedule(client: AsyncClient) -> None:
    mid = await _create_master(client)

    day = (datetime.now(UTC) + timedelta(days=2)).date()
    first = f"{day.isoformat()}T09:00:00Z"
    second = f"{day.isoformat()}T10:00:00Z"

    created = await client.post(
        "/api/v1/bookings",
        json={
            "master_id": mid,
            "client_name": "Range Client",
            "client_contact": "@range",
            "start_at": first,
        },
    )
    assert created.status_code == 201
    bid = created.json()["id"]

    nxt = (day + timedelta(days=1)).isoformat()
    res = await client.get(
        f"/api/v1/bookings/masters/{mid}/bookings/range",
        params={"date_from": day.isoformat(), "date_to": nxt},
    )
    assert res.status_code == 200
    assert [b["id"] for b in res.json()] == [bid]

    moved = await client.patch(f"/api/v1/bookings/{bid}", json={"start_at": second})
    assert moved.status_code == 200
    assert moved.json()["start_at"].startswith(second[:19])

    other = await client.post(
        "/api/v1/bookings",
        json={
            "master_id": mid,
            "client_name": "Other",
            "client_contact": "@other",
            "start_at": first,
        },
    )
    assert other.status_code == 201

    conflict = await client.patch(
        f"/api/v1/bookings/{other.json()['id']}", json={"start_at": second}
    )
    assert conflict.status_code == 409
