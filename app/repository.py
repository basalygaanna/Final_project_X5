from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta
from app.models import User, Resource, Booking, IdempotencyRecord, TimeSlot
from sqlalchemy.dialects.postgresql import insert
from app.exceptions import InvalidBookingQueryError


class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, user: User) -> None:
        self.session.add(user)
        await self.session.flush()

    async def get_by_username(self, username: str) -> User | None:
        result = await self.session.scalars(
            select(User).where(User.username == username)
        )
        return result.one_or_none()

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)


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
    ) -> tuple[list[Resource], int]:
        query = select(Resource)

        if is_active is not None:
            query = query.where(Resource.is_active == is_active)

        count_query = select(func.count()).select_from(query.subquery())
        total = await self.session.scalar(count_query)

        result = await self.session.scalars(
            query
            .order_by(Resource.id)
            .limit(limit)
            .offset(offset)
        )

        return list(result.all()), total or 0


class BookingRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, booking: Booking) -> Booking:
        self.session.add(booking)
        await self.session.flush()
        return booking

    async def get_by_id(self, booking_id: int) -> Booking | None:
        return await self.session.get(Booking, booking_id)

    async def get_by_id_for_update(
            self,
            booking_id: int,
    ) -> Booking | None:
        result = await self.session.execute(
            select(Booking)
            .where(Booking.id == booking_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def get_expired_pending_bookings(
            self,
            now: datetime,
    ) -> list[Booking]:
        result = await self.session.scalars(
            select(Booking)
            .where(
                Booking.status == "pending",
                Booking.created_at <= now - timedelta(minutes=15),
            )
            .with_for_update(skip_locked=True)
        )

        return list(result.all())

    async def get_all(
            self,
            limit: int,
            offset: int,
            user_id: int | None = None,
            resource_id: int | None = None,
            status: str | None = None,
            sort: str = "starts_at",
            from_date: datetime | None = None,
            to_date: datetime | None = None,
    ):
        query = select(Booking)

        if user_id is not None:
            query = query.where(Booking.user_id == user_id)

        if resource_id is not None:
            query = query.where(Booking.resource_id == resource_id)

        if status is not None:
            query = query.where(Booking.status == status)

        if from_date is not None:
            query = query.where(Booking.starts_at >= from_date)

        if to_date is not None:
            query = query.where(Booking.starts_at < to_date)

        count_query = select(func.count()).select_from(query.subquery())
        total = await self.session.scalar(count_query)

        sort_fields = {
            "starts_at": Booking.starts_at,
            "created_at": Booking.created_at,
        }

        descending = sort.startswith("-")
        sort_field = sort.lstrip("-")

        if sort_field not in sort_fields:
            raise InvalidBookingQueryError(
                "Неизвестное поле сортировки"
            )

        order_column = sort_fields[sort_field]

        if descending:
            order_column = order_column.desc()
        else:
            order_column = order_column.asc()

        result = await self.session.scalars(
            query
            .order_by(order_column)
            .limit(limit)
            .offset(offset)
        )

        return list(result.all()), total or 0

    async def get_idempotency_record(
            self,
            user_id: int,
            key: str,
    ) -> IdempotencyRecord | None:
        result = await self.session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == user_id,
                IdempotencyRecord.key == key,
            )
        )
        return result

    async def create_idempotency_record(
            self,
            record: IdempotencyRecord,
    ) -> IdempotencyRecord:
        self.session.add(record)
        await self.session.flush()
        return record

    async def lock_idempotency_key(
            self,
            user_id: int,
            key: str,
    ) -> None:
        await self.session.execute(
            select(
                func.pg_advisory_xact_lock(
                    user_id,
                    func.hashtext(key),
                )
            )
        )

    async def lock_user_booking_limit(self, user_id: int) -> None:
        await self.session.execute(
            select(
                func.pg_advisory_xact_lock(
                    func.hashtextextended(
                        f"booking_limit:{user_id}",
                        0,
                    )
                )
            )
        )

    async def count_active_by_user(self, user_id: int) -> int:
        query = select(func.count()).where(
            Booking.user_id == user_id,
            Booking.status.in_(["pending", "confirmed"]),
        )

        return await self.session.scalar(query) or 0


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
    ) -> list[TimeSlot]:
        result = await self.session.scalars(
            select(TimeSlot)
            .where(
                TimeSlot.resource_id == resource_id,
                TimeSlot.starts_at >= starts_at,
                TimeSlot.starts_at < ends_at,
            )
            .order_by(TimeSlot.starts_at)
            .with_for_update()
        )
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
