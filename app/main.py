import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.database import SessionFactory, engine
from app.exceptions import (
    BookingConflictError,
    BookingError,
    BookingLimitExceededError,
    BookingNotFoundError,
    BookingPermissionError,
    EquipmentConflictError,
    EquipmentNotFoundError,
    IdempotencyKeyConflictError,
    InactiveResourceError,
    InvalidBookingQueryError,
    InvalidBookingTimeError,
    InvalidCredentialsError,
    NonWorkingDayError,
    ResourceNotFoundError,
)
from app.routers.authentication import router as auth_router
from app.routers.bookings import router as bookings_router
from app.routers.equipment import router as equipment_router
from app.routers.resources import router as resources_router
from app.routers.users import router as users_router
from app.services.booking import PendingBookingCleanupService
from app.services.calendar import CalendarService
from app.services.timeslot import SlotCleanupService, TimeSlotGenerator

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.calendar_client = httpx.AsyncClient(
        base_url=settings.CALENDAR_BASE_URL,
        timeout=httpx.Timeout(
            connect=2.0,
            read=3.0,
            write=2.0,
            pool=2.0,
        ),
    )

    app.state.calendar_service = CalendarService(
        client=app.state.calendar_client,
    )

    generator_task = None
    cleanup_task = None
    pending_booking_cleanup_task = None

    try:
        generator_task = asyncio.create_task(
            run_daily_task(
                run_slot_generator,
                hour=0,
                minute=5,
                run_immediately=True,
            )
        )

        cleanup_task = asyncio.create_task(
            run_daily_task(
                run_slot_cleanup,
                hour=0,
                minute=10,
            )
        )

        pending_booking_cleanup_task = asyncio.create_task(
            run_periodic_task(
                run_pending_booking_cleanup,
                interval_seconds=60,
            )
        )

        yield
    finally:
        tasks = [
            task
            for task in
            (generator_task, cleanup_task, pending_booking_cleanup_task)
            if task is not None
        ]

        for task in tasks:
            task.cancel()

        if tasks:
            await asyncio.gather(
                *tasks,
                return_exceptions=True,
            )

        await app.state.calendar_client.aclose()
        await engine.dispose()


def seconds_until_next_run(hour: int, minute: int) -> float:
    now = datetime.now(UTC)

    next_run = now.replace(
        hour=hour,
        minute=minute,
        second=0,
        microsecond=0,
    )

    if next_run <= now:
        next_run += timedelta(days=1)

    return (next_run - now).total_seconds()


async def run_slot_generator():
    async with SessionFactory() as session:
        try:
            generator = TimeSlotGenerator(session)
            await generator.generate_slots()
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def run_slot_cleanup():
    async with SessionFactory() as session:
        cleanup_service = SlotCleanupService(session)
        deleted_count = await cleanup_service.cleanup_expired_slots()

        logger.info(
            "Удалено устаревших слотов: %s",
            deleted_count,
        )


async def run_pending_booking_cleanup():
    async with SessionFactory() as session:
        cleanup_service = PendingBookingCleanupService(session)
        cancelled_count = await cleanup_service.cleanup_expired_bookings()

        logger.info(
            "Отменено просроченных бронирований: %s",
            cancelled_count,
        )


async def run_daily_task(
        task,
        hour: int,
        minute: int,
        run_immediately: bool = False,
):
    if run_immediately:
        try:
            await task()
        except Exception:
            logger.exception("Ошибка при выполнении фоновой задачи")

    while True:
        seconds = seconds_until_next_run(hour, minute)
        await asyncio.sleep(seconds)

        try:
            await task()
        except Exception:
            logger.exception("Ошибка при выполнении фоновой задачи")


async def run_periodic_task(task, interval_seconds: int):
    while True:
        try:
            await task()
        except Exception:
            logger.exception("Ошибка выполнения периодической задачи")

        await asyncio.sleep(interval_seconds)


app = FastAPI(
    title="Meeting Room Booking API",
    version="1.0.0",
    lifespan=lifespan,
)


def get_validation_details(errors: list) -> list:
    details = []

    for error in errors:
        location = list(error.get("loc", []))

        if location and location[0] in {
            "body", "query", "path", "header", "cookie"
        }:
            location.pop(0)

        field = ""

        for part in location:
            if isinstance(part, int):
                field += f"[{part}]"
            else:
                if field:
                    field += "."
                field += str(part)

        error_type = error.get("type", "")

        if error_type == "missing":
            issue = "required"
        elif "greater_than" in error_type:
            issue = "minimum"
        elif "less_than" in error_type:
            issue = "maximum"
        elif "parsing" in error_type or "type" in error_type:
            issue = "format"
        else:
            issue = "business_rule"

        details.append({
            "field": field,
            "issue": issue,
            "message": error.get("msg", "Некорректное значение"),
        })

    return details


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
        request: Request,
        exc: StarletteHTTPException,
):
    error_codes = {
        400: "INVALID_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "INVALID_STATE",
        422: "VALIDATION_ERROR",
    }

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": error_codes.get(
                    exc.status_code,
                    "INTERNAL_ERROR",
                ),
                "message": str(exc.detail),
                "details": [],
                "request_id": str(uuid4()),
            }
        },
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
):
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Некорректные данные запроса",
                "details": get_validation_details(exc.errors()),
                "request_id": str(uuid4()),
            }
        },
    )


@app.exception_handler(BookingError)
async def booking_exception_handler(
        request: Request,
        exc: BookingError,
):
    error_mapping = {
        ResourceNotFoundError: (404, "NOT_FOUND"),
        BookingNotFoundError: (404, "NOT_FOUND"),
        InactiveResourceError: (409, "RESOURCE_INACTIVE"),
        InvalidBookingTimeError: (422, "VALIDATION_ERROR"),
        NonWorkingDayError: (422, "NON_WORKING_DAY"),
        BookingLimitExceededError: (409, "BOOKING_LIMIT_REACHED"),
        BookingConflictError: (409, "SLOT_TAKEN"),
        IdempotencyKeyConflictError: (409, "IDEMPOTENCY_MISMATCH"),
        BookingPermissionError: (403, "FORBIDDEN"),
        InvalidCredentialsError: (401, "INVALID_CREDENTIALS"),
        InvalidBookingQueryError: (400, "VALIDATION_ERROR"),
        EquipmentNotFoundError: (404, "NOT_FOUND"),
        EquipmentConflictError: (409, "EQUIPMENT_IN_USE"),
    }

    status_code, error_code = error_mapping.get(
        type(exc),
        (400, "INVALID_REQUEST"),
    )

    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": error_code,
                "message": str(exc),
                "details": exc.details,
                "request_id": str(uuid4()),
            }
        },
    )


app.include_router(auth_router)
app.include_router(users_router)
app.include_router(resources_router)
app.include_router(bookings_router)
app.include_router(equipment_router)


@app.get("/api/v1/health", tags=["system"])
async def health_check():
    return {"status": "ok"}
