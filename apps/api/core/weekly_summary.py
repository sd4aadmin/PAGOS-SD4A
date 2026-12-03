"""
Resumen de la semana actual de un ingeniero (función pura, sobre el reparto de `core/workload.py`).

Salen en la semana los proyectos con horas y, aunque no las tengan, los asignados con pendientes que estén
vencidos o sin fecha de entrega. Los ítems solo se entregan para los proyectos asignados a la persona.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from core.workload import DAYS_PER_WEEK, ZERO, compute_workload

UPCOMING_DAYS = 14


@dataclass(frozen=True)
class SummaryDay:
    day: date
    hours: Decimal
    over: bool
    holiday: str | None


@dataclass(frozen=True)
class SummaryProject:
    project_id: str
    code: str
    name: str
    mine: bool                  # asignado a la persona
    hours: Decimal
    progress: int
    end: date | None
    overdue: bool
    items: list                 # [(item_id, ruta)] sin hacer


@dataclass(frozen=True)
class Upcoming:
    project_id: str
    code: str
    name: str
    end: date
    days_left: int
    progress: int


@dataclass(frozen=True)
class Summary:
    week_start: date
    week_end: date
    hours: Decimal
    capacity: Decimal
    pending_count: int
    overdue_count: int
    days: list
    projects: list
    upcoming: list


def build_summary(user_id: str, projects: list, weekly_capacity: Decimal, today: date, overrides: dict,
                  holidays: dict, assigned: set, items: dict) -> Summary:
    """`assigned`: proyectos de la persona; `items`: proyecto -> [(item_id, ruta)] sin hacer."""
    load = compute_workload(projects, {user_id: weekly_capacity}, today, overrides, weeks=1, holidays=holidays)
    week = load.engineers[0].weeks[0]
    hours = {row.project_id: sum((c.hours for c in row.days), ZERO) for row in week.projects}

    listed, upcoming = [], []
    for p in projects:
        mine = p.project_id in assigned
        pending = mine and bool(p.pending.get(user_id))
        overdue = pending and p.end is not None and p.end < today
        own_hours = hours.get(p.project_id, ZERO)
        if own_hours > 0 or overdue or (pending and p.end is None):
            listed.append(SummaryProject(
                p.project_id, p.code, p.name, mine, own_hours, p.progress, p.end, overdue,
                list(items.get(p.project_id, [])) if mine else [],
            ))
        if pending and p.end is not None and today <= p.end <= today + timedelta(days=UPCOMING_DAYS):
            upcoming.append(Upcoming(p.project_id, p.code, p.name, p.end, (p.end - today).days, p.progress))

    listed.sort(key=lambda x: (not x.overdue, x.end is None, x.end or date.max, x.code))
    upcoming.sort(key=lambda x: (x.end, x.code))
    working = sum(1 for d in week.days if d.day not in holidays)
    return Summary(
        week_start=week.week_start,
        week_end=week.week_start + timedelta(days=DAYS_PER_WEEK - 1),
        hours=week.hours,
        capacity=weekly_capacity / DAYS_PER_WEEK * working,
        pending_count=sum(len(p.items) for p in listed),
        overdue_count=sum(1 for p in listed if p.overdue),
        days=[SummaryDay(d.day, d.hours, d.over, holidays.get(d.day)) for d in week.days],
        projects=listed,
        upcoming=upcoming,
    )
