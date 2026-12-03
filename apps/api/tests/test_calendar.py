import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.holidays import colombian_holidays
from core.workload import WorkProject, compute_workload, month_week_starts

D = Decimal
HOY = date(2026, 12, 3)


def _p(**kw):
    base = dict(project_id="p1", code="SD4A-2026-001", name="Proyecto", status="IN_PROGRESS",
                start=date(2026, 12, 7), end=date(2026, 12, 11), progress=0, pending={"ing": 6})
    base.update(kw)
    return WorkProject(**base)


class FestivosTest(unittest.TestCase):
    def test_los_18_festivos_de_2026(self):
        esperados = [date(2026, *md) for md in ((1, 1), (1, 12), (3, 23), (4, 2), (4, 3), (5, 1), (5, 18), (6, 8), (6, 15),
                                                 (6, 29), (7, 20), (8, 7), (8, 17), (10, 12), (11, 2), (11, 16), (12, 8), (12, 25))]
        self.assertEqual(sorted(colombian_holidays(2026)), esperados)

    def test_los_festivos_trasladables_van_al_lunes_en_2027(self):
        f = colombian_holidays(2027)
        self.assertIn(date(2027, 1, 11), f)   # Reyes
        self.assertIn(date(2027, 3, 25), f)   # Jueves Santo
        self.assertIn(date(2027, 11, 15), f)  # Independencia de Cartagena
        self.assertEqual(f[date(2027, 12, 8)], "Inmaculada Concepción")


class CargaConFestivosTest(unittest.TestCase):
    def test_un_festivo_no_recibe_horas_automaticas_y_baja_la_capacidad_de_la_semana(self):
        res = compute_workload([_p()], {"ing": D("40")}, HOY, {}, holidays=colombian_holidays(2026))
        semana = next(w for w in res.engineers[0].weeks if w.week_start == date(2026, 12, 7))
        self.assertEqual(semana.hours, D("32"))
        self.assertEqual(semana.days[1].hours, D("0"))
        self.assertFalse(semana.days[1].over)
        self.assertEqual(semana.level, "amber")   # 32 de 32 disponibles

    def test_horas_manuales_en_festivo_se_respetan_y_marcan_exceso(self):
        res = compute_workload([_p()], {"ing": D("40")}, HOY, {("ing", "p1", date(2026, 12, 8)): D("4")},
                               holidays=colombian_holidays(2026))
        semana = next(w for w in res.engineers[0].weeks if w.week_start == date(2026, 12, 7))
        self.assertEqual(semana.days[1].hours, D("4"))
        self.assertTrue(semana.days[1].over)


class MesTest(unittest.TestCase):
    def test_semanas_que_cubren_el_mes(self):
        self.assertEqual(month_week_starts(2026, 12), [date(2026, 11, 30), date(2026, 12, 7), date(2026, 12, 14),
                                                       date(2026, 12, 21), date(2026, 12, 28)])

    def test_se_puede_calcular_desde_una_semana_distinta_a_la_actual(self):
        semanas = month_week_starts(2027, 1)
        res = compute_workload([_p(start=date(2027, 1, 4), end=date(2027, 1, 8))], {"ing": D("40")}, HOY, {},
                               weeks=len(semanas), first_week=semanas[0])
        self.assertEqual(res.engineers[0].weeks[0].week_start, date(2026, 12, 28))
        self.assertEqual(res.engineers[0].weeks[1].hours, D("40"))


if __name__ == "__main__":
    unittest.main()
