"""Qué proyectos puede ver un ingeniero: los que tiene asignados, aquellos donde es miembro y aquellos
donde tiene a su cargo un ítem activo del checklist. El administrador ve todos; el cliente se controla aparte."""
from fastapi import HTTPException
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from models.project import Project, ProjectMember
from models.progress import ProjectProgressItem
from models.user import Role


def engineer_project_clause(user_id: str):
    """Condición SQL sobre `Project` para quedarse con los proyectos del ingeniero."""
    return or_(
        Project.assigned_engineer_id == user_id,
        Project.id.in_(select(ProjectMember.project_id).where(ProjectMember.user_id == user_id)),
        Project.id.in_(select(ProjectProgressItem.project_id).where(
            ProjectProgressItem.responsible_id == user_id, ProjectProgressItem.active.is_(True))),
    )


async def ensure_engineer_access(db: AsyncSession, user, project) -> None:
    """403 si es un ingeniero y el proyecto no es suyo. No afecta a otros roles."""
    if user.role != Role.ENGINEER or project.assigned_engineer_id == user.id:
        return
    found = (await db.execute(
        select(Project.id).where(Project.id == project.id, engineer_project_clause(user.id))
    )).scalar_one_or_none()
    if found is None:
        raise HTTPException(status_code=403, detail="Este proyecto no está asignado a ti")
