"""Checklist de avance ponderado: plantilla base y checklist de cada proyecto (solo ADMIN).

Los cambios del checklist se auditan en `project_progress_history`, nunca en `activity_logs`
(el cliente puede leer la actividad de su proyecto). Cada cambio recalcula `projects.progress_checklist`.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from deps import require_roles
from models.user import User, Role
from models.project import Project
from models.project_change import ProjectChange
from models.progress import ProgressTemplateItem, ProjectProgressItem, ProjectProgressHistory, EngineerCapacity, WorkloadOverride
from schemas.progress import (
    WeightsUpdate, TemplateItemCreate, TemplateItemPatch, ProjectItemCreate, ItemPatch,
    TemplateItemOut, TemplateOut, ItemOut, ChecklistOut, HistoryOut, PercentUpdate, PercentOut, MineItemOut,
    WeekLoadOut, EngineerLoadOut, UnassignedOut, BehindOut, AlertsOut, WorkloadOut,
    CellOut, ProjectRowOut, DayTotalOut, ProjectRefOut, OverrideUpdate, MonthOut, MonthDayOut, MonthCellOut,
    MonthEngineerOut, MonthProjectOut, SummaryOut, SummaryDayOut, SummaryItemOut, SummaryProjectOut, UpcomingOut,
    DoneItemOut, DoneChangeOut, LastWeekOut, OverdueOut,
)
from core.progress_calc import Node, compute, is_leaf
from core.progress_service import copy_template_to_project, recalc_project, log_change
from core.project_status import canonical_status, status_from_checklist, refresh_project_status, confirmed_paid_total
from core.audit import log_action
from core.config import settings
import core.email as mailer
from core.permissions import ensure_admin_or_project_engineer
from core.progress_calc import display_progress
from core.workload import WorkProject, compute_workload, week_start, month_week_starts, business_days, DEFAULT_CAPACITY
from core.holidays import colombian_holidays
from core.weekly_summary import build_summary
from core.workload_export import ExportProject, build_workbook

router = APIRouter(tags=["progress"])

ADMIN = Depends(require_roles(Role.ADMIN))


def _key(parent_id: str | None) -> str:
    return "root" if parent_id is None else parent_id


def _weights_ok_out(weights_ok: dict) -> dict[str, bool]:
    return {_key(k): v for k, v in weights_ok.items()}


def _fmt(value) -> str:
    return format(value, "f") if isinstance(value, Decimal) else str(value)


def _check_new_weights(siblings, body: WeightsUpdate) -> dict[str, Decimal]:
    """Valida que `body` cubra exactamente a los hermanos activos y sume 100."""
    expected = {s.id for s in siblings if s.active}
    given = [w.id for w in body.weights]
    if len(given) != len(set(given)) or set(given) != expected:
        raise HTTPException(status_code=400, detail="Los pesos deben cubrir exactamente los ítems activos de este nivel")
    total = sum((w.weight for w in body.weights), Decimal("0"))
    if total != Decimal("100"):
        raise HTTPException(status_code=400, detail=f"Los pesos de este nivel deben sumar 100 (suman {_fmt(total.normalize())})")
    return {w.id: w.weight for w in body.weights}


# ─── PLANTILLA ────────────────────────────────────────────────────────────────

async def _template_items(db: AsyncSession) -> list[ProgressTemplateItem]:
    return list((await db.execute(
        select(ProgressTemplateItem).order_by(ProgressTemplateItem.sort_order, ProgressTemplateItem.name)
    )).scalars().all())


def _template_out(item: ProgressTemplateItem) -> TemplateItemOut:
    return TemplateItemOut(id=item.id, parent_id=item.parent_id, name=item.name, weight=item.weight,
                           sort_order=item.sort_order, active=item.active)


@router.get("/progress/template", response_model=TemplateOut)
async def get_template(db: AsyncSession = Depends(get_db), _: User = ADMIN):
    items = await _template_items(db)
    result = compute([Node(i.id, i.parent_id, Decimal(i.weight), 0, i.active) for i in items])
    return TemplateOut(items=[_template_out(i) for i in items], weights_ok=_weights_ok_out(result.weights_ok))


@router.post("/progress/template/items", response_model=TemplateItemOut, status_code=status.HTTP_201_CREATED)
async def add_template_item(body: TemplateItemCreate, db: AsyncSession = Depends(get_db), _: User = ADMIN):
    items = await _template_items(db)
    if body.parent_id is not None:
        parent = next((i for i in items if i.id == body.parent_id), None)
        if parent is None or parent.parent_id is not None:
            raise HTTPException(status_code=400, detail="El padre debe ser una fase de la plantilla")
    order = max((i.sort_order for i in items if i.parent_id == body.parent_id), default=0) + 1
    item = ProgressTemplateItem(id=str(uuid.uuid4()), parent_id=body.parent_id, name=body.name.strip(),
                                weight=Decimal("0"), sort_order=order, active=True)
    db.add(item)
    await db.commit()
    return _template_out(item)


@router.patch("/progress/template/items/{item_id}", response_model=TemplateItemOut)
async def patch_template_item(item_id: str, body: TemplateItemPatch, db: AsyncSession = Depends(get_db), _: User = ADMIN):
    item = (await db.execute(select(ProgressTemplateItem).where(ProgressTemplateItem.id == item_id))).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Ítem de plantilla no encontrado")
    if body.name is not None:
        item.name = body.name.strip()
    if body.active is not None:
        item.active = body.active
    await db.commit()
    return _template_out(item)


@router.put("/progress/template/weights", response_model=TemplateOut)
async def put_template_weights(body: WeightsUpdate, db: AsyncSession = Depends(get_db), _: User = ADMIN):
    items = await _template_items(db)
    siblings = [i for i in items if i.parent_id == body.parent_id]
    new = _check_new_weights(siblings, body)
    for item in siblings:
        if item.id in new:
            item.weight = new[item.id]
    await db.commit()
    result = compute([Node(i.id, i.parent_id, Decimal(i.weight), 0, i.active) for i in items])
    return TemplateOut(items=[_template_out(i) for i in items], weights_ok=_weights_ok_out(result.weights_ok))


# ─── ESTADO DEL PROYECTO SEGÚN EL CHECKLIST ───────────────────────────────────

async def _recalc_and_sync_status(db: AsyncSession, project: Project, ticked: bool, user: User) -> bool:
    """Recalcula el avance y mueve el estado. Devuelve True si hay que avisar al cliente de que quedó completo."""
    previous_total = project.progress_checklist
    before = canonical_status(project.status)
    await recalc_project(db, project.id)
    total = project.progress_checklist
    project.status = status_from_checklist(project.status, previous_total, total, ticked)
    await refresh_project_status(db, project)  # Terminado y pagado por completo → Entregado
    after = canonical_status(project.status)
    if after != before:
        # sin detalle del checklist: este registro sí lo puede ver el cliente
        await log_action(db, "PROJECT_STATUS_CHANGED", f"Proyecto {project.code}: cambio de estado",
                         user_id=user.id, project_id=project.id, metadata={"from": before, "to": after})
    just_completed = total is not None and total >= 100 and (previous_total is None or previous_total < 100)
    if just_completed and project.completion_notified_at is None:
        project.completion_notified_at = datetime.now(timezone.utc).replace(tzinfo=None)
        return True
    return False


async def _notify_completed(db: AsyncSession, project: Project) -> None:
    client = (await db.execute(select(User).where(User.id == project.client_id))).scalar_one_or_none()
    if client:
        pending = Decimal(str(project.total_value)) - await confirmed_paid_total(db, project.id)
        mailer.fire(mailer.send_project_completed(
            to=client.email, client_name=client.name, project_name=project.name, project_code=project.code,
            pending=f"${float(pending):,.0f} COP" if pending > 0 else None,
            app_url=settings.APP_URL, project_id=project.id,
        ))


# ─── CHECKLIST DE UN PROYECTO ─────────────────────────────────────────────────

async def _project_locked(db: AsyncSession, project_id: str) -> Project:
    project = (await db.execute(
        select(Project).where(Project.id == project_id).with_for_update()
    )).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")
    return project


async def _project_items(db: AsyncSession, project_id: str) -> list[ProjectProgressItem]:
    return list((await db.execute(
        select(ProjectProgressItem).where(ProjectProgressItem.project_id == project_id)
        .order_by(ProjectProgressItem.sort_order, ProjectProgressItem.name)
    )).scalars().all())


async def _checklist_out(db: AsyncSession, project_id: str) -> ChecklistOut:
    items = await _project_items(db, project_id)
    nodes = [Node(i.id, i.parent_id, Decimal(i.weight), i.percent, i.active) for i in items]
    result = compute(nodes)
    out = [
        ItemOut(
            id=i.id, parent_id=i.parent_id, name=i.name, weight=i.weight, sort_order=i.sort_order, active=i.active,
            estimated_hours=i.estimated_hours,
            percent=result.percents.get(i.id, Decimal(i.percent)), is_leaf=is_leaf(i.id, nodes),
        )
        for i in items
    ]
    return ChecklistOut(items=out, total=result.total, weights_ok=_weights_ok_out(result.weights_ok))


@router.post("/projects/{project_id}/progress/activate", response_model=ChecklistOut)
async def activate_progress(project_id: str, db: AsyncSession = Depends(get_db), user: User = ADMIN):
    project = await _project_locked(db, project_id)
    if canonical_status(project.status) not in ("PENDING_ADVANCE", "IN_PROGRESS"):
        raise HTTPException(status_code=409, detail="Solo se puede activar el checklist en proyectos en Anticipo o En curso")
    existing = (await db.execute(
        select(func.count()).select_from(ProjectProgressItem).where(ProjectProgressItem.project_id == project_id)
    )).scalar_one()
    if existing:
        raise HTTPException(status_code=409, detail="Este proyecto ya tiene el checklist activado")
    if await copy_template_to_project(db, project_id) == 0:
        raise HTTPException(status_code=400, detail="La plantilla no tiene fases activas")
    await recalc_project(db, project_id)
    await db.commit()
    return await _checklist_out(db, project_id)


@router.get("/projects/{project_id}/progress", response_model=ChecklistOut)
async def get_progress(project_id: str, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_roles(Role.ADMIN, Role.ENGINEER))):
    """Consulta del checklist: el ADMIN y el ingeniero asignado. Modificarlo sigue siendo del ADMIN."""
    project = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")
    ensure_admin_or_project_engineer(user, project)
    return await _checklist_out(db, project_id)


@router.post("/projects/{project_id}/progress/items", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
async def add_progress_item(project_id: str, body: ProjectItemCreate, db: AsyncSession = Depends(get_db), user: User = ADMIN):
    await _project_locked(db, project_id)
    items = await _project_items(db, project_id)
    if not items:
        raise HTTPException(status_code=409, detail="Activa primero el checklist de este proyecto")
    if body.parent_id is not None:
        parent = next((i for i in items if i.id == body.parent_id), None)
        if parent is None or parent.parent_id is not None:
            raise HTTPException(status_code=400, detail="El padre debe ser una fase del proyecto")
    order = max((i.sort_order for i in items if i.parent_id == body.parent_id), default=0) + 1
    item = ProjectProgressItem(id=str(uuid.uuid4()), project_id=project_id, template_item_id=None, parent_id=body.parent_id,
                               name=body.name.strip(), weight=Decimal("0"), sort_order=order, active=True, percent=0)
    db.add(item)
    await db.flush()
    await log_change(db, project_id=project_id, item_id=item.id, user_id=user.id, field="created", old=None, new=item.name)
    await recalc_project(db, project_id)
    await db.commit()
    out = await _checklist_out(db, project_id)
    return next(i for i in out.items if i.id == item.id)


@router.patch("/projects/{project_id}/progress/items/{item_id}", response_model=ItemOut)
async def patch_progress_item(project_id: str, item_id: str, body: ItemPatch,
                              db: AsyncSession = Depends(get_db), user: User = ADMIN):
    project = await _project_locked(db, project_id)
    items = await _project_items(db, project_id)
    item = next((i for i in items if i.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Ítem no encontrado")
    sent = body.model_fields_set

    if "percent" in sent and body.percent is not None:
        nodes = [Node(i.id, i.parent_id, Decimal(i.weight), i.percent, i.active) for i in items]
        if not is_leaf(item.id, nodes):
            raise HTTPException(status_code=400, detail="El avance de una fase con subfases se calcula solo; edita sus subfases")

    changes = []  # (campo, antes, después)
    def apply(field: str, attr: str, new):
        old = getattr(item, attr)
        if old != new:
            setattr(item, attr, new)
            changes.append((field, old, new))

    if body.name is not None:
        apply("name", "name", body.name.strip())
    if "estimated_hours" in sent:
        apply("estimated_hours", "estimated_hours", body.estimated_hours)
    if body.active is not None:
        apply("active", "active", body.active)
    if "percent" in sent and body.percent is not None:
        apply("percent", "percent", body.percent)

    for field, old, new in changes:
        await log_change(db, project_id=project_id, item_id=item.id, user_id=user.id, field=field,
                         old=None if old is None else _fmt(old), new=None if new is None else _fmt(new))
    notify = False
    if any(field in ("percent", "active") for field, _old, _new in changes):
        ticked = any(field == "percent" for field, _old, _new in changes) and item.percent > 0
        notify = await _recalc_and_sync_status(db, project, ticked, user)
    else:
        await recalc_project(db, project_id)
    await db.commit()
    if notify:
        await _notify_completed(db, project)
    out = await _checklist_out(db, project_id)
    return next(i for i in out.items if i.id == item_id)


@router.put("/projects/{project_id}/progress/weights", response_model=ChecklistOut)
async def put_progress_weights(project_id: str, body: WeightsUpdate, db: AsyncSession = Depends(get_db), user: User = ADMIN):
    await _project_locked(db, project_id)
    items = await _project_items(db, project_id)
    siblings = [i for i in items if i.parent_id == body.parent_id]
    new = _check_new_weights(siblings, body)
    for item in siblings:
        if item.id in new and Decimal(item.weight) != new[item.id]:
            await log_change(db, project_id=project_id, item_id=item.id, user_id=user.id, field="weight",
                             old=_fmt(Decimal(item.weight)), new=_fmt(new[item.id]))
            item.weight = new[item.id]
    await recalc_project(db, project_id)
    await db.commit()
    return await _checklist_out(db, project_id)


@router.get("/projects/{project_id}/progress/history", response_model=list[HistoryOut])
async def progress_history(project_id: str, limit: int = 200, db: AsyncSession = Depends(get_db), _: User = ADMIN):
    limit = max(1, min(limit, 500))
    rows = (await db.execute(
        select(ProjectProgressHistory, ProjectProgressItem.name, User.name)
        .join(ProjectProgressItem, ProjectProgressItem.id == ProjectProgressHistory.item_id)
        .outerjoin(User, User.id == ProjectProgressHistory.user_id)
        .where(ProjectProgressHistory.project_id == project_id)
        .order_by(ProjectProgressHistory.created_at.desc())
        .limit(limit)
    )).all()
    return [
        HistoryOut(id=h.id, item_id=h.item_id, item_name=item_name, user_name=user_name, field=h.field,
                   old_value=h.old_value, new_value=h.new_value, created_at=h.created_at)
        for h, item_name, user_name in rows
    ]


# ─── INGENIERO: MIS ÍTEMS Y AVANCE ────────────────────────────────────────────

LIVE_STATUSES = ("PENDING_ADVANCE", "IN_PROGRESS")   # solo estos proyectos cargan trabajo


def _bogota_today() -> date:
    return datetime.now(ZoneInfo("America/Bogota")).date()


def _calendar_date(value) -> date | None:
    """Las fechas del proyecto se guardan como medianoche UTC del día elegido: el día calendario es el de UTC."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value.date()
    return value


