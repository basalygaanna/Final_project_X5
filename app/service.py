import asyncio
import hashlib, json
import random
from datetime import datetime, timedelta, timezone, date, time as datetime_time
import time
import math

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core.security import verify_password, create_access_token
from app.repository import UserRepository, ResourceRepository, \
    BookingRepository, TimeSlotRepository
from app.models import Resource, TimeSlot, Booking, IdempotencyRecord
from app.exceptions import ResourceNotFoundError, InactiveResourceError, \
    InvalidBookingTimeError, NonWorkingDayError, BookingLimitExceededError, \
    BookingConflictError, IdempotencyKeyConflictError, BookingNotFoundError, \
    BookingPermissionError, InvalidCredentialsError


class TimeSlotGenerator:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = TimeSlotRepository(session)

    async def generate_slots(
            self,
            resource_id: int | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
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
                        datetime_time.min,
                        tzinfo=timezone.utc,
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
        now = datetime.now(timezone.utc)

        deleted_count = await self.repository.delete_expired_slots(now)

        await self.session.commit()

        return deleted_count


class PendingBookingCleanupService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.booking_repository = BookingRepository(session)
        self.time_slot_repository = TimeSlotRepository(session)

    async def cleanup_expired_bookings(self) -> int:
        now = datetime.now(timezone.utc)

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


class AuthService:
    def __init__(self, session: AsyncSession):
        self.user_repository = UserRepository(session)

    async def login(self, username: str, password: str) -> str | None:
        user = await self.user_repository.get_by_username(username)

        if user is None:
            raise InvalidCredentialsError(
                "Неверное имя пользователя или пароль"
            )

        if not verify_password(password, user.password_hash):
            raise InvalidCredentialsError(
                "Неверное имя пользователя или пароль"
            )

        return create_access_token(
            user_id=user.id,
            role=user.role,
        )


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

    async def get_resource(self, resource_id: int) -> Resource:
        resource = await self.resource_repository.get_by_id(resource_id)

        if resource is None:
            raise ResourceNotFoundError("Переговорка не найдена")

        return resource

    async def get_available_slots(
            self,
            resource_id: int,
            day: date,
    ) -> list[TimeSlot]:
        starts_at = datetime.combine(day, datetime_time.min)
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
    ) -> dict:
        resources, total = await self.resource_repository.get_all(
            limit=limit,
            offset=offset,
            is_active=is_active,
        )

        return {
            "data": resources,
            "pagination": {
                "total": total,
                "limit": limit,
                "offset": offset,
                "has_more": offset + len(resources) < total,
            },
        }


class CalendarService:
    def __init__(
            self,
            client: httpx.AsyncClient,
            cache_ttl: int = 86400,
    ):
        self.client = client
        self.cache_ttl = cache_ttl
        self.cache: dict[str, tuple[bool, float]] = {}

    async def is_working_day(self, day: date) -> tuple[bool, bool]:
        date_key = day.strftime("%Y%m%d")

        cached = self.cache.get(date_key)

        if cached is not None:
            is_working, cached_at = cached

            if time.monotonic() - cached_at < self.cache_ttl:
                return is_working, False

        for attempt in range(3):
            try:
                response = await self.client.get(f"/{date_key}")

                response.raise_for_status()

                result = response.text.strip()

                if result not in ("0", "1"):
                    raise ValueError("Некорректный ответ календаря")

                is_working = result == "0"

                self.cache[date_key] = (
                    is_working,
                    time.monotonic(),
                )

                return is_working, False



            except (
                    httpx.TimeoutException,
                    httpx.NetworkError,
                    httpx.HTTPStatusError,
            ) as exc:
                if (isinstance(exc,
                               httpx.HTTPStatusError) and exc.response.status_code < 500):
                    break

                if attempt < 2:
                    delay = (0.2 * (2 ** attempt) + random.uniform(0, 0.1 * (
                                2 ** attempt)))
                    await asyncio.sleep(delay)

            except ValueError:
                break

            is_working = day.weekday() < 5
            return is_working, True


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
    def validate_booking_time(
            starts_at: datetime,
            ends_at: datetime,
    ):
        if starts_at.tzinfo is None or ends_at.tzinfo is None:
            raise InvalidBookingTimeError(
                "Время должно содержать информацию о часовом поясе",
                field="starts_at",
            )

        now = datetime.now(timezone.utc)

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
        current_date = starts_at.date()
        last_date = (ends_at - timedelta(microseconds=1)).date()

        is_stale = False

        while current_date <= last_date:
            is_working_day, day_is_stale = (
                await self.calendar_service.is_working_day(current_date)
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

            resource = await self.validate_resource(resource_id)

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

            if datetime.now(timezone.utc) >= (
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
