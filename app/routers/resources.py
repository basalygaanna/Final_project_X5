from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.dependencies import (
    AdminUser,
    CurrentUser,
    EquipmentServiceDep,
    ResourceServiceDep,
)
from app.schemas.resource import (
    AvailabilityResponse,
    ResourceCreate,
    ResourceEquipmentUpdate,
    ResourceListResponse,
    ResourceResponse,
)

router = APIRouter(
    prefix="/api/v1/resources",
    tags=["resources"],
)


@router.get(
    "",
    response_model=ResourceListResponse,
)
async def get_resources(
        current_user: CurrentUser,
        resource_service: ResourceServiceDep,
        limit: Annotated[int, Query(ge=1)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
        is_active: bool | None = None,
        equipment_ids: list[int] | None = Query(default=None),
):
    limit = min(limit, 100)

    return await resource_service.get_resources(
        limit=limit,
        offset=offset,
        is_active=is_active,
        equipment_ids=equipment_ids,
    )


@router.post(
    "",
    response_model=ResourceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_resource(
        resource_data: ResourceCreate,
        current_user: AdminUser,
        resource_service: ResourceServiceDep,
):
    resource = await resource_service.create_resource(
        name=resource_data.name,
        capacity=resource_data.capacity,
        is_active=resource_data.is_active,
    )

    return resource


@router.get(
    "/{resource_id}",
    response_model=ResourceResponse,
)
async def get_resource(
        resource_id: int,
        current_user: CurrentUser,
        resource_service: ResourceServiceDep,
):
    resource = await resource_service.get_resource(resource_id)

    return resource


@router.get(
    "/{resource_id}/availability",
    response_model=AvailabilityResponse,
)
async def get_resource_availability(
        resource_id: int,
        current_user: CurrentUser,
        date: date,
        service: ResourceServiceDep,
):
    await service.get_resource(resource_id)

    slots = await service.get_available_slots(
        resource_id=resource_id,
        day=date,
    )

    return {
        "resource_id": resource_id,
        "date": date,
        "slots": [
            {
                "starts_at": slot.starts_at,
                "ends_at": slot.starts_at + timedelta(minutes=15),
            }
            for slot in slots
        ],
    }


@router.put(
    "/{resource_id}/equipment",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def update_resource_equipment(
    resource_id: int,
    data: ResourceEquipmentUpdate,
    current_user: AdminUser,
    equipment_service: EquipmentServiceDep,
):
    await equipment_service.update_resource_equipment(
        resource_id=resource_id,
        equipment_ids=data.equipment_ids,
    )