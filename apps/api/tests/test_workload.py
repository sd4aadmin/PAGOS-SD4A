import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.workload import WorkItem, business_days, week_start, level, compute_workload

D = Decimal
HOY = date(2026, 12, 2)  # miércoles
CAP = {"ing": D("40")}


def _item(**kw):
    base = dict(item_id="i1", responsible_id="ing", estimated_hours=D("10"), percent=50,
                project_code="SD4A-2026-001", project_status="IN_PROGRESS",
                project_start=None, project_end=date(2026, 12, 4), progress=50)
    base.update(kw)
    return WorkItem(**base)


def _semanas(res, uid="ing"):
    eng = next(e for e in res.engineers if e.user_id == uid)
    return {w.week_start: w.hours for w in eng.weeks}


class FechasTest(unittest.TestCase):
    def test_dias_habiles_incluye_extremos_y_salta_fines_de_semana(self):
        self.assertEqual(len(business_days(date(2026, 12, 2), date(2026, 12, 14))), 9)
        self.assertEqual(business_days(date(2026, 12, 2), date(2026, 12, 4)),
                         [date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)])
        self.assertEqual(business_days(date(2026, 12, 5), date(2026, 12, 4)), [])
        self.assertEqual(business_days(date(2026, 12, 5), date(2026, 12, 6)), [])

    def test_la_semana_empieza_el_lunes(self):
        self.assertEqual(week_start(date(2026, 12, 2)), date(2026, 11, 30))
        self.assertEqual(week_start(date(2026, 12, 6)), date(2026, 11, 30))  # domingo
        self.assertEqual(week_start(date(2026, 11, 30)), date(2026, 11, 30))


class SemaforoTest(unittest.TestCase):
    def test_umbrales_exactos(self):
        c = D("40")
        self.assertEqual(level(D("10"), c), "green")
        self.assertEqual(level(D("31"), c), "green")     # 77,5 %
        self.assertEqual(level(D("32"), c), "amber")     # exactamente 80 %
        self.assertEqual(level(D("40"), c), "amber")     # exactamente 100 %
        self.assertEqual(level(D("40.5"), c), "red")
        self.assertEqual(level(D("1"), D("0")), "red")
        self.assertEqual(level(D("0"), D("0")), "green")


class RepartoTest(unittest.TestCase):
    def test_horas_pendientes_se_reparten_entre_hoy_y_la_fecha(self):
        res = compute_workload([_item()], CAP, HOY)  # 10 h al 50 % = 5 h, mié–vie
        self.assertEqual(_semanas(res)[date(2026, 11, 30)], D("5"))

    def test_una_fecha_lejana_divide_las_horas_por_numero_de_dias_habiles(self):
        res = compute_workload([_item(estimated_hours=D("9"), percent=0, project_end=date(2026, 12, 14))], CAP, HOY)
        s = _semanas(res)  # 9 días hábiles: 3 en la semana del 30/11, 5 en la del 7/12, 1 en la del 14/12
        self.assertEqual(s[date(2026, 11, 30)], D("3"))
        self.assertEqual(s[date(2026, 12, 7)], D("5"))
        self.assertEqual(s[date(2026, 12, 14)], D("1"))

    def test_item_vencido_va_a_la_semana_actual_y_se_cuenta(self):
        res = compute_workload([_item(project_end=date(2026, 11, 25), percent=20)], CAP, HOY)  # 8 h pendientes
        self.assertEqual(_semanas(res)[date(2026, 11, 30)], D("8"))
        self.assertEqual(next(e for e in res.engineers if e.user_id == "ing").overdue_items, 1)
        self.assertEqual(res.alerts.overdue_count, 1)

    def test_una_etapa_que_aun_no_empieza_reparte_desde_su_inicio(self):
        item = _item(estimated_hours=D("10"), percent=0, project_start=date(2026, 12, 14), project_end=date(2026, 12, 18))
        s = _semanas(compute_workload([item], CAP, HOY))
        self.assertEqual(s[date(2026, 11, 30)], D("0"))
        self.assertEqual(s[date(2026, 12, 14)], D("10"))

    def test_sin_horas_o_terminado_no_genera_carga(self):
        for item in (_item(estimated_hours=D("0")), _item(estimated_hours=None), _item(percent=100)):
            res = compute_workload([item], CAP, HOY)
            self.assertTrue(all(h == 0 for h in _semanas(res).values()))

    def test_fecha_en_sabado_reparte_hasta_el_viernes_anterior(self):
        res = compute_workload([_item(estimated_hours=D("6"), percent=0, project_end=date(2026, 12, 5))], CAP, HOY)
        self.assertEqual(_semanas(res)[date(2026, 11, 30)], D("6"))

    def test_hoy_sabado_sin_dias_habiles_cae_en_la_semana_actual(self):
        sabado = date(2026, 12, 5)
        res = compute_workload([_item(estimated_hours=D("4"), percent=0, project_end=date(2026, 12, 5))], CAP, sabado)
        self.assertEqual(_semanas(res)[date(2026, 11, 30)], D("4"))

    def test_muestra_seis_semanas_desde_la_semana_actual(self):
        res = compute_workload([], {"ing": D("40")}, HOY)
        eng = res.engineers[0]
        self.assertEqual(len(eng.weeks), 6)
        self.assertEqual(eng.weeks[0].week_start, date(2026, 11, 30))
        self.assertEqual(eng.weekly_capacity, D("40"))