async def _live_leaf_rows(db: AsyncSession):
    """Ítems hoja activos de proyectos vivos con checklist: [(item, project, path)]."""
    rows = (await db.execute(
        select(ProjectProgressItem, Project)
        .join(Project, Project.id == ProjectProgressItem.project_id)
        .order_by(Project.code, ProjectProgressItem.sort_order)
    )).all()
    by_project: dict[str, list[ProjectProgressItem]] = {}
    projects: dict[str, Project] = {}
    for item, project in rows:
        by_project.setdefault(project.id, []).append(item)
        projects[project.id] = project
    out = []
    for pid, items in by_project.items():
        project = projects[pid]
        if canonical_status(project.status) not in LIVE_STATUSES:
            continue
        nodes = [Node(i.id, i.parent_id, Decimal(i.weight), i.percent, i.active) for i in items]
        names = {i.id: i.name for i in items}
        active_ids = {i.id for i in items if i.active}
        orders = {i.id: i.sort_order for i in items}
        # orden del checklist: por fase y, dentro de ella, por subfase
        for i in sorted(items, key=lambda x: (orders.get(x.parent_id, x.sort_order), x.sort_order if x.parent_id else 0)):
            # un ítem cuenta solo si él y su fase están activos (compute() ignora los hijos de una fase inactiva)
            if i.active and (i.parent_id is None or i.parent_id in active_ids) and is_leaf(i.id, nodes):
                path = names[i.parent_id] + " › " + i.name if i.parent_id else i.name
                out.append((i, project, path))
    return out


