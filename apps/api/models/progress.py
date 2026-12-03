from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import String, Numeric, Integer, Boolean, Date, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ProgressTemplateItem(Base):
    """Plantilla base del checklist de avance. Se copia a cada proyecto al activarlo."""
    __tablename__ = "progress_template_items"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    parent_id: Mapped[str | None] = mapped_column("parent_id", String, ForeignKey("progress_template_items.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))
    sort_order: Mapped[int] = mapped_column("sort_order", Integer, nullable=False, default=0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ProjectProgressItem(Base):
    """Ítem del checklist de un proyecto (copia de la plantilla, con peso, responsable, horas y fecha propios)."""
    __tablename__ = "project_progress_items"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column("project_id", String, ForeignKey("projects.id"), nullable=False)
    template_item_id: Mapped[str | None] = mapped_column(
        "template_item_id", String, ForeignKey("progress_template_items.id", ondelete="SET NULL"), nullable=True)
    parent_id: Mapped[str | None] = mapped_column("parent_id", String, ForeignKey("project_progress_items.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))
    sort_order: Mapped[int] = mapped_column("sort_order", Integer, nullable=False, default=0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    responsible_id: Mapped[str | None] = mapped_column(
        "responsible_id", String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    estimated_hours: Mapped[Decimal | None] = mapped_column("estimated_hours", Numeric(6, 1), nullable=True)
    target_date: Mapped[date | None] = mapped_column("target_date", Date, nullable=True)
    percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column("created_at", DateTime, server_default=func.now(), default=_now)
    updated_at: Mapped[datetime] = mapped_column("updated_at", DateTime, default=_now, onupdate=_now)


class ProjectProgressHistory(Base):
    """Historial de cambios de los ítems. Solo se inserta: nunca se actualiza ni se borra por la API."""
    __tablename__ = "project_progress_history"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column("project_id", String, ForeignKey("projects.id"), nullable=False)
    item_id: Mapped[str] = mapped_column("item_id", String, ForeignKey("project_progress_items.id"), nullable=False)
    user_id: Mapped[str | None] = mapped_column("user_id", String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    field: Mapped[str] = mapped_column(String(30), nullable=False)
    old_value: Mapped[str | None] = mapped_column("old_value", String, nullable=True)
    new_value: Mapped[str | None] = mapped_column("new_value", String, nullable=True)
    created_at: Mapped[datetime] = mapped_column("created_at", DateTime, server_default=func.now(), default=_now)


class EngineerCapacity(Base):
    """Capacidad semanal de un ingeniero. Sin fila = 40 h."""
    __tablename__ = "engineer_capacity"

    user_id: Mapped[str] = mapped_column("user_id", String, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    weekly_hours: Mapped[Decimal] = mapped_column("weekly_hours", Numeric(4, 1), nullable=False, default=Decimal("40"))


class WorkloadOverride(Base):
    """Horas escritas a mano para una persona en un proyecto y un día; mandan sobre el reparto automático."""
    __tablename__ = "workload_overrides"

    user_id: Mapped[str] = mapped_column("user_id", String, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[str] = mapped_column("project_id", String, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column("day", Date, primary_key=True)
    hours: Mapped[Decimal] = mapped_column("hours", Numeric(4, 1), nullable=False)
