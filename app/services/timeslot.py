from datetime import UTC, datetime, time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.timeslot import TimeSlot
from app.repositories.timeslot import TimeSlotRepository


class TimeSlotGenerator:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = TimeSlotRepository(session)

    async def generate_slots(
            self,
            resource_id: int | None = None,
    ) -> None:
        now = datetime.now(UTC)
        today = now.date()

        if resource_id is not None:
            resource_ids = [resource_id]
        else:
            resources = await self.repository.get_active_resources()
            resource_ids = [resource.id for resource in resources]

        slots = []

        for current_resource_id in resource_ids:
            for day_offset in range(30):
                current_day = today + timedelta(days=day_offset)

                for slot_number in range(96):
                    slot_start = datetime.combine(
                        current_day,
                        time.min,
                        tzinfo=UTC,
                    ) + timedelta(minutes=15 * slot_number)

                    slots.append(
                        TimeSlot(
                            resource_id=current_resource_id,
                            starts_at=slot_start,
                        )
                    )

        await self.repository.create_slots(slots)


class SlotCleanupService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = TimeSlotRepository(session)

    async def cleanup_expired_slots(self) -> int:
        now = datetime.now(UTC)

        deleted_count = await self.repository.delete_expired_slots(now)

        await self.session.commit()

        return deleted_count
