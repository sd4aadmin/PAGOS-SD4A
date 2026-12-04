from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class WeightEntry(BaseModel):
    id: str
    weight: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)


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
    estimated_hours: Decimal | None = Field(default=None, ge=0, le=Decimal("9999.9"), max_digits=5, decimal_places=1)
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
    estimated_hours: Decimal | None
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


class PercentUpdate(BaseModel):
    percent: int = Field(ge=0, le=100)


class PercentOut(BaseModel):
    item_id: str
    percent: int
    project_total: Decimal | None


class CapacityUpdate(BaseModel):
    weekly_hours: Decimal = Field(ge=1, le=80, max_digits=4, decimal_places=1)


class CapacityOut(BaseModel):
    user_id: str
    weekly_hours: Decimal


class MineItemOut(BaseModel):
    item_id: str
    project_id: str
    project_code: str
    project_name: str
    path: str                       # "Planos › Geometría"
    percent: int
    estimated_hours: Decimal | None
    pending_hours: Decimal
    project_start: date | None       # etapa del proyecto
    project_end: date | None
    overdue: bool


class CellOut(BaseModel):
    day: date
    hours: Decimal
    manual: bool


class ProjectRowOut(BaseModel):
    project_id: str
    code: str
    name: str
    days: list[CellOut]


class DayTotalOut(BaseModel):
    day: date
    hours: Decimal
    over: bool
    holiday: str | None = None


class WeekLoadOut(BaseModel):
    week_start: date
    hours: Decimal
    level: str
    days: list[DayTotalOut]
    projects: list[ProjectRowOut]


class EngineerLoadOut(BaseModel):
    user_id: str
    name: str
    weekly_capacity: Decimal
    weeks: list[WeekLoadOut]
    overdue_items: int


class UnassignedOut(BaseModel):
    project_code: str
    project_name: str
    missing: list[str]


class BehindOut(BaseModel):
    project_code: str
    project_name: str
    progress: int
    expected: int


class OverdueOut(BaseModel):
    project_code: str
    project_name: str
    engineer: str | None
    days_late: int
    pending_count: int


class AlertsOut(BaseModel):
    unassigned_projects: list[UnassignedOut]
    overdue_count: int
    behind_schedule: list[BehindOut]
    overdue_projects: list[OverdueOut]


class ProjectRefOut(BaseModel):
    project_id: str
    code: str
    name: str


class WorkloadOut(BaseModel):
    today: date
    engineers: list[EngineerLoadOut]
    alerts: AlertsOut
    projects: list[ProjectRefOut]        # proyectos vivos, para programar horas a mano


class MonthDayOut(BaseModel):
    date: date
    holiday: str | None


class MonthProjectOut(BaseModel):
    project_id: str
    code: str
    name: str
    hours: Decimal
    manual: bool


class MonthCellOut(BaseModel):
    date: date
    hours: Decimal
    over: bool
    projects: list[MonthProjectOut]


class MonthEngineerOut(BaseModel):
    user_id: str
    name: str
    daily_capacity: Decimal
    capacity: Decimal             # días hábiles sin festivos × capacidad diaria
    scheduled: Decimal
    free: Decimal
    days: list[MonthCellOut]


class MonthOut(BaseModel):
    month: str
    today: date
    days: list[MonthDayOut]
    engineers: list[MonthEngineerOut]


class SummaryDayOut(BaseModel):
    day: date
    hours: Decimal
    over: bool
    holiday: str | None


class SummaryItemOut(BaseModel):
    item_id: str
    path: str


class SummaryProjectOut(BaseModel):
    project_id: str
    code: str
    name: str
    mine: bool
    hours: Decimal
    progress: int
    end: date | None
    overdue: bool
    items: list[SummaryItemOut]


class UpcomingOut(BaseModel):
    project_id: str
    code: str
    name: str
    end: date
    days_left: int
    progress: int


class DoneItemOut(BaseModel):
    project_code: str
    project_name: str
    path: str


class DoneChangeOut(BaseModel):
    project_code: str
    project_name: str
    description: str


class LastWeekOut(BaseModel):
    start: date
    end: date
    items: list[DoneItemOut]
    changes: list[DoneChangeOut]


class SummaryOut(BaseModel):
    """Resumen semanal de un ingeniero: sin valores ni pagos."""
    user_id: str
    name: str
    today: date
    week_start: date
    week_end: date
    hours: Decimal
    capacity: Decimal
    pending_count: int
    overdue_count: int
    days: list[SummaryDayOut]
    projects: list[SummaryProjectOut]
    upcoming: list[UpcomingOut]
    last_week: LastWeekOut


class OverrideUpdate(BaseModel):
    user_id: str
    project_id: str
    day: date
    hours: Decimal | None = Field(default=None, ge=0, le=24, max_digits=3, decimal_places=1)  # None = volver a automático
