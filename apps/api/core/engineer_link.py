"""Enlace entre el "perfil de ingeniero" histórico (solo nombre y correo, sin acceso) y la cuenta de ingeniero.

El ingeniero de un proyecto es una cuenta (`projects.assigned_engineer_id`). Los proyectos que aún apuntan
solo a un perfil se enlazan por correo (sin distinguir mayúsculas) a la cuenta de ingeniero activa más antigua
con ese correo. Nunca pisa una asignación que ya exista.
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_LINK_SQL = text("""
    UPDATE projects p
       SET assigned_engineer_id = acc.user_id
      FROM (
            SELECT p2.id AS project_id,
                   (SELECT u.id FROM users u
                     WHERE lower(u.email) = lower(ep.email) AND u.role = 'ENGINEER' AND u.is_active
                     ORDER BY u.created_at, u.id LIMIT 1) AS user_id
              FROM projects p2
              JOIN engineer_profiles ep ON ep.id = p2.engineer_profile_id
             WHERE p2.assigned_engineer_id IS NULL AND ep.email IS NOT NULL
           ) acc
     WHERE p.id = acc.project_id AND acc.user_id IS NOT NULL
""")


async def link_projects_to_engineers(db: AsyncSession) -> int:
    """Enlaza proyectos sin cuenta asignada con la cuenta que coincide por correo. Devuelve cuántos enlazó."""
    result = await db.execute(_LINK_SQL)
    return result.rowcount or 0
