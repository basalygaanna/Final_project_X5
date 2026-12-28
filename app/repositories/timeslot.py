from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.resource import Resource
from app.models.timeslot import TimeSlot


class TimeSlotRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_active_resources(self) -> list[Resource]:
        result = await self.session.scalars(
            select(Resource).where(
                Resource.is_active.is_(True)
            )
        )

        return list(result.all())

    async def create_slots(self, slots: list[TimeSlot]) -> None:
        if not slots:
            return

        batch_size = 500

        for start in range(0, len(slots), batch_size):
            batch = slots[start:start + batch_size]

            stmt = insert(TimeSlot).values([
                {
                    "resource_id": slot.resource_id,
                    "starts_at": slot.starts_at,
                    "booking_id": slot.booking_id,
                }
                for slot in batch
            ]).on_conflict_do_nothing(
                constraint="uq_resource_slot_start"
            )

            await self.session.execute(stmt)

    async def get_slots_for_period(
            self,
            resource_id: int,
            starts_at: datetime,
            ends_at: datetime,
            for_update: bool = False,
    ) -> list[TimeSlot]:
        query = (
            select(TimeSlot)
            .where(
                TimeSlot.resource_id == resource_id,
                TimeSlot.starts_at >= starts_at,
                TimeSlot.starts_at < ends_at,
            )
            .order_by(TimeSlot.starts_at)
        )

        if for_update:
            query = query.with_for_update()

        result = await self.session.scalars(query)
        return list(result.all())

    async def delete_expired_slots(self, now: datetime) -> int:
        result = await self.session.execute(
            delete(TimeSlot).where(
                TimeSlot.starts_at <= now - timedelta(minutes=15)
            )
        )
        return result.rowcount or 0

    async def assign_slots(
            self,
            slots: list[TimeSlot],
            booking_id: int,
    ) -> None:
        for slot in slots:
            slot.booking_id = booking_id

        await self.session.flush()

    async def release_slots(self, booking_id: int) -> None:
        result = await self.session.scalars(
            select(TimeSlot).where(
                TimeSlot.booking_id == booking_id
            )
        )

        slots = result.all()

        for slot in slots:
            slot.booking_id = None

        await self.session.flush()
