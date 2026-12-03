"""Servicio del checklist de avance: siembra de la plantilla, copia a un proyecto, recálculo y auditoría."""
import uuid
from decimal import Decimal

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from core.progress_calc import Node, compute
from models.progress import ProgressTemplateItem, ProjectProgressItem, ProjectProgressHistory
from models.project import Project
from models.user import User, Role

# (nombre, peso, hijos[(nombre, peso)]) — plantilla base 25 / 50 (30-40-30) / 20 / 5
BASE_TEMPLATE = [
    ("Modelo de análisis", 25, []),
    ("Planos", 50, [("Geometría", 30), ("Despieces", 40), ("Conectores", 30)]),
    ("Memorias", 20, []),
    ("Cantidades", 5, []),
]


async def ensure_template_seeded(db: AsyncSession) -> None:
    """Siembra la plantilla base solo si la tabla está vacía."""
    count = (await db.execute(select(func.count()).select_from(ProgressTemplateItem))).scalar_one()
    if count:
        return
    for order, (name, weight, children) in enumerate(BASE_TEMPLATE, start=1):
        parent = ProgressTemplateItem(id=str(uuid.uuid4()), parent_id=None, name=name,
                                      weight=Decimal(weight), sort_order=order, active=True)
        db.add(parent)
        for child_order, (child_name, child_weight) in enumerate(children, start=1):
            db.add(ProgressTemplateItem(id=str(uuid.uuid4()), parent_id=parent.id, name=child_name,
                                        weight=Decimal(child_weight), sort_order=child_order, active=True))
    await db.flush()


async def project_engineer_id(db: AsyncSession, project_id: str) -> str | None:
    """Cuenta del ingeniero del proyecto, solo si sigue siendo un ingeniero activo."""
    return (await db.execute(
        select(User.id).join(Project, Project.assigned_engineer_id == User.id)
        .where(Project.id == project_id, User.role == Role.ENGINEER, User.is_active.is_(True))
    )).scalar_one_or_none()


async def copy_template_to_project(db: AsyncSession, project_id: str) -> int:
    """Copia los ítems activos de la plantilla al proyecto. Devuelve cuántos creó.

    No hace nada (0) si el proyecto ya tiene ítems o si la plantilla no tiene fases activas.
    """
    already = (await db.execute(
        select(func.count()).select_from(ProjectProgressItem).where(ProjectProgressItem.project_id == project_id)
    )).scalar_one()
    if already:
        return 0

    template = (await db.execute(
        select(ProgressTemplateItem).where(ProgressTemplateItem.active.is_(True))
        .order_by(ProgressTemplateItem.sort_order)
    )).scalars().all()
    roots = [t for t in template if t.parent_id is None]
    if not roots:
        return 0

    new_ids: dict[str, str] = {}
    created = 0
    engineer_id = await project_engineer_id(db, project_id)

    def copy(t: ProgressTemplateItem, parent_new_id: str | None) -> None:
        nonlocal created
        is_leaf = not any(c.parent_id == t.id for c in template)
        item = ProjectProgressItem(
            id=str(uuid.uuid4()), project_id=project_id, template_item_id=t.id, parent_id=parent_new_id,
            name=t.name, weight=t.weight, sort_order=t.sort_order, active=True, percent=0,
            responsible_id=engineer_id if is_leaf else None,  # las fases con subfases no llevan responsable
        )
        db.add(item)
        new_ids[t.id] = item.id
        created += 1
        for child in (c for c in template if c.parent_id == t.id):
            copy(child, item.id)

    for root in roots:
        copy(root, None)
    await db.flush()
    return created


async def recalc_project(db: AsyncSession, project_id: str) -> Decimal | None:
    """Recalcula y guarda `projects.progress_checklist`. Bloquea la fila del proyecto durante el cálculo."""
    await db.flush()
    project = (await db.execute(
        select(Project).where(Project.id == project_id).with_for_update()
    )).scalar_one_or_none()
    if project is None:
        return None
    items = (await db.execute(
        select(ProjectProgressItem).where(ProjectProgressItem.project_id == project_id)
    )).scalars().all()
    if not items:
        project.progress_checklist = None
        return None
    result = compute([Node(i.id, i.parent_id, Decimal(i.weight), i.percent, i.active) for i in items])
    project.progress_checklist = None if result.total is None else result.total.quantize(Decimal("0.01"))
    return result.total


async def log_change(db: AsyncSession, *, project_id: str, item_id: str, user_id: str | None,
                     field: str, old, new) -> None:
    """Registra un cambio de ítem en el historial (solo inserción)."""
    db.add(ProjectProgressHistory(
        id=str(uuid.uuid4()), project_id=project_id, item_id=item_id, user_id=user_id, field=field,
        old_value=None if old is None else str(old), new_value=None if new is None else str(new),
    ))
