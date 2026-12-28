import hashlib
import json
import math
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import (
    BookingConflictError,
    BookingLimitExceededError,
    BookingNotFoundError,
    BookingPermissionError,
    IdempotencyKeyConflictError,
    InactiveResourceError,
    InvalidBookingTimeError,
    NonWorkingDayError,
    ResourceNotFoundError,
)
from app.models.booking import Booking
from app.models.idempotency import IdempotencyRecord
from app.models.timeslot import TimeSlot
from app.repositories.booking import BookingRepository
from app.repositories.resource import ResourceRepository
from app.repositories.timeslot import TimeSlotRepository
from app.services.calendar import CalendarService


class PendingBookingCleanupService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.booking_repository = BookingRepository(session)
        self.time_slot_repository = TimeSlotRepository(session)

    async def cleanup_expired_bookings(self) -> int:
        now = datetime.now(UTC)

        try:
            bookings = await self.booking_repository.get_expired_pending_bookings(
                now=now,
            )

            for booking in bookings:
                booking.status = "cancelled"

                await self.time_slot_repository.release_slots(
                    booking_id=booking.id,
                )

            await self.session.commit()

            return len(bookings)

        except Exception:
            await self.session.rollback()
            raise


class BookingService:
    def __init__(
            self,
            session: AsyncSession,
            calendar_service: CalendarService,
    ):
        self.session = session
        self.booking_repository = BookingRepository(session)
        self.resource_repository = ResourceRepository(session)
        self.calendar_service = calendar_service
        self.time_slot_repository = TimeSlotRepository(session)

    async def get_bookings(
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
        bookings, total = await self.booking_repository.get_all(
            limit=limit,
            offset=offset,
            user_id=user_id,
            resource_id=resource_id,
            status=status,
            sort=sort,
            from_date=from_date,
            to_date=to_date,
        )

        return {
            "data": bookings,
            "pagination": {
                "total": total,
                "limit": limit,
                "offset": offset,
                "has_more": offset + len(bookings) < total,
            },
        }

    async def get_booking(self, booking_id: int, user_id: int):
        booking = await self.booking_repository.get_by_id(booking_id)

        if booking is None:
            raise BookingNotFoundError("Бронирование не найдено")

        if booking.user_id != user_id:
            raise BookingPermissionError(
                "Нет доступа к этому бронированию"
            )

        return booking

    @staticmethod
    def calculate_required_slots(
            starts_at: datetime,
            ends_at: datetime,
    ) -> int:
        duration = ends_at - starts_at

        return math.ceil(
            duration.total_seconds() / (15 * 60)
        )

    async def get_available_slots(
            self,
            resource_id: int,
            starts_at: datetime,
            ends_at: datetime,
    ) -> list[TimeSlot]:
        starts_at = self.normalize_to_utc(starts_at, "starts_at")
        ends_at = self.normalize_to_utc(ends_at, "ends_at")

        required_slots = self.calculate_required_slots(
            starts_at,
            ends_at,
        )

        slots_end = starts_at + timedelta(
            minutes=15 * required_slots
        )

        slots = await self.time_slot_repository.get_slots_for_period(
            resource_id=resource_id,
            starts_at=starts_at,
            ends_at=slots_end,
            for_update=True,
        )

        if len(slots) != required_slots:
            raise BookingConflictError(
                "Не удалось найти все необходимые временные слоты"
            )

        if any(slot.booking_id is not None for slot in slots):
            raise BookingConflictError(
                "Выбранное время уже занято"
            )

        return slots

    @staticmethod
    def calculate_request_hash(request_data: dict) -> str:
        request_json = json.dumps(
            request_data,
            sort_keys=True,
            separators=(",", ":"),
        )

        return hashlib.sha256(
            request_json.encode("utf-8")
        ).hexdigest()

    async def check_idempotency(
            self,
            user_id: int,
            key: str,
            request_hash: str,
    ) -> tuple[dict, int] | None:
        record = await self.booking_repository.get_idempotency_record(
            user_id=user_id,
            key=key,
        )

        if record is None:
            return None

        if record.request_hash != request_hash:
            raise IdempotencyKeyConflictError(
                "Ключ идемпотентности уже использован с другими данными"
            )

        return json.loads(record.response_body), record.response_status

    async def validate_resource(self, resource_id: int):
        resource = await self.resource_repository.get_by_id(resource_id)

        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        if not resource.is_active:
            raise InactiveResourceError("Переговорка неактивна")

        return resource

    @staticmethod
    def normalize_to_utc(value: datetime, field: str) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise InvalidBookingTimeError(
                "Время должно содержать информацию о часовом поясе",
                field=field,
            )

        return value.astimezone(UTC)

    @staticmethod
    def validate_booking_time(
            starts_at: datetime,
            ends_at: datetime,
    ):
        starts_at = BookingService.normalize_to_utc(
            starts_at,
            "starts_at",
        )
        ends_at = BookingService.normalize_to_utc(
            ends_at,
            "ends_at",
        )

        now = datetime.now(UTC)

        if starts_at <= now:
            raise InvalidBookingTimeError(
                "Бронирование возможно только на будущее время",
                field="starts_at",
            )

        if ends_at <= starts_at:
            raise InvalidBookingTimeError(
                "Время окончания должно быть позже времени начала",
                field="ends_at",
            )

        duration = ends_at - starts_at

        if duration < timedelta(minutes=15):
            raise InvalidBookingTimeError(
                "Минимальная длительность бронирования — 15 минут",
                field="ends_at",
            )

        if duration > timedelta(hours=8):
            raise InvalidBookingTimeError(
                "Максимальная длительность бронирования — 8 часов",
                field="ends_at",
            )

        if (
                starts_at.minute % 15 != 0
                or starts_at.second != 0
                or starts_at.microsecond != 0
        ):
            raise InvalidBookingTimeError(
                "Время начала должно быть кратно 15 минутам",
                field="starts_at",
            )

    async def validate_working_day(
            self,
            starts_at: datetime,
            ends_at: datetime,
    ) -> bool:
        starts_at = self.normalize_to_utc(starts_at, "starts_at")
        ends_at = self.normalize_to_utc(ends_at, "ends_at")

        current_date = starts_at.date()
        last_date = (ends_at - timedelta(microseconds=1)).date()

        is_stale = False

        while current_date <= last_date:
            is_working_day, day_is_stale = (
                await self.calendar_service.is_working_day(
                    current_date,
                )
            )

            if not is_working_day:
                raise NonWorkingDayError(
                    "Бронирование в нерабочий день невозможно"
                )

            is_stale = is_stale or day_is_stale
            current_date += timedelta(days=1)

        return is_stale

    async def validate_booking_limit(self, user_id: int) -> None:
        active_count = await self.booking_repository.count_active_by_user(
            user_id
        )

        if active_count >= 5:
            raise BookingLimitExceededError(
                "Нельзя иметь больше пяти активных бронирований"
            )

    async def handle_booking_integrity_error(
            self,
            error: IntegrityError,
    ) -> None:
        await self.session.rollback()

        original_error = error.orig

        sqlstate = getattr(original_error, "sqlstate", None)
        constraint_name = getattr(
            original_error,
            "constraint_name",
            None,
        )

        if (
                sqlstate == "23P01"
                and constraint_name == "ex_bookings_no_overlap"
        ):
            raise BookingConflictError(
                "Выбранное время уже занято"
            ) from error

        raise error

    async def create_booking(
            self,
            user_id: int,
            resource_id: int,
            starts_at: datetime,
            ends_at: datetime,
            idempotency_key: str,
            comment: str | None = None,
    ):
        starts_at = self.normalize_to_utc(starts_at, "starts_at")
        ends_at = self.normalize_to_utc(ends_at, "ends_at")

        request_data = {
            "resource_id": resource_id,
            "starts_at": starts_at.isoformat(),
            "ends_at": ends_at.isoformat(),
            "comment": comment,
        }

        request_hash = self.calculate_request_hash(request_data)

        await self.booking_repository.lock_idempotency_key(
            user_id=user_id,
            key=idempotency_key,
        )

        try:
            existing_response = await self.check_idempotency(
                user_id=user_id,
                key=idempotency_key,
                request_hash=request_hash,
            )

            if existing_response is not None:
                await self.session.rollback()
                return existing_response

            await self.validate_resource(resource_id)

            self.validate_booking_time(
                starts_at=starts_at,
                ends_at=ends_at,
            )

            calendar_data_stale = await self.validate_working_day(
                starts_at=starts_at,
                ends_at=ends_at,
            )

            await self.booking_repository.lock_user_booking_limit(user_id)

            await self.validate_booking_limit(user_id)

            available_slots = await self.get_available_slots(
                resource_id=resource_id,
                starts_at=starts_at,
                ends_at=ends_at,
            )

            booking = Booking(
                user_id=user_id,
                resource_id=resource_id,
                starts_at=starts_at,
                ends_at=ends_at,
                status="pending",
                comment=comment,
                calendar_data_stale=calendar_data_stale,
            )

            booking = await self.booking_repository.create(booking)

            await self.time_slot_repository.assign_slots(
                slots=available_slots,
                booking_id=booking.id,
            )

            response_body = json.dumps(
                {
                    "id": booking.id,
                    "created_at": booking.created_at.isoformat(),
                    "user_id": booking.user_id,
                    "resource_id": booking.resource_id,
                    "starts_at": booking.starts_at.isoformat(),
                    "ends_at": booking.ends_at.isoformat(),
                    "status": booking.status,
                    "comment": booking.comment,
                    "calendar_data_stale": booking.calendar_data_stale,
                }
            )

            idempotency_record = IdempotencyRecord(
                user_id=user_id,
                key=idempotency_key,
                request_hash=request_hash,
                response_body=response_body,
                response_status=201,
            )

            await self.booking_repository.create_idempotency_record(
                idempotency_record
            )

            await self.session.commit()

            return json.loads(response_body), 201

        except IntegrityError as error:
            await self.handle_booking_integrity_error(error)

        except Exception:
            await self.session.rollback()
            raise

    async def cancel_booking(
            self,
            booking_id: int,
            user_id: int,
    ):
        try:
            booking = await self.booking_repository.get_by_id_for_update(
                booking_id
            )

            if booking is None:
                raise BookingNotFoundError(
                    "Бронирование не найдено"
                )

            if booking.user_id != user_id:
                raise BookingPermissionError(
                    "Нельзя отменить чужое бронирование"
                )

            if booking.status == "cancelled":
                raise BookingConflictError(
                    "Бронирование уже отменено"
                )

            booking.status = "cancelled"

            await self.time_slot_repository.release_slots(
                booking_id=booking.id,
            )

            await self.session.commit()
            return booking


        except Exception:
            await self.session.rollback()
            raise

    async def confirm_booking(
            self,
            booking_id: int,
            user_id: int,
    ):
        try:
            booking = await self.booking_repository.get_by_id_for_update(
                booking_id
            )

            if booking is None:
                raise BookingNotFoundError(
                    "Бронирование не найдено"
                )

            if booking.user_id != user_id:
                raise BookingPermissionError(
                    "Нельзя подтвердить чужое бронирование"
                )

            if booking.status != "pending":
                raise BookingConflictError(
                    "Подтвердить можно только ожидающее бронирование"
                )

            if datetime.now(UTC) >= (
                    booking.created_at + timedelta(minutes=15)
            ):
                booking.status = "cancelled"

                await self.time_slot_repository.release_slots(
                    booking_id=booking.id,
                )

                await self.session.commit()
                raise BookingConflictError(
                    "Срок подтверждения бронирования истёк"
                )

            booking.status = "confirmed"

            await self.session.commit()

            return booking

        except Exception:
            await self.session.rollback()
            raise
