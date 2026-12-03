from datetime import datetime, timezone
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from deps import get_current_user, require_roles
from models.user import User, Role
from models.project import Project, ProjectMember, ProjectStatus
from schemas.project import ProjectCreate, ProjectUpdate, ProjectOut, AddMemberBody
from core.audit import log_action
from core.project_access import ensure_engineer_access, engineer_project_clause
from core.permissions import admin_only_fields_touched
from core.project_status import canonical_status, is_fully_paid, confirmed_paid_total, refresh_project_status
from core.progress_calc import display_progress
from core.progress_service import copy_template_to_project, recalc_project
from core.config import settings
import asyncio
import core.email as mailer

router = APIRouter(prefix="/projects", tags=["projects"])


async def _engineer_account_or_400(db: AsyncSession, user_id: str) -> User:
    """El ingeniero de un proyecto debe ser una cuenta de ingeniero activa."""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or user.role != Role.ENGINEER or not user.is_active:
        raise HTTPException(status_code=400, detail="El ingeniero debe ser una cuenta de ingeniero activa")
    return user


async def _build_out(project: Project, db: AsyncSession, paid=None) -> ProjectOut:
    """Populate client info, member ids, engineer profile y lo pagado."""
    from sqlalchemy import select as sel
    from models.engineer_profile import EngineerProfile
    client_result = await db.execute(sel(User).where(User.id == project.client_id))
    client = client_result.scalar_one_or_none()

    member_ids = [m.user_id for m in project.members]

    member_names: list[str] = []
    if member_ids:
        members_result = await db.execute(sel(User).where(User.id.in_(member_ids)))
        member_users = members_result.scalars().all()
        member_names = [u.name for u in member_users]

    engineer_profile_name: str | None = None
    if project.engineer_profile_id:
        ep_result = await db.execute(sel(EngineerProfile).where(EngineerProfile.id == project.engineer_profile_id))
        ep = ep_result.scalar_one_or_none()
        engineer_profile_name = ep.name if ep else None

    assigned_engineer_name: str | None = None
    if project.assigned_engineer_id:
        assigned_engineer_name = (await db.execute(
            sel(User.name).where(User.id == project.assigned_engineer_id)
        )).scalar_one_or_none()

    if paid is None:
        paid = await confirmed_paid_total(db, project.id)

    return ProjectOut(
        id=project.id,
        code=project.code,
        name=project.name,
        description=project.description,
        status=canonical_status(project.status),
        total_value=project.total_value,
        advance_percent=project.advance_percent,
        progress=display_progress(project.progress_checklist, project.status),  # checklist si está activo; si no, fijo por estado
        amount_paid=paid,
        fully_paid=is_fully_paid(project.total_value, paid),
        start_date=project.start_date,
        estimated_date=project.estimated_date,
        delivered_at=project.delivered_at,
        drive_folder_id=project.drive_folder_id,
        client_id=project.client_id,
        client_name=client.name if client else "",
        client_email=client.email if client else "",
        member_ids=member_ids,
        member_names=member_names,
        engineer_profile_id=project.engineer_profile_id,
        engineer_profile_name=engineer_profile_name,
        assigned_engineer_id=project.assigned_engineer_id,
        assigned_engineer_name=assigned_engineer_name,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


async def _next_code(db: AsyncSession) -> str:
    year = datetime.now(timezone.utc).year
    prefix = f"SD4A-{year}-"
    result = await db.execute(select(Project.code).where(Project.code.like(f"{prefix}%")))
    numbers = [
        int(code[len(prefix):])
        for (code,) in result.all()
        if code[len(prefix):].isdigit()
    ]
    return f"{prefix}{(max(numbers, default=0) + 1):03d}"


# ─── LIST ─────────────────────────────────────────────────────────────────────

@router.get("", response_model=list[ProjectOut])
async def list_projects(
    status: Optional[ProjectStatus] = Query(None),
    client_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(Project)

    if current_user.role == Role.CLIENT:
        q = q.where(Project.client_id == current_user.id)
    elif current_user.role == Role.ENGINEER:
        q = q.where(engineer_project_clause(current_user.id))

    if status:
        q = q.where(Project.status == status)
    if client_id and current_user.role == Role.ADMIN:
        q = q.where(Project.client_id == client_id)

    q = q.order_by(Project.created_at.desc())
    result = await db.execute(q)
    projects = result.scalars().all()

    from sqlalchemy import func as sqlfunc
    from models.payment import Payment, PaymentStatus
    paid_rows = (await db.execute(
        select(Payment.project_id, sqlfunc.sum(Payment.amount))
        .where(Payment.status == PaymentStatus.CONFIRMED)
        .group_by(Payment.project_id)
    )).all()
    paid_map = {pid: total for pid, total in paid_rows}

    from decimal import Decimal
    return [await _build_out(p, db, paid=paid_map.get(p.id, Decimal("0"))) for p in projects]


# ─── CREATE ───────────────────────────────────────────────────────────────────

@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreate,
    current_user: User = Depends(require_roles(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    # Verify client exists
    client_result = await db.execute(select(User).where(User.id == body.client_id, User.role == Role.CLIENT))
    client = client_result.scalar_one_or_none()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    if body.assigned_engineer_id:
        await _engineer_account_or_400(db, body.assigned_engineer_id)

    code = await _next_code(db)
    project = Project(
        id=str(uuid.uuid4()),
        code=code,
        name=body.name,
        description=body.description,
        client_id=body.client_id,
        total_value=body.total_value,
        advance_percent=body.advance_percent,
        start_date=body.start_date,
        estimated_date=body.estimated_date,
        engineer_profile_id=body.engineer_profile_id,
        assigned_engineer_id=body.assigned_engineer_id,
    )
    db.add(project)
    # Los proyectos nuevos nacen con el checklist de avance activado (copia de la plantilla)
    await db.flush()
    await copy_template_to_project(db, project.id)
    await recalc_project(db, project.id)
    await db.commit()
    await db.refresh(project)
    await log_action(db, "PROJECT_CREATED", f"Proyecto {code} creado: {body.name}",
                     user_id=current_user.id, project_id=project.id,
                     metadata={"code": code, "client_id": body.client_id})
    await db.commit()

    # Email al cliente — fire & forget
    if client:
        advance_amount = float(body.total_value) * body.advance_percent / 100
        mailer.fire(mailer.send_project_created(
            to=client.email,
            client_name=client.name,
            project_name=body.name,
            project_code=code,
            total_value=f"${float(body.total_value):,.0f} COP",
            advance_percent=body.advance_percent,
            advance_amount=f"${advance_amount:,.0f} COP",
            app_url=settings.APP_URL,
            project_id=project.id,
        ))

    return await _build_out(project, db)


# ─── GET ONE ──────────────────────────────────────────────────────────────────

@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")

    if current_user.role == Role.CLIENT and project.client_id != current_user.id:
        raise HTTPException(status_code=403, detail="Sin acceso a este proyecto")
    await ensure_engineer_access(db, current_user, project)

    return await _build_out(project, db)


# ─── UPDATE ───────────────────────────────────────────────────────────────────

@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: str,
    body: ProjectUpdate,
    current_user: User = Depends(require_roles(Role.ADMIN, Role.ENGINEER)),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")

    await ensure_engineer_access(db, current_user, project)

    changes = body.model_dump(exclude_none=True)
    # Quitar el ingeniero (null explícito) no sobrevive a exclude_none; se incluye antes del control de permisos
    if "assigned_engineer_id" in body.model_fields_set and body.assigned_engineer_id is None:
        changes["assigned_engineer_id"] = None

    # Seguridad: valor, anticipo, estado y carpeta de Drive solo los cambia un ADMIN.
    # Si un ingeniero pudiera editarlos, bajaría el valor del proyecto y el cliente
    # descargaría los archivos sin pagar.
    blocked = admin_only_fields_touched(current_user.role, changes)
    if blocked:
        raise HTTPException(
            status_code=403,
            detail=f"Solo un administrador puede modificar: {', '.join(blocked)}",
        )

    changes.pop("progress", None)  # el avance es automático (fijo por estado)
    if changes.get("assigned_engineer_id"):
        await _engineer_account_or_400(db, changes["assigned_engineer_id"])
    if "status" in changes:
        changes["status"] = canonical_status(changes["status"])

    old_status = canonical_status(project.status)
    for field, value in changes.items():
        setattr(project, field, value)

    # Entregado no se puede forzar: depende de que esté Terminado y pagado por completo
    if "status" in changes or "total_value" in changes:
        await refresh_project_status(db, project)

    project.updated_at = datetime.now(timezone.utc)
    await log_action(db, "PROJECT_UPDATED", f"Proyecto {project.code} actualizado",
                     user_id=current_user.id, project_id=project.id,
                     metadata=jsonable_encoder(changes))  # fechas y valores no son JSON tal cual
    await db.commit()
    await db.refresh(project)

    # Email al cliente con cualquier cambio
    client_result = await db.execute(select(User).where(User.id == project.client_id))
    client = client_result.scalar_one_or_none()
    if client and changes:
        new_status = canonical_status(project.status)
        if "status" in changes and old_status != new_status:
            mailer.fire(mailer.send_status_changed(
                to=client.email,
                client_name=client.name,
                project_name=project.name,
                project_code=project.code,
                old_status=old_status,
                new_status=new_status,
                app_url=settings.APP_URL,
                project_id=project.id,
            ))
        else:
            mailer.fire(mailer.send_project_updated(
                to=client.email,
                client_name=client.name,
                project_name=project.name,
                project_code=project.code,
                changes=changes,
                app_url=settings.APP_URL,
                project_id=project.id,
            ))

    return await _build_out(project, db)


# ─── DELETE ───────────────────────────────────────────────────────────────────

@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: str,
    current_user: User = Depends(require_roles(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")

    from sqlalchemy import delete as sql_delete
    from models.project_file import ProjectFile
    from models.payment import Payment
    from models.activity_log import ActivityLog
    from models.deliverable import Deliverable
    from models.project_change import ProjectChange
    from models.progress import ProjectProgressItem, ProjectProgressHistory

    code, name = project.code, project.name

    # Log sin project_id para que no falle al borrar el proyecto
    await log_action(db, "PROJECT_DELETED", f"Proyecto {code} eliminado: {name}",
                     user_id=current_user.id, metadata={"code": code})
    await db.flush()

    # Eliminar todos los dependientes antes de borrar el proyecto
    await db.execute(sql_delete(ActivityLog).where(ActivityLog.project_id == project_id))
    await db.execute(sql_delete(ProjectMember).where(ProjectMember.project_id == project_id))
    await db.execute(sql_delete(ProjectFile).where(ProjectFile.project_id == project_id))
    await db.execute(sql_delete(Payment).where(Payment.project_id == project_id))
    await db.execute(sql_delete(Deliverable).where(Deliverable.project_id == project_id))
    await db.execute(sql_delete(ProjectChange).where(ProjectChange.project_id == project_id))
    await db.execute(sql_delete(ProjectProgressHistory).where(ProjectProgressHistory.project_id == project_id))
    # hijos antes que padres: el borrado de ítems con padre propio no puede violar la llave foránea
    await db.execute(sql_delete(ProjectProgressItem).where(
        ProjectProgressItem.project_id == project_id, ProjectProgressItem.parent_id.is_not(None)))
    await db.execute(sql_delete(ProjectProgressItem).where(ProjectProgressItem.project_id == project_id))

    await db.delete(project)
    await db.commit()


# ─── MEMBERS ──────────────────────────────────────────────────────────────────

@router.post("/{project_id}/members", response_model=ProjectOut)
async def add_member(
    project_id: str,
    body: AddMemberBody,
    current_user: User = Depends(require_roles(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")

    # Check already member
    existing = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == body.user_id,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="El usuario ya es miembro")

    member = ProjectMember(project_id=project_id, user_id=body.user_id)
    db.add(member)
    await db.commit()
    await db.refresh(project)
    return await _build_out(project, db)


@router.delete("/{project_id}/members/{user_id}", response_model=ProjectOut)
async def remove_member(
    project_id: str,
    user_id: str,
    current_user: User = Depends(require_roles(Role.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    await db.delete(member)
    await db.commit()

    proj_result = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_result.scalar_one_or_none()
    return await _build_out(project, db)
