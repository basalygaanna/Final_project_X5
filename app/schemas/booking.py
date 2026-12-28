from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.pagination import PaginationResponse


class BookingStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class BookingCreate(BaseModel):
    resource_id: int = Field(ge=1)
    starts_at: datetime
    ends_at: datetime
    comment: str | None = Field(default=None, max_length=500)


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    resource_id: int
    user_id: int
    starts_at: datetime
    ends_at: datetime
    status: BookingStatus
    comment: str | None
    created_at: datetime
    calendar_data_stale: bool = False


class BookingListResponse(BaseModel):
    data: list[BookingResponse]
    pagination: PaginationResponse
