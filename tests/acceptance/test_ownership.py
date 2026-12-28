from __future__ import annotations

import pytest

from tests.conftest import assert_error_shape, idem, slot

pytestmark = pytest.mark.asyncio


async def test_cannot_confirm_someone_elses_booking(alice, bob, booking_payload):
    created = await alice.post(
        "/bookings",
        json=booking_payload,
        headers=idem(),
    )
    assert created.status_code == 201
    booking_id = created.json()["id"]

    response = await bob.post(f"/bookings/{booking_id}/confirm")

    assert response.status_code == 403
    assert_error_shape(response.json(), "FORBIDDEN")

    owner_response = await alice.get(f"/bookings/{booking_id}")
    assert owner_response.status_code == 200
    assert owner_response.json()["status"] == "pending"


async def test_cannot_get_someone_elses_booking(alice, bob, booking_payload):
    created = await alice.post(
        "/bookings",
        json=booking_payload,
        headers=idem(),
    )
    assert created.status_code == 201
    booking_id = created.json()["id"]

    response = await bob.get(f"/bookings/{booking_id}")

    assert response.status_code in (403, 404)
    expected_code = "FORBIDDEN" if response.status_code == 403 else "NOT_FOUND"
    assert_error_shape(response.json(), expected_code)


async def test_booking_list_contains_only_current_users_bookings(
    alice, bob, resource
):
    alice_booking = await alice.post(
        "/bookings",
        json=slot(resource["id"], hour=10),
        headers=idem(),
    )
    assert alice_booking.status_code == 201

    bob_booking = await bob.post(
        "/bookings",
        json=slot(resource["id"], hour=11),
        headers=idem(),
    )
    assert bob_booking.status_code == 201

    response = await bob.get(
        "/bookings",
        params={"resource_id": resource["id"]},
    )

    assert response.status_code == 200
    body = response.json()

    booking_ids = {booking["id"] for booking in body["data"]}

    assert bob_booking.json()["id"] in booking_ids
    assert alice_booking.json()["id"] not in booking_ids
    assert body["pagination"]["total"] == 1