def _pending(item: ProjectProgressItem) -> Decimal:
    if item.estimated_hours is None or item.percent >= 100:
        return Decimal("0")
    return Decimal(item.estimated_hours) * (100 - item.percent) / 100


@router.get("/progress/mine", response_model=list[MineItemOut])
async def my_items(db: AsyncSession = Depends(get_db), user: User = Depends(require_roles(Role.ENGINEER))):
    today = _bogota_today()
    out = []
    for i, p, path in await _live_leaf_rows(db):
        if p.assigned_engineer_id != user.id:
            continue
        start, end = _calendar_date(p.start_date), _calendar_date(p.estimated_date)
        out.append(MineItemOut(
            item_id=i.id, project_id=p.id, project_code=p.code, project_name=p.name, path=path, percent=i.percent,
            estimated_hours=i.estimated_hours, pending_hours=_pending(i), project_start=start, project_end=end,
            overdue=bool(end and end < today and i.percent < 100),
        ))
    return out


@router.patch("/progress/items/{item_id}/percent", response_model=PercentOut)
async def set_item_percent(item_id: str, body: PercentUpdate, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_roles(Role.ADMIN, Role.ENGINEER))):
    found = (await db.execute(select(ProjectProgressItem.project_id).where(ProjectProgressItem.id == item_id))).scalar_one_or_none()
    if found is None:
        raise HTTPException(status_code=404, detail="Ítem no encontrado")
    project = await _project_locked(db, found)
    items = await _project_items(db, found)
    item = next(i for i in items if i.id == item_id)
    if user.role == Role.ENGINEER and project.assigned_engineer_id != user.id:
        raise HTTPException(status_code=403, detail="Este proyecto no está asignado a ti")
    nodes = [Node(i.id, i.parent_id, Decimal(i.weight), i.percent, i.active) for i in items]
    parent = next((i for i in items if i.id == item.parent_id), None)
    if not item.active or (parent is not None and not parent.active) or not is_leaf(item.id, nodes):
        raise HTTPException(status_code=400, detail="Solo se actualiza el avance de ítems activos sin subfases")
    notify = False
    if item.percent != body.percent:
        await log_change(db, project_id=found, item_id=item.id, user_id=user.id, field="percent",
                         old=item.percent, new=body.percent)
        item.percent = body.percent
        notify = await _recalc_and_sync_status(db, project, body.percent > 0, user)
    total = project.progress_checklist
    await db.commit()
    if notify:
        await _notify_completed(db, project)
    return PercentOut(item_id=item_id, percent=body.percent, project_total=total)


