"""
Carga por ingeniero (función pura, sin base de datos).

**Automático:** cada día hábil, la capacidad diaria de la persona (capacidad semanal / 5; 8 h por defecto)
se reparte en partes iguales entre los proyectos activos ese día en los que tiene algo pendiente. Un proyecto
está activo entre su inicio (o desde hoy, si no lo tiene) y su entrega. Si la entrega ya pasó y queda algo
pendiente, ocupa los días que quedan de la semana actual. Sin fecha de entrega no ocupa horas (sale en las
alertas). Cuando se marca todo como hecho, el proyecto deja de ocupar horas.

**Festivos:** no reciben horas automáticas y no cuentan como capacidad (las horas manuales sí se respetan y
marcan el día como excedido).

**Manual:** las horas escritas para (persona, proyecto, día) mandan; lo que quede de la capacidad de ese día se
reparte entre los demás proyectos automáticos. Si lo manual supera la capacidad, el día se marca excedido.

Las alertas solo miran proyectos En curso (`IN_PROGRESS`): pendientes sin responsable, proyectos sin fecha de
entrega, pendientes con la entrega vencida y proyectos con el avance atrasado más de `BEHIND_THRESHOLD` puntos
respecto al tiempo transcurrido.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

DEFAULT_CAPACITY = Decimal("40")
BEHIND_THRESHOLD = Decimal("15")
ACTIVE_STATUS = "IN_PROGRESS"
DAYS_PER_WEEK = 5
ZERO = Decimal("0")


@dataclass(frozen=True)
class WorkProject:
    project_id: str
    code: str
    name: str
    status: str
    start: date | None
    end: date | None
    progress: int                       # avance que ve el cliente (0–100)
    pending: dict                       # responsable (o None) -> número de ítems sin hacer


@dataclass(frozen=True)
class Cell:
    day: date
    hours: Decimal
    manual: bool


@dataclass(frozen=True)
class ProjectRow:
    project_id: str
    code: str
    name: str
    days: list


@dataclass(frozen=True)
class DayTotal:
    day: date
    hours: Decimal
    over: bool


@dataclass(frozen=True)
class WeekLoad:
    week_start: date
    hours: Decimal
    level: str
    days: list                          # list[DayTotal], lunes a viernes
    projects: list                      # list[ProjectRow]


@dataclass(frozen=True)
class EngineerLoad:
    user_id: str
    weekly_capacity: Decimal
    weeks: list
    overdue_items: int


@dataclass(frozen=True)
class UnassignedProject:
    project_code: str
    project_name: str
    missing: tuple[str, ...]            # subconjunto de ("responsable", "fecha")


@dataclass(frozen=True)
class BehindProject:
    project_code: str
    project_name: str
    progress: int
    expected: int                       # % de tiempo transcurrido


@dataclass(frozen=True)
class OverdueProject:
    project_code: str
    project_name: str
    owners: tuple[str, ...]             # ingenieros con algo sin marcar (vacío = sin asignar)
    days_late: int                      # días calendario desde la entrega
    pending_count: int


@dataclass(frozen=True)
class Alerts:
    unassigned_projects: list = field(default_factory=list)
    overdue_count: int = 0
    behind_schedule: list = field(default_factory=list)
    overdue_projects: list = field(default_factory=list)  # la más atrasada primero


@dataclass(frozen=True)
class WorkloadResult:
    engineers: list
    alerts: Alerts


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def business_days(start: date, end: date) -> list[date]:
    days, d = [], start
    while d <= end:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def level(hours: Decimal, capacity: Decimal) -> str:
    if capacity <= 0:
        return "red" if hours > 0 else "green"
    if hours < capacity * Decimal("0.8"):
        return "green"
    if hours <= capacity:
        return "amber"
    return "red"


def _is_active(project: WorkProject, day: date, today: date) -> bool:
    if project.end is None:
        return False
    if project.end < today:  # vencido: lo que falta ocupa el resto de la semana actual
        return today <= day <= week_start(today) + timedelta(days=4)
    start = project.start if project.start is not None and project.start <= project.end else today
    return start <= day <= project.end


def month_week_starts(year: int, month: int) -> list[date]:
    """Lunes de las semanas que tienen algún día hábil dentro del mes."""
    first = date(year, month, 1)
    following = date(year + (month == 12), month % 12 + 1, 1)
    return sorted({week_start(d) for d in business_days(first, following - timedelta(days=1))})


def _week(user_id: str, projects: list, monday: date, capacity: Decimal, today: date, overrides: dict,
          holidays) -> WeekLoad:
    daily = capacity / DAYS_PER_WEEK
    days = [monday + timedelta(days=n) for n in range(DAYS_PER_WEEK)]
    cells: dict[str, dict[date, Cell]] = {}
    totals: list[DayTotal] = []
    week_total = ZERO
    for day in days:
        manual = {p.project_id: overrides[(user_id, p.project_id, day)]
                  for p in projects if (user_id, p.project_id, day) in overrides}
        day_capacity = ZERO if day in holidays else daily
        auto = [p for p in projects
                if day not in holidays and p.project_id not in manual and p.pending.get(user_id) and _is_active(p, day, today)]
        manual_total = sum(manual.values(), ZERO)
        rest = max(ZERO, day_capacity - manual_total) if auto else ZERO
        total = manual_total + rest  # exacto: sin sumar partes redondeadas (8/3 no debe "exceder" el día)
        week_total += total
        totals.append(DayTotal(day, total, total > day_capacity))
        for pid, h in manual.items():
            cells.setdefault(pid, {})[day] = Cell(day, h, True)
        for p in auto:
            share = (rest / len(auto)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            cells.setdefault(p.project_id, {})[day] = Cell(day, share, False)
    rows = [
        ProjectRow(p.project_id, p.code, p.name, [cells[p.project_id].get(d, Cell(d, ZERO, False)) for d in days])
        for p in sorted(projects, key=lambda x: x.code) if p.project_id in cells
    ]
    available = daily * sum(1 for d in days if d not in holidays)
    return WeekLoad(monday, week_total, level(week_total, available), totals, rows)


def expected_percent(project: WorkProject, today: date) -> Decimal | None:
    if project.start is None or project.end is None or project.end <= project.start:
        return None
    total = (project.end - project.start).days
    elapsed = (today - project.start).days
    return max(ZERO, min(Decimal("100"), Decimal(elapsed) * 100 / Decimal(total)))


def compute_workload(projects: list, capacities: dict, today: date, overrides: dict, weeks: int = 6,
                     first_week: date | None = None, holidays=frozenset()) -> WorkloadResult:
    first = first_week or week_start(today)
    week_starts = [first + timedelta(weeks=n) for n in range(weeks)]

    user_ids = list(capacities)
    for p in projects:
        user_ids += [u for u in p.pending if u is not None and u not in user_ids]

    engineers = []
    for u in user_ids:
        capacity = Decimal(capacities.get(u, DEFAULT_CAPACITY))
        engineers.append(EngineerLoad(
            user_id=u, weekly_capacity=capacity,
            weeks=[_week(u, projects, monday, capacity, today, overrides, holidays) for monday in week_starts],
            overdue_items=sum(p.pending.get(u, 0) for p in projects if p.end is not None and p.end < today),
        ))

    # ── Alertas: solo proyectos En curso ──
    unassigned, behind, overdue, overdue_count = [], [], [], 0
    for p in projects:
        if p.status != ACTIVE_STATUS:
            continue
        if p.pending:
            missing = []
            if p.pending.get(None):
                missing.append("responsable")
            if p.end is None:
                missing.append("fecha")
            if missing:
                unassigned.append(UnassignedProject(p.code, p.name, tuple(missing)))
            if p.end is not None and p.end < today:
                items = sum(p.pending.values())
                overdue_count += items
                owners = tuple(u for u in p.pending if u is not None)
                overdue.append(OverdueProject(p.code, p.name, owners, (today - p.end).days, items))
        expected = expected_percent(p, today)
        if expected is not None and expected - p.progress > BEHIND_THRESHOLD:
            behind.append(BehindProject(p.code, p.name, p.progress, int(expected)))

    overdue.sort(key=lambda o: (-o.days_late, o.project_code))
    return WorkloadResult(engineers=engineers, alerts=Alerts(unassigned, overdue_count, behind, overdue))
