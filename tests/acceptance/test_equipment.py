
from uuid import uuid4

import pytest

from tests.conftest import assert_error_shape

pytestmark = pytest.mark.asyncio


async def test_admin_can_create_equipment(admin):
    name = f"Проектор-{uuid4().hex[:8]}"

    response = await admin.post(
        "/equipment",
        json={
            "name": name,
            "description": "Проектор для презентаций",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == name
    assert body["description"] == "Проектор для презентаций"
    assert "id" in body


async def test_non_admin_cannot_create_equipment(alice):
    response = await alice.post(
        "/equipment",
        json={"name": f"Проектор-{uuid4().hex[:8]}"},
    )

    assert response.status_code == 403
    assert_error_shape(response.json(), "FORBIDDEN")


async def test_admin_can_list_equipment(admin):
    name = f"Камера-{uuid4().hex[:8]}"

    created = await admin.post(
        "/equipment",
        json={"name": name},
    )
    assert created.status_code == 201

    response = await admin.get("/equipment")

    assert response.status_code == 200
    assert any(item["name"] == name for item in response.json())


async def test_equipment_is_returned_with_resource(admin, resource):
    equipment = await admin.post(
        "/equipment",
        json={"name": f"Монитор-{uuid4().hex[:8]}"},
    )
    assert equipment.status_code == 201
    equipment_id = equipment.json()["id"]

    assigned = await admin.put(
        f"/resources/{resource['id']}/equipment",
        json={"equipment_ids": [equipment_id]},
    )
    assert assigned.status_code == 204

    response = await admin.get(f"/resources/{resource['id']}")

    assert response.status_code == 200
    equipment_ids = [item["id"] for item in response.json()["equipment"]]
    assert equipment_id in equipment_ids


async def test_resources_can_be_filtered_by_equipment(admin, alice, resource):
    equipment = await admin.post(
        "/equipment",
        json={"name": f"Веб-камера-{uuid4().hex[:8]}"},
    )
    assert equipment.status_code == 201
    equipment_id = equipment.json()["id"]

    assigned = await admin.put(
        f"/resources/{resource['id']}/equipment",
        json={"equipment_ids": [equipment_id]},
    )
    assert assigned.status_code == 204

    response = await alice.get(
        "/resources",
        params={"equipment_ids": [equipment_id]},
    )

    assert response.status_code == 200
    resource_ids = [item["id"] for item in response.json()["data"]]
    assert resource["id"] in resource_ids


async def test_cannot_delete_equipment_assigned_to_resource(admin, resource):
    equipment = await admin.post(
        "/equipment",
        json={"name": f"Микрофон-{uuid4().hex[:8]}"},
    )
    assert equipment.status_code == 201
    equipment_id = equipment.json()["id"]

    assigned = await admin.put(
        f"/resources/{resource['id']}/equipment",
        json={"equipment_ids": [equipment_id]},
    )
    assert assigned.status_code == 204

    response = await admin.delete(f"/equipment/{equipment_id}")

    assert response.status_code == 409
    assert_error_shape(response.json(), "EQUIPMENT_IN_USE")


async def test_can_delete_unassigned_equipment(admin):
    equipment = await admin.post(
        "/equipment",
        json={"name": f"Клавиатура-{uuid4().hex[:8]}"},
    )
    assert equipment.status_code == 201
    equipment_id = equipment.json()["id"]

    response = await admin.delete(f"/equipment/{equipment_id}")

    assert response.status_code == 204


async def test_cannot_assign_equipment_to_missing_resource(admin):
    equipment_response = await admin.post(
        "/equipment",
        json={
            "name": "Projector-test",
            "description": "Test projector",
        },
    )
    assert equipment_response.status_code == 201
    equipment_id = equipment_response.json()["id"]

    response = await admin.put(
        "/resources/999999/equipment",
        json={"equipment_ids": [equipment_id]},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"