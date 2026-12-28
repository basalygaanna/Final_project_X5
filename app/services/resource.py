from datetime import UTC, date, datetime, timedelta
from datetime import time as datetime_time

from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import ResourceNotFoundError
from app.models.resource import Resource
from app.models.timeslot import TimeSlot
from app.repositories.resource import ResourceRepository
from app.repositories.timeslot import TimeSlotRepository
from app.services.timeslot import TimeSlotGenerator


class ResourceService:
    def __init__(self, session: AsyncSession):
        self.resource_repository = ResourceRepository(session)
        self.session = session
        self.time_slot_repository = TimeSlotRepository(session)

    async def create_resource(
            self,
            name: str,
            capacity: int,
            is_active: bool = True,
    ) -> Resource:

        try:
            resource = Resource(
                name=name,
                capacity=capacity,
                is_active=is_active,
            )

            resource = await self.resource_repository.create(resource)

            generator = TimeSlotGenerator(self.session)
            await generator.generate_slots(resource_id=resource.id)

            await self.session.commit()
            await self.session.refresh(resource)

            return resource

        except Exception:
            await self.session.rollback()
            raise

    async def get_resource(self, resource_id: int) -> dict:
        resource = await self.resource_repository.get_by_id(resource_id)

        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        equipment_by_resource = (
            await self.resource_repository.get_equipment_for_resources(
                [resource.id]
            )
        )

        return {
            "id": resource.id,
            "name": resource.name,
            "capacity": resource.capacity,
            "is_active": resource.is_active,
            "created_at": resource.created_at,
            "equipment": equipment_by_resource.get(resource.id, []),
        }

    async def get_available_slots(
            self,
            resource_id: int,
            day: date,
    ) -> list[TimeSlot]:
        starts_at = datetime.combine(
            day,
            datetime_time.min,
            tzinfo=UTC,
        )
        ends_at = starts_at + timedelta(days=1)

        slots = await self.time_slot_repository.get_slots_for_period(
            resource_id=resource_id,
            starts_at=starts_at,
            ends_at=ends_at,
        )

        return [
            slot for slot in slots
            if slot.booking_id is None
        ]

    async def get_resources(
            self,
            limit: int = 20,
            offset: int = 0,
            is_active: bool | None = None,
            equipment_ids: list[int] | None = None,
    ) -> dict:
        resources, total = await self.resource_repository.get_all(
            limit=limit,
            offset=offset,
            is_active=is_active,
            equipment_ids=equipment_ids,
        )

        equipment_by_resource = (
            await self.resource_repository.get_equipment_for_resources(
                [resource.id for resource in resources]
            )
        )

        data = [
            {
                "id": resource.id,
                "name": resource.name,
                "capacity": resource.capacity,
                "is_active": resource.is_active,
                "created_at": resource.created_at,
                "equipment": equipment_by_resource.get(resource.id, []),
            }
            for resource in resources
        ]

        return {
            "data": data,
            "pagination": {
                "total": total,
                "limit": limit,
                "offset": offset,
                "has_more": offset + len(resources) < total,
            },
        }
