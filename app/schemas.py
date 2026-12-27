from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from enum import Enum


class TokenRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ResourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    capacity: int = Field(ge=1, le=500)
    is_active: bool = True


class ResourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    capacity: int
    is_active: bool
    created_at: datetime


class PaginationResponse(BaseModel):
    total: int
    limit: int
    offset: int
    has_more: bool


class ResourceListResponse(BaseModel):
    data: list[ResourceResponse]
    pagination: PaginationResponse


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