# ─── CARGA DEL EQUIPO ─────────────────────────────────────────────────────────

async def _live_projects(db: AsyncSession) -> list[Project]:
    projects = (await db.execute(select(Project).order_by(Project.code))).scalars().all()
    return [p for p in projects if canonical_status(p.status) in LIVE_STATUSES]


async def _work_projects(db: AsyncSession, active_ids: set[str]) -> list[WorkProject]:
    """Cada proyecto vivo con lo que le falta por hacer a cada quien (sin checklist: todo es del ingeniero del proyecto)."""
    projects = await _live_projects(db)
    items = (await db.execute(select(ProjectProgressItem.project_id))).scalars().all()
    with_checklist = set(items)
    pending: dict[str, dict] = {p.id: {} for p in projects}

    def add(project_id: str, owner: str | None):
        # un responsable desactivado (o que ya no es ingeniero) cuenta como sin responsable
        owner = owner if owner in active_ids else None
        pending[project_id][owner] = pending[project_id].get(owner, 0) + 1

    for i, p, _path in await _live_leaf_rows(db):
        if i.percent < 100:
            add(p.id, p.assigned_engineer_id)
    for p in projects:
        if p.id not in with_checklist:
            add(p.id, p.assigned_engineer_id)

    return [
        WorkProject(
            project_id=p.id, code=p.code, name=p.name, status=canonical_status(p.status),
            start=_calendar_date(p.start_date), end=_calendar_date(p.estimated_date),
            progress=display_progress(p.progress_checklist, p.status), pending=pending[p.id],
        )
        for p in projects
    ]


