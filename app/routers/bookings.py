from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response, status

from app.dependencies import (
    BookingServiceDep,
    CurrentUser,
)
from app.exceptions import InvalidBookingQueryError
from app.schemas.booking import BookingCreate, BookingListResponse, BookingResponse

router = APIRouter(
    prefix="/api/v1/bookings",
    tags=["bookings"],
)


@router.post(
    "",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_booking(
        booking_data: BookingCreate,
        current_user: CurrentUser,
        booking_service: BookingServiceDep,
        response: Response,
        idempotency_key: UUID = Header(alias="Idempotency-Key"),
):
    result, status_code = await booking_service.create_booking(
        user_id=current_user.id,
        resource_id=booking_data.resource_id,
        starts_at=booking_data.starts_at,
        ends_at=booking_data.ends_at,
        idempotency_key=str(idempotency_key),
        comment=booking_data.comment,
    )

    response.status_code = status_code
    response.headers["Location"] = f"/api/v1/bookings/{result['id']}"

    return result


@router.get("", response_model=BookingListResponse)
async def get_bookings(
        current_user: CurrentUser,
        booking_service: BookingServiceDep,
        resource_id: int | None = None,
        booking_status: str | None = Query(default=None, alias="status"),
        limit: int = Query(default=20, ge=1),
        offset: int = Query(default=0, ge=0),
        sort: str = "starts_at",
        from_date: datetime | None = Query(default=None, alias="from"),
        to_date: datetime | None = Query(default=None, alias="to"),
):
    limit = min(limit, 100)

    if (
            from_date is not None
            and to_date is not None
            and from_date > to_date
    ):
        raise InvalidBookingQueryError(
            "Параметр from не может быть позже параметра to"
        )

    return await booking_service.get_bookings(
        limit=limit,
        offset=offset,
        user_id=current_user.id,
        resource_id=resource_id,
        status=booking_status,
        sort=sort,
        from_date=from_date,
        to_date=to_date,
    )


@router.get("/{booking_id}", response_model=BookingResponse)
async def get_booking(
        booking_id: int,
        current_user: CurrentUser,
        booking_service: BookingServiceDep,
):
    return await booking_service.get_booking(
        booking_id=booking_id,
        user_id=current_user.id,
    )

@router.post("/{booking_id}/confirm", response_model=BookingResponse)
async def confirm_booking(
        booking_id: int,
        current_user: CurrentUser,
        booking_service: BookingServiceDep,
):
    return await booking_service.confirm_booking(
        booking_id=booking_id,
        user_id=current_user.id,
    )


@router.post(
    "/{booking_id}/cancel",
    response_model=BookingResponse,
)
async def cancel_booking(
        booking_id: int,
        current_user: CurrentUser,
        booking_service: BookingServiceDep,
):
    return await booking_service.cancel_booking(
        booking_id=booking_id,
        user_id=current_user.id,
    )