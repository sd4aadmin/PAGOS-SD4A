import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.holidays import colombian_holidays
from core.weekly_summary import build_summary
from core.workload import WorkProject

D = Decimal
HOY = date(2026, 12, 9)  # miércoles; el martes 8 es festivo
FESTIVOS = colombian_holidays(2026)


def _p(pid, **kw):
    base = dict(project_id=pid, code="SD4A-" + pid, name=pid, status="IN_PROGRESS",
                start=date(2026, 12, 7), end=date(2026, 12, 18), progress=40, pending={"ing": 2})
    base.update(kw)
    return WorkProject(**base)


def _resumen(projects, assigned=None, overrides=None, items=None):
    assigned = {p.project_id for p in projects} if assigned is None else assigned
    items = items if items is not None else {p.project_id: [(p.project_id + "-i1", "Planos")] for p in projects}
    return build_summary("ing", projects, D("40"), HOY, overrides or {}, FESTIVOS, assigned, items)


class ResumenSemanalTest(unittest.TestCase):
    def test_horas_y_capacidad_de_la_semana_descuentan_el_festivo(self):
        r = _resumen([_p("a")])
        self.assertEqual((r.week_start, r.week_end), (date(2026, 12, 7), date(2026, 12, 11)))
        self.assertEqual((r.hours, r.capacity), (D("32"), D("32")))
        self.assertEqual([d.hours for d in r.days], [D("8"), D("0"), D("8"), D("8"), D("8")])
        self.assertEqual(r.days[1].holiday, "Inmaculada Concepción")
        self.assertEqual(r.projects[0].hours, D("32"))
        self.assertEqual(r.pending_count, 1)

    def test_vencidos_y_sin_fecha_salen_primero_y_ultimo_aunque_no_tengan_horas(self):
        r = _resumen([_p("sinfecha", end=None), _p("normal"), _p("vencido", start=date(2026, 11, 1), end=date(2026, 11, 30))])
        self.assertEqual([p.project_id for p in r.projects], ["vencido", "normal", "sinfecha"])
        self.assertEqual([p.overdue for p in r.projects], [True, False, False])
        self.assertEqual(r.overdue_count, 1)
        self.assertEqual(r.projects[2].hours, D("0"))

    def test_un_proyecto_que_empieza_despues_no_es_de_la_semana_pero_si_una_entrega_proxima(self):
        r = _resumen([_p("luego", start=date(2026, 12, 14), end=date(2026, 12, 21))])
        self.assertEqual(r.projects, [])
        self.assertEqual([(u.project_id, u.days_left) for u in r.upcoming], [("luego", 12)])

    def test_las_entregas_proximas_cubren_de_hoy_a_14_dias(self):
        r = _resumen([_p("hoy", end=HOY), _p("limite", end=date(2026, 12, 23)), _p("lejos", end=date(2026, 12, 24))])
        self.assertEqual([u.project_id for u in r.upcoming], ["hoy", "limite"])

    def test_sin_pendientes_no_aparece(self):
        r = _resumen([_p("listo", pending={}, end=None)])
        self.assertEqual((r.projects, r.upcoming, r.hours), ([], [], D("0")))

    def test_horas_manuales_en_un_proyecto_ajeno_se_ven_sin_items(self):
        ajeno = _p("ajeno", pending={"otro": 3})
        r = _resumen([ajeno], assigned=set(), overrides={("ing", "ajeno", date(2026, 12, 10)): D("3")})
        self.assertEqual([(p.mine, p.hours, p.items) for p in r.projects], [(False, D("3"), [])])
        self.assertEqual((r.pending_count, r.upcoming), (0, []))

    def test_proyectos_de_otros_sin_horas_no_aparecen(self):
        r = _resumen([_p("otro", pending={"otro": 3}, end=None)], assigned=set())
        self.assertEqual(r.projects, [])


if __name__ == "__main__":
    unittest.main()