async def _workload_inputs(db: AsyncSession, first: date, until: date):
    """Ingenieros activos, su capacidad, los proyectos vivos y las horas manuales del rango [first, until)."""
    engineers = (await db.execute(
        select(User).where(User.role == Role.ENGINEER, User.is_active.is_(True)).order_by(User.name)
    )).scalars().all()
    capacities = {c.user_id: Decimal(c.weekly_hours) for c in (await db.execute(select(EngineerCapacity))).scalars().all()}
    caps = {e.id: capacities.get(e.id, DEFAULT_CAPACITY) for e in engineers}
    overrides = {
        (o.user_id, o.project_id, o.day): Decimal(o.hours)
        for o in (await db.execute(
            select(WorkloadOverride).where(WorkloadOverride.day >= first, WorkloadOverride.day < until)
        )).scalars().all()
    }
    work = await _work_projects(db, {e.id for e in engineers})
    return engineers, caps, work, overrides


def _holidays(first: date, until: date) -> dict:
    out: dict = {}
    for year in range(first.year, until.year + 1):
        out.update(colombian_holidays(year))
    return out


@router.get("/progress/workload", response_model=WorkloadOut)
async def team_workload(weeks: int = 6, db: AsyncSession = Depends(get_db), _: User = ADMIN):
    weeks = max(1, min(weeks, 12))
    today = _bogota_today()
    first = week_start(today)
    until = first + timedelta(weeks=weeks)
    engineers, caps, work, overrides = await _workload_inputs(db, first, until)
    holidays = _holidays(first, until)
    result = compute_workload(work, caps, today, overrides, weeks, holidays=holidays)
    names = {e.id: e.name for e in engineers}
    return WorkloadOut(
        today=today,
        engineers=[
            EngineerLoadOut(
                user_id=e.user_id, name=names.get(e.user_id, e.user_id), weekly_capacity=e.weekly_capacity,
                overdue_items=e.overdue_items,
                weeks=[
                    WeekLoadOut(
                        week_start=w.week_start, hours=w.hours, level=w.level,
                        days=[DayTotalOut(day=d.day, hours=d.hours, over=d.over, holiday=holidays.get(d.day)) for d in w.days],
                        projects=[
                            ProjectRowOut(project_id=r.project_id, code=r.code, name=r.name,
                                          days=[CellOut(day=c.day, hours=c.hours, manual=c.manual) for c in r.days])
                            for r in w.projects
                        ],
                    )
                    for w in e.weeks
                ],
            )
            for e in result.engineers
        ],
        alerts=AlertsOut(
            unassigned_projects=[UnassignedOut(project_code=a.project_code, project_name=a.project_name, missing=list(a.missing))
                                 for a in result.alerts.unassigned_projects],
            overdue_count=result.alerts.overdue_count,
            behind_schedule=[BehindOut(project_code=b.project_code, project_name=b.project_name, progress=b.progress,
                                       expected=b.expected)
                             for b in result.alerts.behind_schedule],
            overdue_projects=[OverdueOut(project_code=o.project_code, project_name=o.project_name,
                                         engineer=", ".join(names.get(u, u) for u in o.owners) or None,
                                         days_late=o.days_late, pending_count=o.pending_count)
                              for o in result.alerts.overdue_projects],
        ),
        projects=[ProjectRefOut(project_id=p.project_id, code=p.code, name=p.name) for p in work],
    )


