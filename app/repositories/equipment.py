from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.equipment import Equipment, ResourceEquipment
from app.models.resource import Resource


class EquipmentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, equipment: Equipment) -> Equipment:
        self.session.add(equipment)
        await self.session.flush()
        await self.session.refresh(equipment)
        return equipment

    async def get_by_id(self, equipment_id: int) -> Equipment | None:
        result = await self.session.execute(
            select(Equipment).where(Equipment.id == equipment_id)
        )
        return result.scalar_one_or_none()

    async def get_all(self) -> list[Equipment]:
        result = await self.session.execute(
            select(Equipment).order_by(Equipment.name)
        )
        return list(result.scalars().all())

    async def assign_to_resource(
            self,
            resource_id: int,
            equipment_id: int,
    ) -> None:
        assignment = ResourceEquipment(
            resource_id=resource_id,
            equipment_id=equipment_id,
        )
        self.session.add(assignment)
        await self.session.flush()

    async def remove_from_resource(
            self,
            resource_id: int,
            equipment_id: int,
    ) -> None:
        await self.session.execute(
            delete(ResourceEquipment).where(
                ResourceEquipment.resource_id == resource_id,
                ResourceEquipment.equipment_id == equipment_id,
            )
        )

    async def is_assigned(self, equipment_id: int) -> bool:
        result = await self.session.execute(
            select(ResourceEquipment.resource_id)
            .where(ResourceEquipment.equipment_id == equipment_id)
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def resource_exists(self, resource_id: int) -> bool:
        result = await self.session.execute(
            select(Resource.id).where(Resource.id == resource_id)
        )
        return result.scalar_one_or_none() is not None

    async def is_assigned_to_resource(
            self,
            resource_id: int,
            equipment_id: int,
    ) -> bool:
        result = await self.session.execute(
            select(ResourceEquipment.resource_id).where(
                ResourceEquipment.resource_id == resource_id,
                ResourceEquipment.equipment_id == equipment_id,
            )
        )
        return result.scalar_one_or_none() is not None

    async def replace_resource_equipment(
            self,
            resource_id: int,
            equipment_ids: list[int],
    ) -> None:
        await self.session.execute(
            delete(ResourceEquipment).where(
                ResourceEquipment.resource_id == resource_id
            )
        )

        for equipment_id in equipment_ids:
            self.session.add(
                ResourceEquipment(
                    resource_id=resource_id,
                    equipment_id=equipment_id,
                )
            )

        await self.session.flush()
