from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class WeightEntry(BaseModel):
    id: str
    weight: Decimal = Field(ge=0, le=100)


class WeightsUpdate(BaseModel):
    parent_id: str | None = None     # None = nivel superior (las fases)
    weights: list[WeightEntry]


class TemplateItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None


class TemplateItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: bool | None = None


class ProjectItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None


class ItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    responsible_id: str | None = None
    estimated_hours: Decimal | None = Field(default=None, ge=0, le=Decimal("9999.9"))
    target_date: date | None = None
    active: bool | None = None
    percent: int | None = Field(default=None, ge=0, le=100)


class TemplateItemOut(BaseModel):
    id: str
    parent_id: str | None
    name: str
    weight: Decimal
    sort_order: int
    active: bool


class TemplateOut(BaseModel):
    items: list[TemplateItemOut]
    weights_ok: dict[str, bool]


class ItemOut(BaseModel):
    id: str
    parent_id: str | None
    name: str
    weight: Decimal
    sort_order: int
    active: bool
    responsible_id: str | None
    responsible_name: str | None = None
    estimated_hours: Decimal | None
    target_date: date | None
    percent: Decimal          # derivado en las fases con subfases activas
    is_leaf: bool


class ChecklistOut(BaseModel):
    items: list[ItemOut]
    total: Decimal | None
    weights_ok: dict[str, bool]   # "root" = fases; las demás claves son el id del padre


class HistoryOut(BaseModel):
    id: str
    item_id: str
    item_name: str | None = None
    user_name: str | None = None
    field: str
    old_value: str | None
    new_value: str | None
    created_at: datetime