@router.get("/progress/workload/download")
async def download_workload(db: AsyncSession = Depends(get_db), _: User = ADMIN):
    """Excel con lo mismo que muestra Carga del equipo (6 semanas). Sin valores ni pagos."""
    today = _bogota_today()
    first = week_start(today)
    until = first + timedelta(weeks=6)
    engineers, caps, work, overrides = await _workload_inputs(db, first, until)
    result = compute_workload(work, caps, today, overrides, 6, holidays=_holidays(first, until))
    names = {e.id: e.name for e in engineers}

    stages: dict[str, list[str]] = {}
    for item, project, path in await _live_leaf_rows(db):
        stages.setdefault(project.id, [])
        if item.percent < 100:
            stages[project.id].append(path)
    with_checklist = set((await db.execute(select(ProjectProgressItem.project_id))).scalars().all())
    clients = dict((await db.execute(select(User.id, User.name).where(User.role == Role.CLIENT))).all())
    projects = {p.id: p for p in await _live_projects(db)}
    rows = []
    for w in work:
        p = projects[w.project_id]
        rows.append(ExportProject(
            project_id=w.project_id, code=w.code, name=w.name, client=clients.get(p.client_id, ""),
            engineer_id=p.assigned_engineer_id if p.assigned_engineer_id in names else None,
            status=w.status, start=w.start, end=w.end, progress=w.progress,
            stages=stages.get(w.project_id, []) if w.project_id in with_checklist else None,
        ))
    return Response(
        content=build_workbook(today, rows, result, names),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="carga-equipo-sd4a-{today.isoformat()}.xlsx"'},
    )


