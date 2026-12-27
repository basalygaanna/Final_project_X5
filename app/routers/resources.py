from typing import Annotated

from fastapi import APIRouter, Query, status

from app.dependencies import (
    CurrentUser,
    AdminUser,
    ResourceServiceDep,
)
from app.schemas import (
    ResourceCreate,
    ResourceResponse,
    ResourceListResponse,
)

from datetime import date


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
):
    limit = min(limit, 100)

    return await resource_service.get_resources(
        limit=limit,
        offset=offset,
        is_active=is_active,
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


@router.get("/{resource_id}/availability")
async def get_resource_availability(
        resource_id: int,
        date: date,
        service: ResourceServiceDep,
):
    resource = await service.get_resource(resource_id)

    slots = await service.get_available_slots(
        resource_id=resource_id,
        day=date,
    )

    return {
        "slots": [
            {
                "starts_at": slot.starts_at,
            }
            for slot in slots
        ]
    }