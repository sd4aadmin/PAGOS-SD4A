"""
Carga por ingeniero (función pura, sin base de datos).

Las fechas son las de la etapa del proyecto (inicio → entrega); los ítems del checklist no llevan fecha
propia. Las horas pendientes de cada ítem (horas estimadas × (100 − %) / 100) se reparten de forma uniforme
entre los días hábiles (lunes a viernes) desde hoy —o desde el inicio, si la etapa aún no empieza— hasta la
entrega, y se suman por semana (lunes a domingo). Si la entrega ya pasó, no deja días hábiles o el proyecto
no tiene fecha de entrega, el pendiente carga en la semana actual (la carga no debe quedar oculta).
Un ítem sin horas o al 100 % no carga nada.

Las alertas solo miran proyectos En curso (`IN_PROGRESS`): ítems sin responsable u horas, proyectos sin fecha
de entrega, ítems sin terminar con la entrega vencida y proyectos con el avance atrasado más de
`BEHIND_THRESHOLD` puntos respecto al tiempo transcurrido.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

DEFAULT_CAPACITY = Decimal("40")
BEHIND_THRESHOLD = Decimal("15")
ACTIVE_STATUS = "IN_PROGRESS"


@dataclass(frozen=True)
class WorkItem:
    item_id: str
    responsible_id: str | None
    estimated_hours: Decimal | None
    percent: int
    project_code: str
    project_status: str
    project_start: date | None
    project_end: date | None
    progress: int          # avance del proyecto que ve el cliente (0–100)


@dataclass(frozen=True)
class WeekLoad:
    week_start: date
    hours: Decimal
    level: str


@dataclass(frozen=True)
class EngineerLoad:
    user_id: str
    weekly_capacity: Decimal
    weeks: list[WeekLoad]
    overdue_items: int


@dataclass(frozen=True)
class UnassignedProject:
    project_code: str
    missing: tuple[str, ...]      # subconjunto de ("responsable", "horas", "fecha")


@dataclass(frozen=True)
class BehindProject:
    project_code: str
    progress: int
    expected: int                 # % de tiempo transcurrido


@dataclass(frozen=True)
class Alerts:
    unassigned_projects: list[UnassignedProject] = field(default_factory=list)
    overdue_count: int = 0
    behind_schedule: list[BehindProject] = field(default_factory=list)


@dataclass(frozen=True)
class WorkloadResult:
    engineers: list[EngineerLoad]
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


def _pending(item: WorkItem) -> Decimal:
    if item.estimated_hours is None or item.estimated_hours <= 0 or item.percent >= 100:
        return Decimal("0")
    return Decimal(item.estimated_hours) * (100 - item.percent) / 100


def _distribute(item: WorkItem, today: date) -> dict[date, Decimal]:
    """Horas pendientes por inicio de semana."""
    hours = _pending(item)
    if hours == 0:
        return {}
    current = week_start(today)
    if item.project_end is None or item.project_end < today:
        return {current: hours}
    begin = today
    if item.project_start is not None and today < item.project_start <= item.project_end:
        begin = item.project_start  # la etapa aún no empieza
    days = business_days(begin, item.project_end)
    if not days:
        return {week_start(begin): hours}
    per_week: dict[date, int] = {}
    for d in days:
        w = week_start(d)
        per_week[w] = per_week.get(w, 0) + 1
    # una sola división por semana: evita arrastrar restos de redondeo de una división por día
    return {w: hours * n / len(days) for w, n in per_week.items()}


def _expected_percent(item: WorkItem, today: date) -> Decimal | None:
    if item.project_start is None or item.project_end is None or item.project_end <= item.project_start:
        return None
    total = (item.project_end - item.project_start).days
    elapsed = (today - item.project_start).days
    return max(Decimal("0"), min(Decimal("100"), Decimal(elapsed) * 100 / Decimal(total)))


def compute_workload(items: list[WorkItem], capacities: dict[str, Decimal], today: date, weeks: int = 6) -> WorkloadResult:
    first = week_start(today)
    week_starts = [first + timedelta(weeks=n) for n in range(weeks)]

    user_ids = list(capacities)
    user_ids += [i.responsible_id for i in items if i.responsible_id and i.responsible_id not in capacities]

    load: dict[str, dict[date, Decimal]] = {u: {w: Decimal("0") for w in week_starts} for u in user_ids}
    overdue: dict[str, int] = {u: 0 for u in user_ids}
    for item in items:
        if item.responsible_id is None:
            continue
        for w, h in _distribute(item, today).items():
            if w in load[item.responsible_id]:
                load[item.responsible_id][w] += h
        if item.project_end is not None and item.project_end < today and item.percent < 100:
            overdue[item.responsible_id] += 1

    engineers = []
    for u in user_ids:
        cap = Decimal(capacities.get(u, DEFAULT_CAPACITY))
        engineers.append(EngineerLoad(
            user_id=u, weekly_capacity=cap, overdue_items=overdue[u],
            weeks=[WeekLoad(w, load[u][w], level(load[u][w], cap)) for w in week_starts],
        ))

    # ── Alertas: solo proyectos En curso ──
    missing_by_project: dict[str, set[str]] = {}
    overdue_count = 0
    behind: dict[str, BehindProject] = {}
    for item in items:
        if item.project_status != ACTIVE_STATUS:
            continue
        if item.percent < 100:
            missing = missing_by_project.setdefault(item.project_code, set())
            if item.responsible_id is None:
                missing.add("responsable")
            if item.estimated_hours is None or item.estimated_hours <= 0:
                missing.add("horas")
            if item.project_end is None:
                missing.add("fecha")
            if item.project_end is not None and item.project_end < today:
                overdue_count += 1
        expected = _expected_percent(item, today)
        if expected is not None and item.project_code not in behind and expected - item.progress > BEHIND_THRESHOLD:
            behind[item.project_code] = BehindProject(item.project_code, item.progress, int(expected))

    order = ("responsable", "horas", "fecha")
    unassigned = [UnassignedProject(code, tuple(m for m in order if m in miss))
                  for code, miss in missing_by_project.items() if miss]
    return WorkloadResult(engineers=engineers, alerts=Alerts(unassigned, overdue_count, list(behind.values())))
