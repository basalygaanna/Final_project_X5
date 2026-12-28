from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import (
    EquipmentConflictError,
    EquipmentNotFoundError,
    ResourceNotFoundError,
)
from app.models.equipment import Equipment
from app.repositories.equipment import EquipmentRepository


class EquipmentService:
    def __init__(
            self,
            session: AsyncSession,
            equipment_repository: EquipmentRepository,
    ):
        self.session = session
        self.equipment_repository = equipment_repository

    async def create_equipment(
            self,
            name: str,
            description: str | None = None,
    ) -> Equipment:
        equipment = Equipment(
            name=name,
            description=description,
        )

        try:
            equipment = await self.equipment_repository.create(equipment)
            await self.session.commit()
            await self.session.refresh(equipment)
            return equipment
        except Exception:
            await self.session.rollback()
            raise

    async def get_equipment(self, equipment_id: int) -> Equipment:
        equipment = await self.equipment_repository.get_by_id(equipment_id)

        if equipment is None:
            raise EquipmentNotFoundError("Оборудование не найдено")

        return equipment

    async def get_all_equipment(self) -> list[Equipment]:
        return await self.equipment_repository.get_all()

    async def assign_equipment(
            self,
            resource_id: int,
            equipment_id: int,
    ) -> None:
        try:
            if not await self.equipment_repository.resource_exists(
                    resource_id):
                raise ResourceNotFoundError("Переговорка не найдена")

            await self.get_equipment(equipment_id)

            if await self.equipment_repository.is_assigned_to_resource(
                    resource_id,
                    equipment_id,
            ):
                raise EquipmentConflictError(
                    "Оборудование привязано к переговорке")

            await self.equipment_repository.assign_to_resource(
                resource_id=resource_id,
                equipment_id=equipment_id,
            )

            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def remove_equipment(
            self,
            equipment_id: int,
    ) -> None:
        try:
            equipment = await self.get_equipment(equipment_id)

            if await self.equipment_repository.is_assigned(equipment_id):
                raise EquipmentConflictError(
                    "Оборудование привязано к переговорке")

            await self.session.delete(equipment)
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def update_resource_equipment(
            self,
            resource_id: int,
            equipment_ids: list[int],
    ) -> None:
        try:
            if not await self.equipment_repository.resource_exists(
                    resource_id):
                raise ResourceNotFoundError("Переговорка не найдена")

            equipment_ids = list(dict.fromkeys(equipment_ids))

            for equipment_id in equipment_ids:
                await self.get_equipment(equipment_id)

            await self.equipment_repository.replace_resource_equipment(
                resource_id=resource_id,
                equipment_ids=equipment_ids,
            )

            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
