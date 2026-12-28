from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.equipment import EquipmentResponse
from app.schemas.pagination import PaginationResponse


class ResourceEquipmentUpdate(BaseModel):
    equipment_ids: list[int]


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
    equipment: list[EquipmentResponse] = Field(default_factory=list)


class ResourceListResponse(BaseModel):
    data: list[ResourceResponse]
    pagination: PaginationResponse



class AvailabilitySlotResponse(BaseModel):
    starts_at: datetime
    ends_at: datetime


class AvailabilityResponse(BaseModel):
    resource_id: int
    date: date
    slots: list[AvailabilitySlotResponse]