@router.get("/progress/workload/month", response_model=MonthOut)
async def month_calendar(month: str = Query(..., pattern=r"^20[2-9]\d-(0[1-9]|1[0-2])$"),
                         db: AsyncSession = Depends(get_db), _: User = ADMIN):
    """Calendario del mes por persona: horas de cada día hábil y en qué proyectos."""
    year, number = (int(x) for x in month.split("-"))
    starts = month_week_starts(year, number)
    until = starts[-1] + timedelta(weeks=1)
    engineers, caps, work, overrides = await _workload_inputs(db, starts[0], until)
    holidays = _holidays(starts[0], until)
    today = _bogota_today()
    result = compute_workload(work, caps, today, overrides, len(starts), first_week=starts[0], holidays=holidays)
    days = [d for monday in starts for d in business_days(monday, monday + timedelta(days=4))
            if d.year == year and d.month == number]
    names = {e.id: e.name for e in engineers}

    people = []
    for e in result.engineers:
        daily = e.weekly_capacity / 5
        totals = {d.day: d for w in e.weeks for d in w.days}
        detail: dict = {}
        for w in e.weeks:
            for row in w.projects:
                for c in row.days:
                    if c.hours > 0 or c.manual:
                        detail.setdefault(c.day, []).append(MonthProjectOut(
                            project_id=row.project_id, code=row.code, name=row.name, hours=c.hours, manual=c.manual))
        capacity = daily * sum(1 for d in days if d not in holidays)
        scheduled = sum((totals[d].hours for d in days), Decimal("0"))
        people.append(MonthEngineerOut(
            user_id=e.user_id, name=names.get(e.user_id, e.user_id), daily_capacity=daily, capacity=capacity,
            scheduled=scheduled, free=max(Decimal("0"), capacity - scheduled),
            days=[MonthCellOut(date=d, hours=totals[d].hours, over=totals[d].over, projects=detail.get(d, [])) for d in days],
        ))
    return MonthOut(month=month, today=today, days=[MonthDayOut(date=d, holiday=holidays.get(d)) for d in days], engineers=people)


@router.put("/progress/workload/override", status_code=status.HTTP_204_NO_CONTENT)
async def set_workload_override(body: OverrideUpdate, db: AsyncSession = Depends(get_db), _: User = ADMIN):
    """Escribe (o quita, con `hours` nulo) las horas manuales de una persona en un proyecto y un día hábil."""
    if body.day.weekday() >= 5:
        raise HTTPException(status_code=400, detail="Solo se programan días hábiles (lunes a viernes)")
    engineer = (await db.execute(select(User).where(User.id == body.user_id))).scalar_one_or_none()
    if engineer is None or engineer.role != Role.ENGINEER:
        raise HTTPException(status_code=400, detail="Las horas se programan para una cuenta de ingeniero")
    if (await db.execute(select(Project.id).where(Project.id == body.project_id))).scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")
    row = (await db.execute(select(WorkloadOverride).where(
        WorkloadOverride.user_id == body.user_id, WorkloadOverride.project_id == body.project_id,
        WorkloadOverride.day == body.day,
    ))).scalar_one_or_none()
    if body.hours is None:
        if row is not None:
            await db.delete(row)
    elif row is None:
        db.add(WorkloadOverride(user_id=body.user_id, project_id=body.project_id, day=body.day, hours=body.hours))
    else:
        row.hours = body.hours
    await db.commit()


# ─── RESUMEN SEMANAL ──────────────────────────────────────────────────────────