class AlertasTest(unittest.TestCase):
    def test_faltantes_solo_se_alertan_en_proyectos_en_curso(self):
        sin = dict(responsible_id=None, estimated_hours=None, project_end=None)
        res = compute_workload([_item(**sin)], CAP, HOY)
        self.assertEqual([(a.project_code, a.missing) for a in res.alerts.unassigned_projects],
                         [("SD4A-2026-001", ("responsable", "horas", "fecha"))])
        res = compute_workload([_item(project_status="PENDING_ADVANCE", **sin)], CAP, HOY)
        self.assertEqual(res.alerts.unassigned_projects, [])

    def test_los_faltantes_se_agrupan_por_proyecto(self):
        items = [_item(item_id="a", responsible_id=None), _item(item_id="b", estimated_hours=None)]
        res = compute_workload(items, CAP, HOY)
        self.assertEqual(len(res.alerts.unassigned_projects), 1)
        self.assertEqual(set(res.alerts.unassigned_projects[0].missing), {"responsable", "horas"})

    def test_avance_atrasado_usa_el_umbral_de_15_puntos(self):
        fechas = dict(project_start=date(2026, 11, 1), project_end=date(2026, 12, 31))
        res = compute_workload([_item(progress=30, **fechas)], CAP, HOY)
        self.assertEqual([a.project_code for a in res.alerts.behind_schedule], ["SD4A-2026-001"])
        res = compute_workload([_item(progress=40, **fechas)], CAP, HOY)
        self.assertEqual(res.alerts.behind_schedule, [])

    def test_sin_fechas_o_entrega_antes_del_inicio_no_hay_alerta_de_atraso(self):
        res = compute_workload([_item(progress=0)], CAP, HOY)
        self.assertEqual(res.alerts.behind_schedule, [])
        malo = dict(project_start=date(2026, 12, 31), project_end=date(2026, 11, 1), progress=0)
        self.assertEqual(compute_workload([_item(**malo)], CAP, HOY).alerts.behind_schedule, [])

    def test_hoy_despues_de_la_entrega_el_tiempo_transcurrido_es_100(self):
        fechas = dict(project_start=date(2026, 9, 1), project_end=date(2026, 10, 1))
        res = compute_workload([_item(progress=80, **fechas)], CAP, HOY)
        self.assertEqual(len(res.alerts.behind_schedule), 1)


if __name__ == "__main__":
    unittest.main()
