
from fastapi import APIRouter, status

from app.dependencies import AdminUser, EquipmentServiceDep
from app.schemas.equipment import EquipmentCreate, EquipmentResponse

router = APIRouter(
    prefix="/api/v1/equipment",
    tags=["equipment"],
)


@router.post(
    "",
    response_model=EquipmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_equipment(
    data: EquipmentCreate,
    current_user: AdminUser,
    equipment_service: EquipmentServiceDep,
):
    return await equipment_service.create_equipment(
        name=data.name,
        description=data.description,
    )


@router.get(
    "",
    response_model=list[EquipmentResponse],
)
async def get_equipment(
    current_user: AdminUser,
    equipment_service: EquipmentServiceDep,
):
    return await equipment_service.get_all_equipment()


@router.delete(
    "/{equipment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_equipment(
    equipment_id: int,
    current_user: AdminUser,
    equipment_service: EquipmentServiceDep,
):
    await equipment_service.remove_equipment(equipment_id)
