from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import InvalidBookingQueryError
from app.models.booking import Booking
from app.models.idempotency import IdempotencyRecord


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
