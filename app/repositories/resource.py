from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.equipment import Equipment, ResourceEquipment
from app.models.resource import Resource


class ResourceRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, resource: Resource) -> Resource:
        self.session.add(resource)
        await self.session.flush()
        return resource

    async def get_by_id(self, resource_id: int) -> Resource | None:
        return await self.session.get(Resource, resource_id)

    async def get_all(
            self,
            limit: int,
            offset: int,
            is_active: bool | None = None,
            equipment_ids: list[int] | None = None,
    ) -> tuple[list[Resource], int]:
        query = select(Resource)

        if is_active is not None:
            query = query.where(Resource.is_active == is_active)

        if equipment_ids:
            for equipment_id in equipment_ids:
                query = query.where(
                    select(ResourceEquipment.resource_id)
                    .where(
                        ResourceEquipment.resource_id == Resource.id,
                        ResourceEquipment.equipment_id == equipment_id,
                    )
                    .exists()
                )

        count_query = select(func.count()).select_from(query.subquery())
        total = await self.session.scalar(count_query)

        result = await self.session.scalars(
            query
            .order_by(Resource.id)
            .limit(limit)
            .offset(offset)
        )

        return list(result.all()), total or 0

    async def get_equipment_for_resources(
            self,
            resource_ids: list[int],
    ) -> dict[int, list[Equipment]]:
        if not resource_ids:
            return {}

        result = await self.session.execute(
            select(ResourceEquipment.resource_id, Equipment)
            .join(
                Equipment,
                Equipment.id == ResourceEquipment.equipment_id,
            )
            .where(ResourceEquipment.resource_id.in_(resource_ids))
            .order_by(Equipment.name)
        )

        equipment_by_resource = {}

        for resource_id, equipment in result.all():
            equipment_by_resource.setdefault(resource_id, []).append(equipment)

        return equipment_by_resource
