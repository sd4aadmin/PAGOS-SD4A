"""
Excel de la carga del equipo (función pura: recibe los datos ya leídos y devuelve el `.xlsx`).

No incluye valores ni pagos, para poder compartirlo con el equipo. Las alertas y las horas salen del mismo
cálculo que la pantalla (`core/workload.py`).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from core.workload import ACTIVE_STATUS, ZERO, WorkloadResult, WorkProject, expected_percent

MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
STATUS_LABELS = {"IN_PROGRESS": "En curso", "PENDING_ADVANCE": "Anticipo"}
UNASSIGNED = "Sin asignar"
HEADER_FILL = PatternFill("solid", fgColor="0A7881")
OVER_FILL = PatternFill("solid", fgColor="F8CBAD")
DATE_FORMAT = "dd/mm/yyyy"


@dataclass(frozen=True)
class ExportProject:
    project_id: str
    code: str
    name: str
    client: str
    engineer_id: str | None          # None si no tiene ingeniero activo
    status: str                      # IN_PROGRESS | PENDING_ADVANCE
    start: date | None
    end: date | None
    progress: int
    stages: list | None              # etapas sin marcar; None = sin checklist activo


def _week_label(monday: date) -> str:
    return f"Semana {monday.day} {MONTHS[monday.month - 1]}"


def _sheet(book: Workbook, title: str, headers: list, widths: list, rows: list, formats: dict | None = None):
    sheet = book.create_sheet(title)
    for values in [headers] + rows:
        sheet.append([float(v) if isinstance(v, Decimal) else v for v in values])
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # un nombre que empiece por "=" nunca es una fórmula
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for n, width in enumerate(widths, start=1):
        sheet.column_dimensions[sheet.cell(1, n).column_letter].width = width
    for column, number_format in (formats or {}).items():
        for row in range(2, sheet.max_row + 1):
            sheet.cell(row, column).number_format = number_format
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    return sheet


def _alerts(result: WorkloadResult) -> dict:
    """Código de proyecto -> textos de alerta, en el mismo criterio de la pantalla."""
    out: dict[str, list[str]] = {}
    missing = {"responsable": "Sin ingeniero", "fecha": "Sin fecha de entrega"}
    for a in result.alerts.unassigned_projects:
        out.setdefault(a.project_code, []).extend(missing[m] for m in a.missing)
    for o in result.alerts.overdue_projects:
        out.setdefault(o.project_code, []).append(
            f"Entrega vencida ({o.days_late} {'día' if o.days_late == 1 else 'días'})")
    for b in result.alerts.behind_schedule:
        out.setdefault(b.project_code, []).append("Avance atrasado")
    return out


def _projects_sheet(book, today, projects, result, names):
    alerts = _alerts(result)
    rows = []
    for p in sorted(projects, key=lambda x: (x.end or date.max, x.name)):
        expected = expected_percent(
            WorkProject(p.project_id, p.code, p.name, p.status, p.start, p.end, p.progress, {}), today)
        rows.append([
            p.name, p.code, p.client, names.get(p.engineer_id, UNASSIGNED), STATUS_LABELS.get(p.status, p.status),
            p.start, p.end, p.progress / 100, None if expected is None else int(expected) / 100,
            None if p.stages is None else len(p.stages),
            "; ".join(alerts.get(p.code, [])) if p.status == ACTIVE_STATUS else "",
        ])
    _sheet(book, "Proyectos",
           ["Proyecto", "Código", "Cliente", "Ingeniero", "Estado", "Inicio", "Entrega", "Avance",
            "Avance esperado", "Etapas pendientes", "Alerta"],
           [38, 16, 28, 22, 12, 12, 12, 10, 12, 12, 48], rows,
           {6: DATE_FORMAT, 7: DATE_FORMAT, 8: "0%", 9: "0%"})


def _engineers(result, names):
    return sorted(result.engineers, key=lambda e: names.get(e.user_id, e.user_id))


def _weeks_sheet(book, result, names, mondays):
    engineers = _engineers(result, names)
    rows = [[names.get(e.user_id, e.user_id), e.weekly_capacity] + [w.hours for w in e.weeks] for e in engineers]
    sheet = _sheet(book, "Carga semanal", ["Ingeniero", "Capacidad (h)"] + [_week_label(m) for m in mondays],
                   [24, 14] + [15] * len(mondays), rows)
    for row, engineer in enumerate(engineers, start=2):
        for column, week in enumerate(engineer.weeks, start=3):
            sheet.cell(row, column).number_format = "0.#"
            if week.level == "red" or any(d.over for d in week.days):
                sheet.cell(row, column).fill = OVER_FILL
    note = sheet.cell(sheet.max_row + 2, 1, "En rojo: semana sobrecargada o con algún día por encima de la jornada.")
    note.font = Font(italic=True, size=9)


def _hours_sheet(book, result, names, mondays):
    rows = []
    for e in _engineers(result, names):
        by_project: dict = {}
        for n, week in enumerate(e.weeks):
            for p in week.projects:
                entry = by_project.setdefault(p.project_id, [p.name, p.code, [ZERO] * len(mondays)])
                entry[2][n] = sum((c.hours for c in p.days), ZERO)
        for name, code, hours in sorted(by_project.values(), key=lambda x: x[0]):
            total = sum(hours, ZERO)
            if total > 0:
                rows.append([names.get(e.user_id, e.user_id), name, code]
                            + [round(h, 1) for h in hours] + [round(total, 1)])
    _sheet(book, "Horas por proyecto",
           ["Ingeniero", "Proyecto", "Código"] + [_week_label(m) for m in mondays] + ["Total (h)"],
           [24, 38, 16] + [15] * len(mondays) + [12], rows)


def _pending_sheet(book, today, projects, names):
    def late(p):
        return (today - p.end).days if p.end is not None and p.end < today else None

    rows = []
    for p in sorted(projects, key=lambda x: (-(late(x) or 0), x.end or date.max, x.name)):
        for stage in p.stages or []:
            rows.append([p.name, p.code, stage, names.get(p.engineer_id, UNASSIGNED), p.end, late(p)])
    _sheet(book, "Pendientes", ["Proyecto", "Código", "Etapa sin marcar", "Ingeniero", "Entrega", "Días de atraso"],
           [38, 16, 28, 22, 12, 14], rows, {5: DATE_FORMAT})


def build_workbook(today: date, projects: list, result: WorkloadResult, engineer_names: dict) -> bytes:
    book = Workbook()
    book.remove(book.active)
    mondays = [w.week_start for w in result.engineers[0].weeks] if result.engineers else []
    _projects_sheet(book, today, projects, result, engineer_names)
    _weeks_sheet(book, result, engineer_names, mondays)
    _hours_sheet(book, result, engineer_names, mondays)
    _pending_sheet(book, today, projects, engineer_names)
    out = BytesIO()
    book.save(out)
    return out.getvalue()