async def _last_week(db: AsyncSession, user_id: str, monday: date) -> LastWeekOut:
    """Lo que la persona marcó como terminado (y sigue así) y los cambios que registró la semana pasada."""
    start = monday - timedelta(days=7)
    # las marcas de tiempo son UTC sin zona; la semana va en hora de Bogotá (UTC-5)
    since, until = (datetime(d.year, d.month, d.day, 5) for d in (start, monday))
    rows = (await db.execute(
        select(ProjectProgressHistory.item_id, ProjectProgressItem, Project.code, Project.name)
        .join(ProjectProgressItem, ProjectProgressItem.id == ProjectProgressHistory.item_id)
        .join(Project, Project.id == ProjectProgressHistory.project_id)
        .where(ProjectProgressHistory.user_id == user_id, ProjectProgressHistory.field == "percent",
               ProjectProgressHistory.new_value == "100", ProjectProgressItem.percent >= 100,
               Project.assigned_engineer_id == user_id,
               ProjectProgressHistory.created_at >= since, ProjectProgressHistory.created_at < until)
        .order_by(Project.code, ProjectProgressHistory.created_at)
    )).all()
    parents = {i.parent_id for _, i, _, _ in rows if i.parent_id}
    names = dict((await db.execute(
        select(ProjectProgressItem.id, ProjectProgressItem.name).where(ProjectProgressItem.id.in_(parents))
    )).all()) if parents else {}
    done: dict[str, DoneItemOut] = {}
    for item_id, item, code, project_name in rows:
        path = f"{names[item.parent_id]} › {item.name}" if item.parent_id in names else item.name
        done[item_id] = DoneItemOut(project_code=code, project_name=project_name, path=path)
    changes = (await db.execute(
        select(Project.code, Project.name, ProjectChange.description)
        .join(Project, Project.id == ProjectChange.project_id)
        .where(ProjectChange.created_by == user_id, Project.assigned_engineer_id == user_id,
               ProjectChange.created_at >= since, ProjectChange.created_at < until)
        .order_by(ProjectChange.created_at)
    )).all()
    return LastWeekOut(start=start, end=monday - timedelta(days=1), items=list(done.values()),
                       changes=[DoneChangeOut(project_code=c, project_name=n, description=d) for c, n, d in changes])


@router.get("/progress/summary", response_model=SummaryOut)
async def weekly_summary(user_id: str | None = None, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_roles(Role.ADMIN, Role.ENGINEER))):
    if user.role == Role.ENGINEER:
        if user_id not in (None, user.id):
            raise HTTPException(status_code=403, detail="Solo puedes ver tu propio resumen")
        target = user
    else:
        if not user_id:
            raise HTTPException(status_code=400, detail="Indica el ingeniero")
        target = (await db.execute(select(User).where(
            User.id == user_id, User.role == Role.ENGINEER, User.is_active.is_(True)))).scalar_one_or_none()
        if target is None:
            raise HTTPException(status_code=404, detail="Ingeniero no encontrado")

    today = _bogota_today()
    monday = week_start(today)
    until = monday + timedelta(days=7)
    _engineers, caps, work, overrides = await _workload_inputs(db, monday, until)
    assigned = {p.id for p in await _live_projects(db) if p.assigned_engineer_id == target.id}
    items: dict[str, list] = {}
    for item, project, path in await _live_leaf_rows(db):
        if project.id in assigned and item.percent < 100:
            items.setdefault(project.id, []).append((item.id, path))
    s = build_summary(target.id, work, caps.get(target.id, DEFAULT_CAPACITY), today, overrides,
                      _holidays(monday, until), assigned, items)
    return SummaryOut(
        user_id=target.id, name=target.name, today=today, week_start=s.week_start, week_end=s.week_end,
        hours=s.hours, capacity=s.capacity, pending_count=s.pending_count, overdue_count=s.overdue_count,
        days=[SummaryDayOut(day=d.day, hours=d.hours, over=d.over, holiday=d.holiday) for d in s.days],
        projects=[SummaryProjectOut(
            project_id=p.project_id, code=p.code, name=p.name, mine=p.mine, hours=p.hours, progress=p.progress,
            end=p.end, overdue=p.overdue, items=[SummaryItemOut(item_id=i, path=t) for i, t in p.items],
        ) for p in s.projects],
        upcoming=[UpcomingOut(project_id=u.project_id, code=u.code, name=u.name, end=u.end,
                              days_left=u.days_left, progress=u.progress) for u in s.upcoming],
        last_week=await _last_week(db, target.id, monday),
    )
